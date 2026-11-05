from copy import deepcopy
import hashlib
import json
import shutil
import xml.etree.ElementTree as ET
import pytest
from services.ntt.hosts import r760_profile
from services.ntt import placement, licensing, management, diagram


def solution(target='openshift_virtualization', recovery=False):
    node = {'id': 'app', 'sku': 'vm-m', 'label': 'Application VMs', 'quantity': 10,
            'zone': 'Primary', 'placement': 'shared', 'position': {'x': 0, 'y': 0},
            'note': '', 'architecture_role': 'app'}
    return {'platform': target, 'mode': 'shared', 'nodes': [node], 'edges': [],
            'region': 'Mumbai', 'recovery_region': 'Bengaluru' if recovery else ''}


def test_physical_r760_profile_is_explicitly_assumed_and_thread_independent():
    profile = r760_profile()
    assert (profile['physical_cores'], profile['threads'], profile['socket_pairs']) == (64, 128, 1)
    assert (profile['installed_memory_gib'], profile['allocatable_memory_gib']) == (1024, 922)
    assert profile['status'] == 'assumed' and profile['disk_gib'] is None
    assert r760_profile(20)['allocatable_memory_gib'] == 819
    assert '16 GiB' not in profile['assumption']
    plan = licensing.openshift(1)
    assert (plan['quantity'], plan['physical_cores'], plan['unit']) == (1, 64, 'socket-pair')
    assert plan['status'] == 'unknown'
    assert licensing.openshift(1, edition='OCP', contract_confirmed=True)['status'] == 'satisfied'


def test_placement_fits_after_one_failure_and_does_not_allow_memory_overcommit():
    workloads = [{'id': 'large', 'vcpu': 64, 'memory_gib': 922, 'quantity': 2}]
    assert placement.assess(workloads, 3)['status'] == 'satisfied'
    assert placement.assess(workloads, 2)['status'] == 'violated'
    assert placement.required_hosts(workloads)['host_count'] == 3
    with pytest.raises(ValueError, match='memory overcommit'):
        placement.assess(workloads, 3, memory_ratio=1.1)
    assert placement.assess([{'id': 'oversize', 'vcpu': 1, 'memory_gib': 923}], 10)['status'] == 'violated'


def test_unknown_sizing_never_passes_placement_and_packing_is_not_aggregate_only():
    assert placement.assess([{'id': 'unknown', 'vcpu': 1, 'memory_gib': None}], 3)['status'] == 'unknown'
    workloads = [{'id': 'large', 'vcpu': 1, 'memory_gib': 600, 'quantity': 3}]
    # Aggregate RAM fits two surviving hosts (1800 < 1844); individual VMs do not.
    assert placement.assess(workloads, 3)['status'] == 'violated'
    assert placement.required_hosts(workloads)['host_count'] == 4


def test_other_licensing_uses_physical_cores_and_requires_contract_evidence():
    assert licensing.windows(1)['quantity'] == 64
    assert licensing.windows(1, edition='standard', guest_count=5)['quantity'] == 192
    assert licensing.rhel(10)['quantity'] == 10
    assert licensing.oracle(3)['eligible_physical_cores'] == 192
    assert licensing.oracle(3)['quantity'] is None
    assert licensing.oracle(3, core_factor=.5)['quantity'] == 96
    assert licensing.oracle(3, core_factor=.5)['status'] == 'unknown'
    assert licensing.oracle(3, core_factor=.5, migration_domain_confirmed=True, contract_confirmed=True)['status'] == 'satisfied'


