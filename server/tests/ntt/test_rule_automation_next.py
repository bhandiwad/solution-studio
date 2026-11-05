from copy import deepcopy

import pytest

from services.ntt import builder, catalog, domain, dpc, rule_automation, rules


def policy(ident):
    rule = deepcopy(next(item for item in builder.imported_rules() if item['id'] == ident))
    rule.update(owner='Platform policy owner', review_due='2035-01-01', review_note='Reviewed target-specific scope; VMware-only clauses do not apply.')
    return rule


def estate(recovery=False):
    raw = domain.new_solution('Declared environment', 'dedicated', '4 VMs, 1 TB storage, backup, no DR')
    template = deepcopy(next(node for node in raw['nodes'] if catalog.is_vm(node['sku'])))
    raw['nodes'] = [node for node in raw['nodes'] if not catalog.is_vm(node['sku'])]
    raw['workloads'] = []
    for index in range(4):
        node = {**deepcopy(template), 'id': f'intake-{index + 1}', 'quantity': 1}
        raw['nodes'].append(node)
        raw['workloads'].append({'id': f'workload-{index + 1}', 'name': f'workload-{index + 1}', 'vcpu': 2, 'ram_gib': 8,
                                'guest_os': 'Red Hat Enterprise Linux 9 (64-bit)',
                                'environment': 'production' if index < 2 else 'nonproduction',
                                'environment_label': 'PRD' if index < 2 else 'DEV',
                                'environment_source': 'annotation', 'environment_status': 'reported',
                                'cluster_label': 'Primary'})
    if recovery:
        raw['recovery_region'] = 'Bengaluru'
        raw['nodes'].append({**deepcopy(raw['nodes'][-1]), 'id': 'dr-guest', 'zone': 'Recovery', 'recovery_of': 'intake-4'})
    return dpc.activate(raw)


def evaluate(ident, solution):
    return rule_automation.evaluate(policy(ident), solution)


def role_nodes(solution, role, zone='Primary'):
    return [node for node in solution['nodes'] if node['zone'] == zone
            and solution['management']['nodes'].get(node['id'], {}).get('role') == role]


@pytest.mark.parametrize('ident', ['GOV-011', 'CMP-007', 'CMP-015', 'COM-001'])
def test_complete_supported_inputs_pass_without_fabricated_evidence_and_do_not_mutate(ident):
    solution = estate()
    before = deepcopy(solution)
    outcome = rules.evaluate(solution, [policy(ident)])[0]
    assert outcome['status'] == 'satisfied'
    assert outcome['calculation'] and not outcome['missing']
    assert outcome['trace']['adapter_version'] == rule_automation.VERSION
    assert solution == before and not solution.get('evidence')


def test_environment_inventory_does_not_generate_missing_nonproduction_or_confirm_name_hints():
    solution = estate()
    for record in solution['workloads']:
        record.update(environment='production', environment_label='PRD')
    before = deepcopy(solution)
    r = evaluate('GOV-011', solution)
    assert r['status'] == 'unknown' and 'nonproduction_environment_scope' in r['missing']
    assert solution == before
    solution = estate()
    solution['workloads'][2]['environment_status'] = 'inferred'
    assert 'declared_environment:intake-3' in evaluate('GOV-011', solution)['missing']


def test_environment_counts_preserve_exact_labels_and_quantities():
    solution = estate()
    r = evaluate('GOV-011', solution)
    assert (r['calculation']['production_instances'], r['calculation']['nonproduction_instances']) == (2, 2)
    assert {row['label'] for row in r['calculation']['workloads']} == {'PRD', 'DEV'}
    solution['workloads'] = []
    assert evaluate('GOV-011', solution)['status'] == 'unknown'


def test_minimum_counts_workers_per_site_not_management_hosts():
    solution = estate(recovery=True)
    workers = role_nodes(solution, 'worker', 'Recovery')
    solution['nodes'].remove(workers[-1])
    result = evaluate('CMP-007', solution)
    assert result['status'] == 'violated'
    recovery = next(row for row in result['calculation']['pools'] if row['zone'] == 'Recovery')
    assert recovery['host_count'] == 2 and recovery['minimum'] == 3
    assert len(role_nodes(solution, 'management_host', 'Recovery')) == 3


def test_nonproduction_needs_two_workers_and_production_four_is_recommendation():
    solution = estate()
    r = evaluate('CMP-007', solution)
    assert r['status'] == 'satisfied'
    assert r['calculation']['pools'][0]['recommended'] == 4
    assert not r['calculation']['pools'][0]['maintenance_recommendation_met']
    solution['management']['production'] = False
    solution['nodes'].remove(role_nodes(solution, 'worker')[-1])
    assert evaluate('CMP-007', solution)['status'] == 'satisfied'
    solution['nodes'].remove(role_nodes(solution, 'worker')[-1])
    assert evaluate('CMP-007', solution)['status'] == 'violated'


