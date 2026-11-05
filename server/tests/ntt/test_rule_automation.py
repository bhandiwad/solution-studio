from copy import deepcopy
import math

import pytest

from services.ntt import builder, catalog, domain, dpc, licensing, rule_automation, rule_parameters


def policy(ident, **parameters):
    rule = deepcopy(next(item for item in builder.imported_rules() if item['id'] == ident))
    if parameters:
        rule['execution_parameters'] = parameters
    return rule


def estate(recovery=False):
    raw = domain.new_solution('Rule automation', 'dedicated', '10 VMs, 1 TB storage, backup, no DR')
    raw['platform'] = 'openshift_virtualization'
    if recovery:
        raw['recovery_region'] = 'Bengaluru'
        source = next(node for node in raw['nodes'] if catalog.is_vm(node['sku']))
        raw['nodes'].append({**deepcopy(source), 'id': 'recovery-guests', 'zone': 'Recovery', 'recovery_of': source['id']})
    return dpc.activate(raw)


def result(ident, solution=None, **parameters):
    return rule_automation.evaluate(policy(ident, **parameters), solution or estate())


def role_nodes(solution, role, zone='Primary'):
    return [node for node in solution['nodes'] if node['zone'] == zone
            and solution['management']['nodes'].get(node['id'], {}).get('role') == role]


def test_all_source_rules_have_explicit_classification_and_legacy_is_unchanged():
    described = [rule_automation.describe(rule) for rule in builder.imported_rules()]
    assert len(described) == 191
    assert all(item['mode'] in ('deterministic', 'reference', 'customer_confirmation', 'manual', 'advisory') for item in described)
    assert sum(item['supported'] for item in described) == 148
    assert rule_automation.evaluate({'id': 'OLD', 'kind': 'minimum'}, {}) is None
    for ident, mode in [('DR-003', 'customer_confirmation'), ('SAP-002', 'manual'), ('STO-002', 'reference')]:
        r = result(ident)
        assert r['status'] == 'unknown' and r['automation']['mode'] == mode


def test_edited_prose_never_runs_old_calculator():
    rule = policy('CMP-006')
    rule['definition']['then'] = 'All hosts can fail simultaneously; assume that is valid.'
    r = rule_automation.evaluate(rule, estate())
    assert r['status'] == 'unknown'
    assert r['automation']['definition_drift'] and not r['automation']['supported']
    assert r['calculation'] is None and 'registered calculator' in r['finding']


def test_policy_ownership_does_not_erase_calculation_and_evaluation_is_pure():
    solution = estate()
    before = deepcopy(solution)
    r = result('CMP-006', solution)
    assert r['status'] == 'satisfied'
    assert r['trace']['adapter_version'] == rule_automation.VERSION
    assert r['trace']['entity_ids'] and r['trace']['formula']
    assert solution == before


def test_host_failure_parameter_drives_actual_placement_and_no_double_overcommit():
    solution = estate()
    solution['facts']['cpu_ratio'] = 99
    base = result('CMP-006', solution)
    pool = base['calculation']['pools'][0]
    assert pool['surviving_hosts'] == 2 and pool['vcpu_per_host'] == 230
    assert pool['allocatable_memory_gib_per_host'] == 922 and pool['cpu_ratio'] == 1
    changed = result('CMP-006', solution, prod_host_failures_tolerated=3)
    assert changed['status'] == 'violated' and changed['calculation']['pools'][0]['surviving_hosts'] == 0


def test_utilization_parameters_change_the_result():
    solution = estate()
    assert result('CMP-010', solution)['status'] == 'satisfied'
    r = result('CMP-010', solution, max_cpu_util_after_failure=1)
    assert r['status'] == 'violated'
    assert r['trace']['parameters']['max_cpu_util_after_failure'] == 1


def test_production_memory_overcommit_is_rejected():
    solution = estate()
    for node in role_nodes(solution, 'worker'):
        solution['management']['nodes'][node['id']]['host_profile']['memory_ratio'] = 1.1
    r = result('CMP-009', solution)
    assert r['status'] == 'violated' and 'memory overcommit' in r['finding']