def test_runtime_licenses_create_unpriced_bom_items_from_explicit_guest_and_database_scope():
    raw = solution()
    raw['nodes'][0].update(id='intake-1', quantity=1)
    raw['nodes'].append({**raw['nodes'][0], 'id':'intake-2', 'label':'Linux application'})
    raw['nodes'].append({**raw['nodes'][0], 'id':'oracle', 'sku':'custom', 'label':'Oracle database', 'architecture_role':'database'})
    raw['workloads'] = [
        {'guest_os':'Microsoft Windows Server 2022', 'vcpu':4, 'ram_gib':16},
        {'guest_os':'Red Hat Enterprise Linux 9', 'vcpu':4, 'ram_gib':16},
    ]
    compiled = management.materialize(raw)
    licensing = compiled['management']['licensing']['Primary']
    assert licensing['openshift']['quantity'] == 3
    assert licensing['windows']['quantity'] == 192
    assert licensing['rhel']['quantity'] == 1
    assert licensing['oracle']['eligible_physical_cores'] == 192 and licensing['oracle']['quantity'] is None
    assert all(plan['status'] == 'unknown' for plan in licensing.values())
    nodes = {compiled['management']['nodes'][n['id']]['role']:n for n in compiled['nodes'] if n['id'] in compiled['management']['nodes']}
    assert nodes['openshift_subscription']['quantity'] == 3
    assert nodes['openshift_subscription']['sku'] == 'NTT-OCP-SUB-BM-SOCKETPAIR'
    assert nodes['windows_entitlement']['quantity'] == 192
    assert nodes['rhel_entitlement']['quantity'] == 1
    assert nodes['oracle_entitlement']['sku'] == 'custom'
    assert 'not one processor licence' in nodes['oracle_entitlement']['note']
    assert management.materialize(compiled) == compiled


def test_production_openshift_materializes_individual_nodes_and_recovery_is_complete():
    result = management.materialize(solution(recovery=True), live_migration=True)
    nodes, meta = result['nodes'], result['management']
    for zone in ('Primary', 'Recovery'):
        entries = [meta['nodes'][n['id']] for n in nodes if n['zone'] == zone and n['id'] in meta['nodes']]
        assert sum(e['role'] == 'control_plane' for e in entries) == 3
        assert sum(e['role'] == 'infra' for e in entries) == 3
        assert sum(e['role'] == 'worker' for e in entries) == 3
        assert management.OCP_REQUIRED | {'odf'} <= {e['role'] for e in entries}
        assert meta['licensing'][zone]['openshift']['physical_cores'] == 192
    assert not diagram.lint(result)
    assert len(meta['assumptions']) == 2
    assert all(n['sku'] == 'custom' for n in nodes if meta['nodes'].get(n['id'], {}).get('role') == 'worker')
    assert all(not management.included(result, n['id']) for n in nodes)
    assert any(i['key'].startswith('management-entitlement-') for i in management.findings(result))


def test_materialization_is_idempotent_preserves_manual_edges_and_requires_owned_waiver():
    raw = solution()
    raw['nodes'].append({**raw['nodes'][0], 'id': 'db', 'label': 'DB', 'architecture_role': 'database'})
    raw['edges'].append({'id': 'manual', 'source': 'app', 'target': 'db', 'label': 'SQL'})
    waiver = {'owner': 'architecture-head', 'reason': 'Approved infra placement', 'approval_id': 'approval-1', 'approved': True}
    once = management.materialize(raw, infra_waiver=waiver)
    twice = management.materialize(once, infra_waiver=waiver)
    assert once == twice
    assert not any(e['role'] == 'infra' for e in once['management']['nodes'].values())
    assert any(e['id'] == 'manual' for e in once['edges'])
    assert not diagram.lint(once)
    with pytest.raises(ValueError, match='waiver'):
        management.materialize(raw, infra_waiver={'approved': True})
    once['management']['infra_waiver'] = None
    assert any(i['key'].startswith('management-infra-') for i in diagram.lint(once))


