from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.usefixtures("design_provider_boundary")

from services.ntt import catalog, diagram, domain, dpc, licensing, management, placement
from services.ntt.hosts import dpc_host_profile, host_profile


def solution(recovery=False):
    raw = domain.new_solution('NTT dedicated cloud', 'dedicated', '10 VMs, 1 TB storage, backup, no DR')
    raw['platform'] = 'openshift_virtualization'
    if recovery:
        raw['recovery_region'] = 'Bengaluru'
        source = next(n for n in raw['nodes'] if catalog.is_vm(n['sku']))
        raw['nodes'].append({**deepcopy(source), 'id': 'dr-guests', 'zone': 'Recovery', 'recovery_of': source['id']})
    return raw


def by_role(compiled, role, zone='Primary'):
    return [node for node in compiled['nodes'] if node['zone'] == zone
            and compiled['management']['nodes'].get(node['id'], {}).get('role') == role]


def test_generic_net_capacity_has_one_reserve_and_is_independent_of_licence_cores():
    profile = dpc_host_profile()
    assert (profile['sockets'], profile['physical_cores'], profile['allocatable_vcpu']) == (2, 64, 230)
    assert (profile['installed_memory_gib'], profile['allocatable_memory_gib']) == (1024, 922)
    assert profile['manufacturer'] is None and profile['model'] is None and profile['processor'] is None
    assert not any(term in json.dumps(profile).lower() for term in ('r760', 'dell', 'xeon'))
    assert not any(term in json.dumps(host_profile()).lower() for term in ('r760', 'dell', 'xeon'))
    plan = placement.assess([{'id': 'full', 'quantity': 2, 'vcpu': 230, 'memory_gib': 922}], 3, profile=profile)
    assert plan['status'] == 'satisfied' and plan['vcpu_per_host'] == 230 and plan['surviving_hosts'] == 2
    assert placement.assess([{'id': 'oversize', 'vcpu': 231, 'memory_gib': 1}], 3, profile=profile)['status'] == 'violated'
    with pytest.raises(ValueError, match='already includes'):
        placement.assess([], 3, profile=profile, cpu_ratio=4)
    with pytest.raises(ValueError, match='memory overcommit'):
        placement.assess([], 3, profile=profile, memory_ratio=1.1)


def test_mandatory_dpc_stack_preserves_workloads_and_uses_separate_management():
    raw = solution()
    original_guests = [deepcopy(n) for n in raw['nodes'] if catalog.is_vm(n['sku'])]
    compiled = dpc.activate(raw)
    assert len(by_role(compiled, 'worker')) == 3
    assert len(by_role(compiled, 'management_host')) == 3
    assert len(by_role(compiled, 'control_plane')) == 3
    assert len(by_role(compiled, 'infra')) == 3
    assert by_role(compiled, 'firewall')[0]['quantity'] == 2
    assert by_role(compiled, 'ingress_load_balancer')[0]['quantity'] == 2
    roles = {entry['role'] for entry in compiled['management']['nodes'].values()}
    assert dpc.REQUIRED <= roles and 'odf' not in roles
    assert not any(n['sku'] in ('backup', 'NTT-BKP-CV-LIC-FET') for n in compiled['nodes'])
    for original in original_guests:
        actual = next(n for n in compiled['nodes'] if n['id'] == original['id'])
        assert (actual['sku'], actual['quantity'], actual['label']) == (original['sku'], original['quantity'], original['label'])
        assert management.included(compiled, actual['id'])
    assert not any(term in json.dumps(compiled).lower() for term in ('r760', 'dell', 'xeon'))
    assert compiled == management.materialize(compiled)
    assert domain.validate(compiled)['pricebook'] == dpc.PRICEBOOK
    assert not diagram.lint(compiled)
    assert 'Portworx' in diagram.to_d2(compiled)
    assert compiled['management']['management_placement']['Primary']['status'] == 'satisfied'