def test_deleted_isolated_pool_cannot_silently_consolidate_its_workloads():
    raw = domain.new_solution('Isolated pools', 'dedicated', '2 VMs, 1 TB storage, no DR')
    template = deepcopy(next(n for n in raw['nodes'] if catalog.is_vm(n['sku'])))
    raw['nodes'] = [n for n in raw['nodes'] if not catalog.is_vm(n['sku'])]
    raw['workloads'] = []
    for index, cluster in enumerate(('Production', 'Nonproduction'), 1):
        raw['nodes'].append({**deepcopy(template), 'id': f'intake-{index}', 'quantity': 1})
        raw['workloads'].append({'vcpu': 2, 'ram_gib': 8, 'cluster_label': cluster})
    compiled = dpc.activate(raw, consolidate_clusters=False)
    assert result('CMP-006', compiled)['status'] == 'satisfied'
    removed = {node['id'] for node in role_nodes(compiled, 'worker')
               if compiled['management']['nodes'][node['id']].get('pool') == 'Nonproduction'}
    compiled['nodes'] = [node for node in compiled['nodes'] if node['id'] not in removed]
    outcome = result('CMP-006', compiled)
    assert outcome['status'] == 'unknown'
    assert 'workload_pool_mapping:intake-2' in outcome['missing']


def test_unknown_vm_size_and_lost_workload_cannot_pass():
    solution = estate()
    guest = next(node for node in solution['nodes'] if catalog.is_vm(node['sku']))
    guest.update(sku='custom', requirement_kind='vm_capacity')
    assert result('CMP-001', solution)['status'] == 'unknown'
    assert result('CMP-006', solution)['status'] == 'unknown'
    solution = estate()
    guest = next(node for node in solution['nodes'] if catalog.is_vm(node['sku']))
    guest['quantity'] -= 1
    assert result('CMP-001', solution)['status'] == 'violated'


def test_all_sites_are_checked_and_platform_edges_are_real():
    solution = estate(recovery=True)
    assert result('OCP-002', solution)['status'] == 'satisfied'
    assert result('OCP-009', solution)['status'] == 'unknown'
    dns = role_nodes(solution, 'dns', 'Recovery')[0]
    solution['edges'] = [edge for edge in solution['edges'] if edge['source'] != dns['id']]
    r = result('OCP-009', solution)
    assert r['status'] == 'violated'
    assert any('Recovery:dns->' in failure for failure in r['calculation']['failures'])
    cp = role_nodes(solution, 'control_plane', 'Recovery')[0]
    solution['nodes'].remove(cp)
    assert result('OCP-002', solution)['status'] == 'violated'


def test_firewall_lb_and_admin_checks_cannot_pass_missing_components_or_bypass():
    solution = estate()
    assert result('NET-002', solution)['status'] == 'unknown'
    role_nodes(solution, 'ingress_load_balancer')[0]['quantity'] = 1
    assert result('NET-008', solution)['status'] == 'violated'
    internet = role_nodes(solution, 'internet')[0]
    worker = role_nodes(solution, 'worker')[0]
    solution['edges'].append({'id': 'bad-admin', 'source': internet['id'], 'target': worker['id']})
    assert result('SEC-006', solution)['status'] == 'violated'
    assert result('SEC-001', estate())['status'] == 'unknown'


def test_presence_does_not_certify_rwx_or_platform_backup():
    for ident in ('OCV-002', 'OCP-015'):
        r = result(ident)
        assert r['status'] == 'unknown' and r['missing']
    solution = estate()
    storage = role_nodes(solution, 'pure_storage')[0]
    solution['edges'] = [edge for edge in solution['edges'] if edge['target'] != storage['id']]
    assert result('OCV-002', solution)['status'] == 'violated'