def test_imported_unknown_workload_stays_unknown_and_known_ones_are_not_counted_twice():
    raw = solution()
    raw['nodes'][0].update(id='intake-1', sku='custom', quantity=1, requirement_kind='vm_capacity')
    raw['workloads'] = [{'vcpu': 4, 'ram_gib': None}]
    plan = management.materialize(raw)['management']['placement']['Primary']
    assert plan['status'] == 'unknown' and plan['missing_sizing'] == ['intake-1']
    raw['nodes'][0]['sku'] = 'vm-m'
    raw['workloads'][0]['ram_gib'] = 12
    plan = management.materialize(raw)['management']['placement']['Primary']
    assert sum(h['memory_gib_used'] for h in plan['placements']) == 12
    assert sum(h['vcpu_used'] for h in plan['placements']) == 4


def test_generated_product_mapping_survives_only_with_server_provenance_and_same_context():
    raw = management.materialize(solution())
    node = next(n for n in raw['nodes'] if raw['management']['nodes'].get(n['id'], {}).get('role') == 'bastion')
    ident = node['id']
    node.update(sku='vm-m', quantity=1, note='Approved bastion workload mapping, catalog review CR-123.')
    # Arbitrary client/model changes are not treated as Product authority.
    assert next(n for n in management.materialize(raw)['nodes'] if n['id'] == ident)['sku'] == 'custom'
    management.record_product_mapping(raw, ident, actor='provisioned-product-user', role='product', revision=7)
    compiled = management.materialize(raw)
    assert next(n for n in compiled['nodes'] if n['id'] == ident)['sku'] == 'vm-m'
    assert compiled['management']['nodes'][ident]['product_mapping']['revision'] == 7
    assert compiled == management.materialize(compiled)
    changed = deepcopy(compiled)
    next(n for n in changed['nodes'] if n['id'] == ident).update(sku='vm-xl', quantity=99)
    restored = next(n for n in management.materialize(changed)['nodes'] if n['id'] == ident)
    assert (restored['sku'], restored['quantity']) == ('vm-m', 1)
    changed['region'] = 'Chennai'
    assert next(n for n in management.materialize(changed)['nodes'] if n['id'] == ident)['sku'] == 'custom'
    changed = deepcopy(compiled)
    changed['pricebook'] = 'NTT-SOURCE-2026-10-08'
    assert next(n for n in management.materialize(changed)['nodes'] if n['id'] == ident)['sku'] == 'custom'
    with pytest.raises(ValueError, match='authenticated'):
        management.record_product_mapping(raw, ident, actor='customer', role='customer', revision=8)


def test_product_mapping_cannot_multiply_physical_workers_or_replace_them_with_vms():
    from services.ntt.catalog import PRICEBOOK
    raw = solution()
    raw['pricebook'] = PRICEBOOK
    raw = management.materialize(raw)
    worker = next(n for n in raw['nodes'] if raw['management']['nodes'].get(n['id'], {}).get('role') == 'worker')
    worker.update(sku='vm-m',quantity=1,note='Approved mapping under Product review CR-123.')
    with pytest.raises(ValueError, match='one physical host'):
        management.record_product_mapping(raw,worker['id'],actor='product-user',role='product',revision=2)
    worker.update(sku='NTT-OCP-NODE-BM',quantity=100)
    with pytest.raises(ValueError, match='one physical host'):
        management.record_product_mapping(raw,worker['id'],actor='product-user',role='product',revision=2)
    worker['quantity'] = 1
    management.record_product_mapping(raw,worker['id'],actor='product-user',role='product',revision=2)
    compiled = management.materialize(raw)
    assert compiled['management']['placement']['Primary']['host_count'] == 3
    assert compiled['management']['licensing']['Primary']['openshift']['quantity'] == 3
    assert next(n for n in compiled['nodes'] if n['id'] == worker['id'])['sku'] == 'NTT-OCP-NODE-BM'


def test_unsized_dr_application_scope_is_unknown_instead_of_zero_demand():
    raw = solution(recovery=True)
    raw['nodes'].append({**raw['nodes'][0], 'id':'recovery-app', 'sku':'custom', 'quantity':1,
                         'zone':'Recovery', 'recovery_of':'app', 'requirement_kind':'service'})
    compiled = management.materialize(raw)
    recovery = compiled['management']['placement']['Recovery']
    assert recovery['status'] == 'unknown' and recovery['missing_sizing'] == ['recovery-app']
    assert any(check['key'] == 'management-placement-Recovery' for check in management.findings(compiled))
    assert not diagram.lint(compiled)