@pytest.mark.parametrize('prior_mapping_lost', [False, True])
def test_migration_reuses_existing_dpc_internet_and_keeps_manual_connections(prior_mapping_lost):
    from services.ntt import migration, migration_design
    from services.ntt.design import compile_solution

    original = dpc.activate(solution())
    internet = by_role(original, 'internet')[0]
    firewall = by_role(original, 'firewall')[0]
    original['edges'].append({'id': 'customer-ingress', 'source': internet['id'], 'target': firewall['id'],
                              'label': 'Customer ingress policy', 'kind': 'traffic'})
    if prior_mapping_lost:
        # A saved candidate from the old intake path lost its source mapping and gained a duplicate.
        internet['sku'] = 'custom'
        duplicate = {**deepcopy(internet), 'id': dpc.PREFIX + 'primary-internet-1', 'sku': 'dpc-internet'}
        original['nodes'].append(duplicate)
        original['management']['nodes'].pop(internet['id'])
        original['management']['nodes'][duplicate['id']] = {'role': 'internet', 'generated': True, 'cost_treatment': 'catalog'}
    fixture = json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_42_workloads.json').read_text())
    original['migration'] = {'source_estate': migration.manual_estate('vmware', fixture['workloads'], [])}
    original['nodes'].append({'id': 'custom-request', 'sku': 'custom', 'label': 'Internet connectivity', 'quantity': 1,
                              'zone': 'Primary', 'placement': 'dedicated', 'architecture_role': 'other',
                              'note': 'Separate customer request requiring review.', 'position': {'x': 0, 'y': 0}})
    for _ in range(2):
        candidate, _ = migration_design.prepare(original, {'settings': {'target': 'ntt_dpc'}},
                                                 actor='architect-user', role='architect', confirmed_at='2026-10-15T12:00:00Z')
        actual = [n for n in candidate['nodes'] if n.get('architecture_role') == 'internet']
        assert [(n['id'], n['sku']) for n in actual] == [(internet['id'], 'dpc-internet')]
        assert len([n for n in candidate['nodes'] if n.get('architecture_role') == 'backup']) == 1
        assert any(e['id'] == 'customer-ingress' for e in candidate['edges'])
        assert next(n for n in candidate['nodes'] if n['id'] == 'custom-request')['sku'] == 'custom'
        assert len(candidate['workloads']) == 42
        assert [line['id'] for line in domain.price(candidate)['unpriced_nodes']] == ['custom-request']
        assert compile_solution(candidate) == candidate
        original = candidate


def test_supplied_licence_policy_counts_every_physical_site_host_and_guest_vms_once():
    compiled = dpc.activate(solution(recovery=True))
    for zone in ('Primary', 'Recovery'):
        plans = compiled['management']['licensing'][zone]
        assert [plans[key]['quantity'] for key in ('openshift', 'acm', 'portworx')] == [6, 6, 6]
        assert plans['aap']['quantity'] == 10
        assert plans['openshift']['physical_cores'] == 384
        assert sum(plans[key]['annual_total'] for key in ('openshift', 'acm', 'portworx', 'aap')) == 38000
        assert all(plan['status'] == 'unknown' for plan in plans.values())
        assert len(by_role(compiled, 'pure_storage', zone)) == len(by_role(compiled, 'backup', zone)) == 1
    assert any(e['kind'] == 'replication' and e['source'] == by_role(compiled, 'pure_storage')[0]['id']
               and e['target'] == by_role(compiled, 'pure_storage', 'Recovery')[0]['id'] for e in compiled['edges'])
    assert not diagram.lint(compiled)