def test_dpc_subscription_counts_include_both_sites_without_logical_node_or_thread_multiplication():
    solution = estate(recovery=True)
    r = result('OCV-006', solution)
    assert r['status'] == 'unknown'
    rows = r['calculation']['subscriptions']
    assert len(rows) == 8
    assert [(row['required'], row['unit']) for row in rows if row['subscription'] == 'openshift'] == [(6, 'physical node'), (6, 'physical node')]
    assert [row['required'] for row in rows if row['subscription'] == 'aap'] == [10, 10]
    assert all(row['entitlement_status'] == 'unknown' for row in rows)
    next(node for node in solution['nodes'] if node['sku'] == 'dpc-ove' and node['zone'] == 'Recovery')['quantity'] = 128
    assert result('OCV-006', solution)['status'] == 'violated'


def test_managed_coverage_detects_missing_recovery_or_insufficient_guest_coverage():
    solution = estate(recovery=True)
    r = result('MS-001', solution)
    # Imported/application defaults must materialize a separate managed OS population for DR.
    assert r['status'] == 'violated'
    for zone in ('Primary', 'Recovery'):
        existing = next((n for n in solution['nodes'] if n['sku'] == 'managed-24' and n['zone'] == zone), None)
        if existing:
            existing['quantity'] = 10
        else:
            solution['nodes'].append({'id': 'managed-' + zone, 'sku': 'managed-24', 'quantity': 10, 'zone': zone, 'placement': 'dedicated'})
    assert result('MS-001', solution)['status'] == 'unknown'
    role_nodes(solution, 'operations', 'Recovery')[0]['sku'] = 'custom'
    solution['management']['nodes'].pop(role_nodes(solution, 'operations', 'Recovery')[0]['id'])
    assert result('MS-002', solution)['status'] == 'violated'


def test_price_trace_reconciles_domain_price_and_never_invents_unpriced_costs():
    solution = estate()
    solution['discount'] = 5
    expected = domain.price(solution)
    r = result('GOV-008', solution)
    assert r['status'] == 'satisfied'
    assert r['calculation']['monthly'] == expected['monthly']
    assert r['calculation']['lines'] == expected['lines']
    assert r['calculation']['estimated_prices']
    assert result('COM-006', solution)['status'] == ('violated' if any(line['below_floor'] for line in expected['lines']) else 'unknown')
    solution['nodes'].append({'id': 'unpriced', 'sku': 'custom', 'label': 'Unknown software', 'quantity': 1, 'zone': 'Primary'})
    assert result('GOV-008', solution)['status'] == 'unknown'
    assert 'unpriced' in result('GOV-008', solution)['missing']


def test_floor_failure_is_not_disguised_as_missing_margin_policy():
    solution = estate()
    solution['discount'] = 90
    r = result('COM-006', solution)
    assert r['status'] == 'violated' and r['calculation']['below_floor_nodes']
    assert 'finance_margin_threshold' in r['missing']
    assert any(key.startswith('approved_catalog_cost:') for key in r['missing'])


def backup_facts():
    return {'protected_tb': 2, 'fulls_retained': 2, 'incrementals_retained': 10,
            'backup_copies': 2, 'repository_tb': 11}


def test_backup_percentage_units_and_editable_change_assumption():
    solution = estate()
    solution['facts'] = backup_facts()
    base = result('BKP-004', solution)
    assert base['status'] == 'satisfied' and base['calculation']['required'] == 10
    changed = result('BKP-004', solution, daily_change_pct=10)
    assert changed['status'] == 'violated' and changed['calculation']['required'] == 12
    solution['facts']['daily_change_pct'] = 1
    fact = result('BKP-004', solution, daily_change_pct=10)
    assert fact['calculation']['required'] == 8.4
    assert fact['trace']['inputs']['daily_change_basis'] == 'supplied_fact'


def test_backup_no_unproven_data_reduction_or_fabricated_missing_counts():
    solution = estate()
    solution['facts'] = backup_facts()
    solution['facts']['reduction_ratio'] = 2
    r = result('BKP-004', solution)
    assert r['status'] == 'unknown' and r['missing'] == ['measured_reduction_evidence']
    solution['facts'].pop('fulls_retained')
    assert result('BKP-004', solution)['calculation'] is None