def attestations(raw):
    reviews = [
        ('recovery_objectives', {'rpo_minutes':15, 'rto_minutes':60, 'source':'Signed recovery objectives SLO-123'}, 'architect'),
        ('owner', {'service_owner':'Customer application owner', 'source':'Service ownership record SO-42'}, 'architect'),
        ('guest_support', {'certified_guest_source':'Approved guest certification matrix G-123'}, 'delivery'),
        ('backup_support', {'platform_version':'OpenShift 4.19', 'backup_support_source':'Backup support matrix B-123'}, 'delivery'),
    ]
    if raw['platform'] == 'openshift_virtualization':
        reviews.append(('entitlement', {'edition':'OpenShift Platform Plus', 'contract_reference':'NTT edition and socket-pair agreement C-123'}, 'product'))
    for revision, (kind, fields, role) in enumerate(reviews, 2):
        raw = management.attest_platform(raw, kind, fields, actor='provisioned-'+role, role=role, revision=revision)
    return raw


@pytest.mark.parametrize('target', ['openshift_virtualization', 'aws', 'azure', 'gcp'])
def test_platform_evidence_clears_only_the_current_graph_checklists(target):
    raw = management.materialize(solution(target))
    assert len([check for check in management.findings(raw) if check['key'].startswith('management-attestation-')]) == 4
    reviewed = attestations(raw)
    assert not management.findings(reviewed)
    assert all(record['status'] == 'current' for record in reviewed['management']['attestations'].values())
    assert management.materialize(reviewed) == reviewed
    assert reviewed['facts']['rpo_minutes'] == 15 and reviewed['facts']['rto_minutes'] == 60
    if target == 'openshift_virtualization':
        assert reviewed['management']['licensing']['Primary']['openshift']['status'] == 'satisfied'
    revised = deepcopy(reviewed)
    revised['nodes'][0]['quantity'] += 1
    assert any(check['key'] == 'management-attestation-guest_support' for check in management.findings(revised))
    stale = management.materialize(revised)
    assert all(record['status'] == 'stale' for record in stale['management']['attestations'].values())
    assert not diagram.lint(stale)  # Evidence gates release, not a draft architecture export.


def test_evidence_is_bound_to_sizing_product_mapping_and_explicit_objectives_not_layout():
    raw = attestations(management.materialize(solution()))
    fingerprint = management.attestation_fingerprint(raw)
    raw['nodes'][1]['position'] = {'x':1234, 'y':5678}
    moved = management.materialize(raw)
    assert moved['nodes'][1]['position'] == {'x':1234, 'y':5678}
    assert management.attestation_fingerprint(moved) == fingerprint
    assert all(record['status'] == 'current' for record in moved['management']['attestations'].values())
    changed = deepcopy(raw)
    worker = next(entry for entry in changed['management']['nodes'].values() if entry['role'] == 'worker')
    worker['host_profile']['allocatable_memory_gib'] -= 1
    assert management.attestation_fingerprint(changed) != fingerprint
    node = next(n for n in raw['nodes'] if raw['management']['nodes'].get(n['id'], {}).get('role') == 'bastion')
    node.update(sku='vm-m',note='Approved bastion mapping under catalog CR-123.')
    management.record_product_mapping(raw,node['id'],actor='product-user',role='product',revision=9)
    mapped = management.materialize(raw)
    assert all(record['status'] == 'stale' for record in mapped['management']['attestations'].values())
    objectives = management.attest_platform(moved,'recovery_objectives',{'rpo_minutes':5,'rto_minutes':30,'source':'Changed signed objectives CR-321'},actor='architect-user',role='architect',revision=10)
    assert objectives['management']['attestations']['recovery_objectives']['status'] == 'current'
    assert objectives['management']['attestations']['owner']['status'] == 'stale'