def test_contract_attestation_does_not_revert_to_worker_only_generic_licensing():
    compiled = dpc.activate(solution())
    compiled = management.attest_platform(compiled, 'entitlement',
                                          {'edition': 'OVE', 'contract_reference': 'Approved NTT hosted-service planning reference 123'},
                                          actor='product-reviewer', role='product', revision=1)
    assert compiled['management']['licensing']['Primary']['openshift']['quantity'] == 6
    assert compiled['management']['licensing']['Primary']['openshift']['status'] == 'satisfied'
    assert management.materialize(compiled) == compiled
    changed = management.materialize(compiled, management_host_count=4)
    assert changed['management']['licensing']['Primary']['openshift']['quantity'] == 7
    assert changed['management']['attestations']['entitlement']['status'] == 'stale'
    assert changed['management']['licensing']['Primary']['openshift']['status'] == 'unknown'


def test_dpc_pricebook_isolated_from_inr_source_and_no_double_charge_for_logical_capacity():
    compiled = dpc.activate(solution())
    book = catalog.items_for(dpc.PRICEBOOK)
    assert catalog.currency_for(dpc.PRICEBOOK) == 'USD'
    assert catalog.currency_for(catalog.PRICEBOOK) == 'INR'
    assert book['dpc-ove']['annual_price'] == 2500 and book['dpc-ove']['requires_approval']
    assert book['managed-24']['currency'] == 'USD' and book['managed-24']['price'] == 25
    assert catalog.items_for(catalog.PRICEBOOK)['managed-24']['price'] is None
    assert all(item['price'] is None or item['currency'] == 'USD' for item in book.values())
    bill = domain.price(compiled)
    assert bill['currency'] == 'USD' and bill['complete']
    billed = {line['node'] for line in bill['lines']}
    for node in by_role(compiled, 'control_plane') + by_role(compiled, 'infra') + by_role(compiled, 'guest_allocation'):
        assert node['id'] not in billed
    assert by_role(compiled, 'api_load_balancer')[0]['id'] not in billed
    assert sum(line['quantity'] for line in bill['lines'] if line['sku'] == 'NTT-DPC-HOST-2X32') == 6
    assert not bill['finance_required'] and not any(line['below_floor'] for line in bill['lines'])
    assert all(line['estimated'] for line in bill['lines'])
    discounted = domain.price({**compiled, 'discount': 1})
    assert discounted['finance_required']
    assert any(line['below_floor'] for line in discounted['lines'] if line['sku'] == 'NTT-DPC-OVE')


def test_source_cluster_separation_changes_placement_without_rewriting_source_labels():
    raw = solution()
    raw['nodes'] = [n for n in raw['nodes'] if not catalog.is_vm(n['sku'])]
    raw['workloads'] = [{'name': 'prod-1', 'vcpu': 4, 'ram_gib': 16, 'cluster_label': 'Production'},
                        {'name': 'test-1', 'vcpu': 4, 'ram_gib': 16, 'cluster_label': 'Non-production'}]
    for index, record in enumerate(raw['workloads']):
        raw['nodes'].append({'id': f'intake-{index + 1}', 'sku': 'vm-m', 'label': record['name'], 'quantity': 1,
                             'zone': 'Primary', 'placement': 'dedicated', 'architecture_role': 'app',
                             'note': '', 'position': {'x': 0, 'y': 0}})
    consolidated = dpc.activate(raw)
    separate = dpc.activate(raw, consolidate_clusters=False)
    assert len(by_role(consolidated, 'worker')) == 3
    assert len(by_role(separate, 'worker')) == 6
    assert separate['management']['licensing']['Primary']['openshift']['quantity'] == 9
    assert separate['workloads'] == raw['workloads']
    assert set(separate['management']['placement']['Primary']['pools']) == {'Production', 'Non-production'}
    for index, record in enumerate(raw['workloads']):
        targets = {e['target'] for e in separate['edges'] if e['source'] == f'intake-{index + 1}' and e['label'] == 'OVE placement pool'}
        assert len(targets) == 3
        assert all(separate['management']['nodes'][ident]['pool'] == record['cluster_label'] for ident in targets)
    assert separate == management.materialize(separate)