def test_minimum_is_not_pooled_across_isolated_clusters():
    solution = estate()
    workers = role_nodes(solution, 'worker')
    for index, node in enumerate(workers):
        solution['management']['nodes'][node['id']]['pool'] = 'One' if index < 2 else 'Two'
    r = evaluate('CMP-007', solution)
    assert r['status'] == 'violated' and len(r['calculation']['failures']) == 2


def test_image_deployment_or_managed_os_does_not_replace_rhel_licence_population():
    solution = estate()
    licence = role_nodes(solution, 'rhel_entitlement')[0]
    licence['quantity'] = 3
    assert evaluate('CMP-015', solution)['status'] == 'violated'
    solution['nodes'].remove(licence)
    assert role_nodes(solution, 'image_deployment')
    assert evaluate('CMP-015', solution)['status'] == 'violated'


def test_os_mapping_is_per_site_and_unknown_or_custom_images_remain_open():
    solution = estate(recovery=True)
    assert evaluate('CMP-015', solution)['status'] == 'satisfied'
    solution['nodes'].remove(role_nodes(solution, 'rhel_entitlement', 'Recovery')[0])
    assert evaluate('CMP-015', solution)['status'] == 'violated'
    solution = estate()
    solution['workloads'][0]['guest_os'] = ''
    assert 'guest_os:intake-1' in evaluate('CMP-015', solution)['missing']
    solution = estate()
    solution['workloads'][0]['customer_built_image'] = True
    assert evaluate('CMP-015', solution)['status'] == 'unknown'


def test_windows_coverage_uses_physical_core_metric_and_not_vm_or_thread_count():
    solution = estate()
    solution['workloads'][0]['guest_os'] = 'Microsoft Windows Server 2022 (64-bit)'
    solution = dpc.materialize(solution)
    r = evaluate('CMP-015', solution)
    assert r['status'] == 'satisfied'
    windows = next(row for row in r['calculation']['coverage'] if row.get('family') == 'windows_server')
    assert windows['guest_instances'] == 1 and windows['required_units'] == 192
    assert windows['purchased_units'] == 192


def test_byol_record_must_be_explicitly_scoped_to_guest_and_does_not_claim_rights():
    solution = estate()
    solution['workloads'][0]['guest_os'] = 'Ubuntu 24.04 LTS'
    node = {'id': 'byol', 'sku': 'NTT-LIC-BYOL-RECORD', 'quantity': 1, 'zone': 'Primary',
            'note': 'Customer entitlement record for workload intake-1.'}
    solution['nodes'].append(node)
    assert evaluate('CMP-015', solution)['status'] == 'violated'
    solution['edges'].append({'id': 'byol-scope', 'source': 'intake-1', 'target': 'byol'})
    r = evaluate('CMP-015', solution)
    assert r['status'] == 'satisfied'
    assert any(row.get('coverage') == 'scoped_byol_record' for row in r['calculation']['coverage'])
    assert 'rights remain separate' in r['finding']


def test_bom_boundary_rejects_shared_internal_hosts_and_duplicate_dpc_allocations():
    solution = estate()
    role_nodes(solution, 'worker')[0]['placement'] = 'shared'
    assert evaluate('COM-001', solution)['status'] == 'violated'
    solution = estate()
    guest = next(node for node in solution['nodes'] if node['id'] == 'intake-1')
    solution['management']['nodes'][guest['id']]['cost_treatment'] = 'catalog'
    r = evaluate('COM-001', solution)
    assert r['status'] == 'violated'
    assert 'double_billed_logical_allocation:intake-1' in r['calculation']['failures']


def test_unknown_catalog_line_is_not_sellable_by_default():
    solution = estate()
    solution['nodes'].append({'id': 'custom-line', 'sku': 'custom', 'label': 'Unmapped offering', 'quantity': 1, 'zone': 'Primary'})
    r = evaluate('COM-001', solution)
    assert r['status'] == 'unknown' and 'sellable_catalog_mapping:custom-line' in r['missing']


def test_backup_copy_in_recovery_is_not_an_application_cluster():
    solution = estate()
    solution['nodes'].append({'id': 'archive', 'sku': 'backup-repo', 'quantity': 1, 'zone': 'Recovery', 'architecture_role': 'backup'})
    r = evaluate('CMP-007', solution)
    assert r['status'] == 'satisfied'
    assert [row['zone'] for row in r['calculation']['pools']] == ['Primary']


def test_empty_design_has_unknown_bom_boundary():
    solution = estate()
    solution['nodes'] = []
    r = evaluate('COM-001', solution)
    assert r['status'] == 'unknown' and r['missing'] == ['customer_bom']