def test_platform_attestation_rejects_wrong_roles_undeclared_fields_and_missing_sources():
    raw = management.materialize(solution())
    fields = {'edition':'OpenShift Platform Plus','contract_reference':'NTT agreement C-123'}
    with pytest.raises(ValueError, match='reviewer'):
        management.attest_platform(raw,'entitlement',fields,actor='sales-user',role='sales',revision=2)
    with pytest.raises(ValueError, match='required fields'):
        management.attest_platform(raw,'entitlement',{**fields,'approved':True},actor='product-user',role='product',revision=2)
    with pytest.raises(ValueError, match='characters'):
        management.attest_platform(raw,'entitlement',{**fields,'contract_reference':'ok'},actor='product-user',role='product',revision=2)
    with pytest.raises(ValueError, match='RPO'):
        management.attest_platform(raw,'recovery_objectives',{'rpo_minutes':float('nan'),'rto_minutes':60,'source':'Signed SLO source CR-12'},actor='architect-user',role='architect',revision=2)


def test_host_resilience_rule_uses_physical_profiles_without_double_ram_reserve():
    from services.ntt.rules import evaluate, SEED, signature
    raw = solution()
    raw.update(mode='dedicated', answers={}, facts={'required_vcpu':100, 'required_ram_gb':1800,
               'failed_hosts':1, 'cpu_ratio':1, 'overhead_fraction':.1}, evidence={})
    compiled = management.materialize(raw)
    rule = next(r for r in SEED if r['kind'] == 'host_resilience')
    compiled['evidence'][rule['id']] = {'status':'satisfied', 'rule_signature':signature(rule), 'note':'Reviewed R760 build and workload inventory.'}
    result = evaluate(compiled, [rule])[0]
    assert result['status'] == 'satisfied'
    assert result['calculation']['surviving_vcpu'] == 115.2
    assert result['calculation']['surviving_ram_gib'] == 1844
    worker = next(e for e in compiled['management']['nodes'].values() if e['role'] == 'worker')
    worker['host_profile'].pop('allocatable_memory_gib')
    assert evaluate(compiled, [rule])[0]['status'] == 'unknown'


def test_shared_worker_profile_can_trigger_host_resilience_without_a_dedicated_sku():
    from services.ntt.rules import evaluate, SEED
    raw = solution()
    raw.update(answers={}, facts={'required_vcpu':1000, 'required_ram_gb':10000,
               'failed_hosts':1, 'cpu_ratio':1, 'overhead_fraction':0}, evidence={})
    rule = deepcopy(next(r for r in SEED if r['kind'] == 'host_resilience'))
    rule['scope'] = 'all'
    assert evaluate(management.materialize(raw), [rule])[0]['status'] == 'violated'


def test_invented_retained_backup_reduction_cannot_clear_without_measured_source():
    from datetime import date, timedelta
    from services.ntt.builder import imported_rules
    from services.ntt.rules import evaluate, signature
    rule = deepcopy(next(r for r in imported_rules() if r['id'] == 'BKP-004'))
    rule.update(owner='Backup lead', review_due=(date.today()+timedelta(days=30)).isoformat())
    raw = solution()
    raw.update(answers={}, facts={'protected_tb':10, 'fulls_retained':2, 'daily_change_pct':5,
               'incrementals_retained':7, 'backup_copies':2, 'reduction_ratio':10, 'repository_tb':5}, evidence={})
    raw['nodes'].append({**raw['nodes'][0], 'id':'backup', 'sku':'backup', 'label':'Backup'})
    assert evaluate(raw, [rule])[0]['status'] == 'unknown'
    evidence = {'status':'satisfied', 'rule_signature':signature(rule), 'note':'Reviewed backup sizing.',
                'actor':'delivery-user', 'role':'delivery'}
    raw['evidence'][rule['id']] = evidence
    assert evaluate(raw, [rule])[0]['status'] == 'unknown'
    evidence.update(measurement_source='Backup representative restore test report B-42', measured_reduction_ratio=10)
    assert evaluate(raw, [rule])[0]['status'] == 'satisfied'
    evidence['measured_reduction_ratio'] = 2
    assert evaluate(raw, [rule])[0]['status'] == 'unknown'