def test_guest_kubernetes_is_a_vm_cluster_with_separate_ove_infrastructure():
    raw = solution()
    raw['nodes'] = [n for n in raw['nodes'] if not catalog.is_vm(n['sku'])]
    ids = []
    for index in range(6):
        ident = 'guest-' + str(index)
        ids.append(ident)
        raw['nodes'].append({'id': ident, 'sku': 'vm-m' if index < 3 else 'vm-l', 'label': 'Kubernetes guest ' + str(index),
                             'quantity': 1, 'zone': 'Primary', 'placement': 'dedicated', 'architecture_role': 'app',
                             'note': '', 'position': {'x': 0, 'y': 0}})
    raw['guest_clusters'] = [{'id': 'k8s', 'name': 'Application Kubernetes', 'distribution': 'kubernetes',
                              'control_plane_ids': ids[:3], 'worker_ids': ids[3:]}]
    compiled = dpc.activate(raw)
    assert len(by_role(compiled, 'kubernetes_cluster')) == 1
    assert compiled['management']['licensing']['Primary']['aap']['quantity'] == 6
    assert compiled['guest_clusters'] == raw['guest_clusters']
    cluster = by_role(compiled, 'kubernetes_cluster')[0]
    assert {e['target'] for e in compiled['edges'] if e['source'] == cluster['id']} == set(ids)
    assert len(by_role(compiled, 'control_plane')) == 3
    assert compiled == management.materialize(compiled)


def test_imported_unknown_sizing_and_guest_licences_remain_explicit():
    raw = solution()
    raw['nodes'] = [n for n in raw['nodes'] if not catalog.is_vm(n['sku'])]
    raw['workloads'] = [{'guest_os': 'Windows Server 2022', 'vcpu': 4, 'ram_gib': 16},
                        {'guest_os': 'Red Hat Enterprise Linux 9', 'vcpu': 4, 'ram_gib': None}]
    for index in range(2):
        raw['nodes'].append({'id': f'intake-{index + 1}', 'sku': 'vm-m', 'label': f'Guest {index}', 'quantity': 1,
                             'zone': 'Primary', 'placement': 'dedicated', 'architecture_role': 'app',
                             'note': '', 'position': {'x': 0, 'y': 0}})
    compiled = dpc.activate(raw)
    plans = compiled['management']['licensing']['Primary']
    assert plans['windows']['quantity'] == 192 and plans['rhel']['quantity'] == 1
    assert compiled['management']['placement']['Primary']['status'] == 'unknown'
    assert compiled['management']['placement']['Primary']['missing_sizing'] == ['intake-2']


def test_manual_relationships_and_existing_network_identifiers_survive():
    raw = solution()
    internet = next(n for n in raw['nodes'] if n['sku'] == 'internet')
    internet['quantity'] = 4
    guest = next(n for n in raw['nodes'] if catalog.is_vm(n['sku']))
    raw['edges'].append({'id': 'customer-link', 'source': guest['id'], 'target': internet['id'], 'label': 'Customer integration', 'kind': 'traffic'})
    compiled = dpc.activate(raw)
    assert by_role(compiled, 'internet')[0]['id'] == internet['id']
    assert by_role(compiled, 'internet')[0]['quantity'] == 4
    assert any(e['id'] == 'customer-link' for e in compiled['edges'])


def test_shared_and_cloud_paths_do_not_acquire_dpc_profile_or_rates():
    raw = solution()
    raw['mode'] = 'shared'
    shared = management.materialize(raw, live_migration=True)
    assert shared['management'].get('profile') is None
    assert any(entry['role'] == 'odf' for entry in shared['management']['nodes'].values())
    assert shared['management']['licensing']['Primary']['openshift']['quantity'] == 3
    cloud = management.materialize({**raw, 'platform': 'aws'})
    assert cloud['management']['target'] == 'aws' and cloud['management'].get('profile') is None
    assert not any(node['sku'].startswith('dpc-') for node in cloud['nodes'])