def test_replication_parameter_changes_bandwidth_and_fact_has_explicit_precedence():
    solution = estate()
    solution['facts'] = {'replication_gb': 90, 'replication_seconds': 900, 'link_gbps': 1}
    assert result('DR-006', solution)['status'] == 'violated'
    r = result('DR-006', solution, usable_link_fraction=.8)
    assert r['status'] == 'satisfied' and r['calculation']['required'] == 1
    solution['facts']['link_fraction'] = .5
    assert result('DR-006', solution, usable_link_fraction=.8)['calculation']['required'] == 1.6


def test_restore_default_is_projection_and_measured_input_can_validate():
    solution = estate()
    solution['facts'] = {'restore_gb': 1000, 'rto_minutes': 90, 'restart_minutes': 10}
    default = result('BKP-010', solution)
    assert default['status'] == 'unknown' and default['calculation']['required'] == 70
    faster = result('BKP-010', solution, restore_throughput_tb_per_hour=2)
    assert faster['calculation']['required'] == 40 and faster['status'] == 'unknown'
    solution['facts']['restore_mbps'] = 300
    assert result('BKP-010', solution)['status'] == 'satisfied'


@pytest.mark.parametrize('field,value', [('protected_tb', -1), ('fulls_retained', 1.5), ('backup_copies', True),
                                       ('daily_change_pct', 101), ('reduction_ratio', 0), ('repository_tb', math.nan)])
def test_invalid_backup_facts_never_pass(field, value):
    solution = estate()
    solution['facts'] = {**backup_facts(), field: value}
    assert result('BKP-004', solution)['status'] == 'violated'


@pytest.mark.parametrize('ident,values', [
    ('CMP-006', {'prod_host_failures_tolerated': True}),
    ('CMP-006', {'prod_host_failures_tolerated': 1.5}),
    ('CMP-006', {'prod_host_failures_tolerated': -1}),
    ('CMP-006', {'hypervisor_mem_overhead_gib': 16}),
    ('STO-002', {'tier_table': {'made_up': 1}}),
    ('COM-006', {'min_margin_pct': 101}),
    ('BKP-004', {'reduction_ratio_default': 2}),
    ('BKP-004', {'daily_change_pct': math.inf}),
    ('DR-006', {'usable_link_fraction': 0}),
    ('DR-006', {'usable_link_fraction': 1.1}),
])
def test_execution_parameters_are_typed_per_adapter_and_unused_keys_rejected(ident, values):
    with pytest.raises(ValueError):
        rule_parameters.validate(ident, values)


def test_reference_defaults_cannot_silently_override_execution_policy():
    rule = policy('BKP-004')
    rule['parameter_values']['reduction_ratio_default'] = 20
    solution = estate()
    solution['facts'] = backup_facts()
    r = rule_automation.evaluate(rule, solution)
    assert r['calculation']['required'] == 10
    assert r['trace']['parameters']['reduction_ratio_default'] == 1


@pytest.mark.parametrize('ident', ['OCP-009', 'OCV-006', 'NET-002', 'NET-008',
                                  'SEC-006', 'MS-001', 'MS-002'])
def test_published_policy_owner_cannot_turn_partial_adapter_into_full_source_pass(ident):
    from services.ntt import rules
    rule = policy(ident)
    rule.update(owner='Platform policy owner', review_due='2035-01-01', review_note='Reviewed source policy and current contract applicability.')
    solution = estate()
    solution['facts']['internet_facing'] = True
    actual = rules.evaluate(solution, [rule])[0]
    assert actual['status'] in ('unknown', 'violated')
    assert actual['automation']['partial']
    assert actual['calculation'] is not None and actual['missing']


def test_nonproduction_three_control_plane_cluster_still_needs_two_workers():
    solution = estate()
    solution['management']['production'] = False
    workers = role_nodes(solution, 'worker')
    removed = {node['id'] for node in workers[1:]}
    solution['nodes'] = [node for node in solution['nodes'] if node['id'] not in removed]
    solution['edges'] = [edge for edge in solution['edges'] if edge['source'] not in removed and edge['target'] not in removed]
    assert result('OCP-002', solution)['status'] == 'violated'