@pytest.mark.parametrize('target', ['aws', 'azure', 'gcp'])
def test_hyperscaler_stencil_has_real_boundaries_and_management(target):
    result = management.materialize(solution(target, recovery=True))
    meta = result['management']['nodes']
    for zone in ('Primary', 'Recovery'):
        roles = {meta[n['id']]['role'] for n in result['nodes'] if n['zone'] == zone and n['id'] in meta}
        assert management.CLOUD_REQUIRED <= roles
    included = [n for n in result['nodes'] if management.included(result, n['id'])]
    assert len(included) == 10
    assert not diagram.lint(result)
    assert management.materialize(result) == result
    assert meta['app']['parent'] in {n['id'] for n in result['nodes']}


def test_lint_fails_closed_on_empty_management_dangling_edges_or_vmware_family():
    assert any(i['key'] == 'management-missing' for i in diagram.lint(solution()))
    base = management.materialize(solution())
    dangling = deepcopy(base)
    dangling['edges'].append({'id': 'broken', 'source': 'app', 'target': 'absent', 'label': 'bad'})
    with pytest.raises(diagram.DiagramError, match='lint'):
        diagram.to_d2(dangling)
    forbidden = deepcopy(base)
    forbidden['nodes'][0]['template_sku'] = 'NTT-VMW-VCF-CORE'
    assert any(i['key'].startswith('graph-forbidden-') for i in diagram.lint(forbidden))


def test_graph_projection_is_deterministic_escapes_labels_and_does_not_add_implicit_nodes():
    raw = solution()
    raw['nodes'][0]['label'] = 'App " }\\n rogue -> injected { '
    result = management.materialize(raw)
    d2 = diagram.to_d2(result)
    assert d2 == diagram.to_d2(deepcopy(result))
    assert d2.count(' -> ') == len(result['edges']) + 1  # One literal arrow in the safely quoted label.
    assert '\\"' in d2
    assert 'tala' not in d2.lower()
    assert len(diagram._keys(result)) == len(result['nodes'])
    with pytest.raises(diagram.DiagramError, match='open-source'):
        diagram.render_svg(d2, layout='tala')


def test_fixed_icon_map_is_local_and_pinned_to_reviewed_sources():
    manifest = json.loads((diagram.ASSETS / 'manifest.json').read_text())
    for roles in diagram.ICON_MAP.values():
        for filename in roles.values():
            data = (diagram.ASSETS / filename).read_bytes()
            assert hashlib.sha256(data).hexdigest() == manifest['files'][filename]['sha256']
            assert ET.fromstring(data).tag.endswith('svg')


@pytest.mark.skipif(not shutil.which('d2'), reason='Pinned D2 CLI required for actual rendering')
@pytest.mark.parametrize('target', ['openshift_virtualization', 'aws', 'azure', 'gcp'])
def test_actual_d2_cli_renders_svg_and_export_is_not_a_quote(target):
    result = management.materialize(solution(target))
    artifact = diagram.export(result)
    assert artifact['svg'] == diagram.export(result)['svg']
    assert artifact['renderer'] == 'd2-v0.9.0'
    assert ET.fromstring(artifact['svg']).tag.endswith('svg')
    assert artifact['is_quote'] is False and artifact['released'] is False
    assert len(artifact['graph_sha256']) == 64
    assert artifact['d2'] == diagram.to_d2(result)
    assert artifact['mermaid'] == diagram.to_mermaid(result)
    for element in ET.fromstring(artifact['svg']).iter():
        if element.tag.endswith('image'):
            href = element.get('{http://www.w3.org/1999/xlink}href') or element.get('href', '')
            assert href.startswith('data:image/')