def test_existing_target_host_pool_is_not_charged_twice_after_compilation():
    from services.ntt.design import compile_solution
    raw = solution()
    raw['nodes'].append({'id': 'existing-hosts', 'sku': 'host', 'label': 'Existing allocated hosts', 'quantity': 3,
                         'zone': 'Primary', 'placement': 'dedicated', 'position': {'x': 0, 'y': 0}, 'note': ''})
    compiled = compile_solution(dpc.activate(raw))
    assert sum(n['quantity'] for n in by_role(compiled, 'worker')) == 3
    assert sum(n['quantity'] for n in by_role(compiled, 'management_host')) == 3
    assert [n['id'] for n in by_role(compiled, 'worker')] == ['existing-hosts']
    assert compiled['management']['licensing']['Primary']['openshift']['quantity'] == 6
    assert compile_solution(compiled) == compiled


def test_propose_then_apply_retains_42_workloads_and_cannot_change_dpc_foundation_or_metadata():
    from services.ntt.conversation import apply_proposal, validate_proposal, proposal_catalog
    raw = solution()
    raw['nodes'] = [n for n in raw['nodes'] if not catalog.is_vm(n['sku'])]
    raw['workloads'] = [{'name': f'Application-{index}', 'vcpu': 4, 'ram_gib': 16,
                         'disk_gib': 100, 'power_state': 'poweredOff' if index < 3 else 'poweredOn',
                         'cluster_label': 'Production' if index < 21 else 'Test'} for index in range(42)]
    raw['intake'] = {'source': 'rvtools', 'source_sha256': 'a' * 64}
    raw['facts']['vm_count'] = 42
    for index, record in enumerate(raw['workloads']):
        raw['nodes'].append({'id': f'intake-{index + 1}', 'sku': 'vm-m', 'label': record['name'], 'quantity': 1,
                             'zone': 'Primary', 'placement': 'dedicated', 'architecture_role': 'app',
                             'note': '', 'position': {'x': 0, 'y': 0}})
    compiled = dpc.activate(raw)
    changed = apply_proposal(compiled, {'answers': {'backup_scope': 'All guest VMs and persistent application volumes'},
                                       'components': [{'sku': 'dpc-rubrik', 'quantity': 1, 'zone': 'Primary', 'reason': 'Protect all workloads'}]})
    assert changed['management']['profile'] == 'ntt_dpc' and changed['pricebook'] == dpc.PRICEBOOK
    assert changed['workloads'] == raw['workloads'] and changed['facts']['vm_count'] == 42
    assert len([n for n in changed['nodes'] if n['id'].startswith('intake-')]) == 42
    assert len(by_role(changed, 'backup')) == 1
    assert changed['management']['licensing']['Primary']['aap']['quantity'] == 42
    assert 'backup' not in proposal_catalog(compiled) and 'firewall' not in proposal_catalog(compiled)
    for field in ('management', 'migration', 'guest_clusters', 'pricebook'):
        with pytest.raises(ValueError, match='Invalid design proposal'):
            validate_proposal({field: {}}, compiled)
    with pytest.raises(ValueError, match='server owns'):
        validate_proposal({'remove_components': [by_role(compiled, 'firewall')[0]['id']]}, compiled)
    with pytest.raises(ValueError, match='Unsupported catalog'):
        validate_proposal({'components': [{'sku': 'backup', 'quantity': 1, 'zone': 'Primary', 'reason': 'Add Commvault'}]}, compiled)


def test_chat_retaining_dpc_palo_alto_does_not_propose_an_unpriced_duplicate(monkeypatch):
    from chat.backend.agent import providers
    from services.ntt import conversation, migration, migration_design

    original = dpc.activate(solution())
    fixture = json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_42_workloads.json').read_text())
    original['migration'] = {'source_estate': migration.manual_estate('vmware', fixture['workloads'], [])}
    compiled, _ = migration_design.prepare(original, {'settings': {'target': 'ntt_dpc'}},
                                            actor='architect-user', role='architect', confirmed_at='2026-10-15T12:00:00Z')
    query = ('Keep all 42 imported workloads. Keep the dedicated OpenShift Virtualization target with the existing '
             'Palo Alto virtual HA pair, F5 virtual HA pair, Pure Storage and Rubrik. No DR. Help me identify the '
             'application dependencies and missing evidence without adding a database or changing the VM count.')
    class Model:
        async def ainvoke(self, messages):
            assert 'Reuse an existing matching component' in messages[0][1]
            return SimpleNamespace(content=json.dumps({'message': 'Preserve the current estate and review application dependencies.',
                'proposal': {'unpriced_components': [{'name': 'Palo Alto firewall · HA pair', 'quantity': 1,
                              'kind': 'firewall', 'reason': 'Retain the requested vendor and HA pair.'}]}}), response_metadata={})
    monkeypatch.setattr(providers, 'create_chat_model', lambda *args, **kwargs: Model())
    result = conversation.design(query, {'solution': compiled, 'revision': 4, 'rule_results': []}, [])
    assert not result['proposal'].get('unpriced_components')
    preview = result['preview_solution']
    assert len([n for n in preview['nodes'] if n.get('architecture_role') == 'firewall' or n.get('requirement_kind') == 'firewall']) == 1
    assert by_role(preview, 'firewall')[0]['sku'] == 'dpc-palo'
    assert preview['workloads'] == compiled['workloads']
    assert preview['facts']['vm_count'] == 42
    assert domain.price(preview)['complete']


@pytest.mark.parametrize('name,quantity', [('Additional Palo Alto virtual firewall', 1),
                                         ('Palo Alto physical firewall', 1), ('Palo Alto firewall', 3)])
def test_distinct_palo_alto_scope_remains_a_visible_requirement(name, quantity):
    from services.ntt.conversation import validate_proposal
    request = {'name': name, 'quantity': quantity, 'kind': 'firewall', 'reason': 'Additional customer scope to review.'}
    result = validate_proposal({'unpriced_components': [request]}, dpc.activate(solution()))
    assert result['unpriced_components'] == [request]


def test_dpc_host_rule_uses_net_cpu_and_backup_rules_apply_to_rubrik():
    from services.ntt.rules import SEED, evaluate, signature
    from services.ntt.builder import imported_rules
    compiled = dpc.activate(solution(recovery=True))
    compiled['facts'].update(required_vcpu=450, required_ram_gb=1800, failed_hosts=1, cpu_ratio=4, overhead_fraction=.1)
    rule = next(rule for rule in SEED if rule['kind'] == 'host_resilience')
    compiled['evidence'][rule['id']] = {'status': 'satisfied', 'rule_signature': signature(rule), 'note': 'Reviewed host pool and allocated VM sizes.'}
    result = evaluate(compiled, [rule])[0]
    assert result['calculation']['surviving_vcpu'] == 460
    assert result['calculation']['surviving_ram_gib'] == 1844
    assert result['status'] == 'satisfied'
    results = {item['id']: item for item in evaluate(compiled, imported_rules())}
    assert results['BKP-004']['status'] == 'unknown'
    assert results['BKP-008']['status'] == 'not_applicable'
    assert results['DR-002']['status'] != 'not_applicable'


def test_dpc_entitlement_cannot_be_attested_as_a_different_platform_edition():
    compiled = dpc.activate(solution())
    with pytest.raises(ValueError, match='DPC foundation'):
        management.attest_platform(compiled, 'entitlement', {'edition': 'OpenShift Container Platform',
                                                           'contract_reference': 'Commercial agreement reference 123'},
                                   actor='product-user', role='product', revision=1)
