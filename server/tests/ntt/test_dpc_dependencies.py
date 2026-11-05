from copy import deepcopy

from services.ntt import catalog, domain, dpc, rule_automation, topology
from services.ntt.builder import imported_rules
from services.ntt.design import compile_solution


def compiled():
    state = domain.new_solution('Private workload migration', 'dedicated', '2 Linux VMs, storage and backup; no DR')
    state['platform'] = 'openshift_virtualization'
    state.setdefault('facts', {})['allocated_public_ips'] = 3
    return dpc.activate(state, management_host_count=3)


def by_role(state, role):
    return [n for n in state['nodes'] if state['management']['nodes'].get(n['id'], {}).get('role') == role]


def result(state):
    rule = next(rule for rule in imported_rules() if rule['id'] == 'SEC-001')
    return rule_automation.evaluate(rule, state)


def test_dpc_compiles_priced_physical_circuit_registry_and_firewall_dependencies():
    state = compiled()
    nodes = {node['id']: node for node in state['nodes']}
    entries = catalog.items_for(dpc.PRICEBOOK)
    for role in ('internet_circuit', 'registry', 'public_ip', 'threat_prevention'):
        members = by_role(state, role)
        assert len(members) == 1
        node = members[0]
        item = entries[node['sku']]
        assert item['price'] > 0 and item['price_status'] == 'estimated' and item['requires_approval']
        origin = state['management']['nodes'][node['id']]['origin']
        assert origin['context'] == dpc.origin_context(node, role, dpc.PRICEBOOK)
        assert origin['rule_ids']
    registry = by_role(state, 'registry')[0]
    backing = [nodes[e['target']] for e in state['edges'] if e['source'] == registry['id'] and nodes[e['target']]['sku'] == 'file']
    assert len(backing) == 1
    assert state['management']['nodes'][backing[0]['id']]['cost_treatment'] == 'included'
    assert by_role(state, 'public_ip')[0]['quantity'] == 3
    assert by_role(state, 'threat_prevention')[0]['quantity'] == 2
    assert domain.price(state)['complete']


def test_dpc_role_segments_survive_ordinary_recompile():
    state = compile_solution(compiled())
    assert {n['security_zone'] for n in by_role(state, 'management_host')} == {'management'}
    assert {n['security_zone'] for n in by_role(state, 'control_plane')} == {'management'}
    assert {n['security_zone'] for n in by_role(state, 'backup')} == {'backup'}
    assert {n['security_zone'] for n in by_role(state, 'ingress_load_balancer')} == {'partner_dmz'}
    assert compile_solution(state) == state


def test_legacy_dpc_segments_are_corrected_on_apply_not_by_reading():
    state = compiled()
    for node in state['nodes']:
        node['security_zone'] = 'shared_services'
    state['facts']['ha_required'] = False
    before = deepcopy(state)
    changed = compile_solution(state)
    assert state == before
    assert changed['facts']['ha_required'] is True
    assert by_role(changed, 'firewall')[0]['quantity'] == 2
    assert by_role(changed, 'ingress_load_balancer')[0]['quantity'] == 2
    assert by_role(changed, 'backup')[0]['security_zone'] == 'backup'
    assert {n['security_zone'] for n in by_role(changed, 'management_host')} == {'management'}
    assert by_role(changed, 'ingress_load_balancer')[0]['security_zone'] == 'partner_dmz'
    assert not changed.get('recovery_region')
    assert not any(n['zone'] == 'Recovery' for n in changed['nodes'])


def test_normal_openshift_modes_have_distinct_management_and_backup_zones():
    for mode in ('shared', 'dedicated', 'hybrid'):
        state = domain.new_solution('Private workloads', mode, '2 VMs with backup, no DR')
        state['platform'] = 'openshift_virtualization'
        changed = compile_solution(state)
        assert changed['facts']['ha_required'] is True
        assert {n['security_zone'] for n in by_role(changed, 'control_plane')} == {'management'}
        assert {n['security_zone'] for n in by_role(changed, 'backup')} == {'backup'}
        assert all(n['security_zone'] == 'backup' for n in changed['nodes'] if topology.role(n) == 'backup')
        assert not any(n['zone'] == 'Recovery' for n in changed['nodes'])


def test_service_estimates_are_one_time_and_remain_unapproved():
    entries = catalog.items_for(dpc.PRICEBOOK)
    for ident, price in (('NTT-MIG-VM-S', 150), ('NTT-PS-ONBOARD', 1500)):
        assert entries[ident]['one_time'] and entries[ident]['price'] == price
        assert entries[ident]['price_status'] == 'estimated'
        assert entries[ident]['requires_approval']


def test_firewall_complete_graph_has_only_external_review_obligations():
    outcome = result(compiled())
    assert outcome['status'] == 'unknown' and outcome['review_ready']
    assert set(outcome['missing']) == {'threat_prevention_entitlement:Primary', 'firewall_siem_and_management_scope:Primary'}


def test_firewall_known_subscription_shortage_cannot_be_attested_away():
    state = compiled()
    by_role(state, 'threat_prevention')[0]['quantity'] = 1
    outcome = result(state)
    assert outcome['status'] == 'violated' and not outcome['review_ready']
    assert any('threat_subscription_quantity' in row for row in outcome['calculation']['failures'])


def test_firewall_known_public_ip_mismatch_is_a_failure():
    state = compiled()
    state['facts']['allocated_public_ips'] = 4
    outcome = result(state)
    assert outcome['status'] == 'violated' and not outcome['review_ready']
    assert any('public_ip_quantity' in row for row in outcome['calculation']['failures'])


def test_primary_and_recovery_ip_allocations_are_independent():
    state = compiled()
    state['recovery_region'] = 'Bengaluru'
    state['facts']['dr_public_ips'] = 5
    state = compile_solution(state)
    counts = {node['zone']: node['quantity'] for node in by_role(state, 'public_ip')}
    assert counts == {'Primary': 3, 'Recovery': 5}


def test_firewall_missing_public_ip_configuration_is_not_reviewable():
    state = compiled()
    state['facts'].pop('allocated_public_ips')
    outcome = result(state)
    assert outcome['status'] == 'unknown' and not outcome['review_ready']
    assert 'allocated_public_ips' in outcome['missing']
    assert 'allocated_public_ips' not in outcome['reviewable_missing']


def test_firewall_missing_management_relationship_is_a_failure():
    state = compiled()
    firewall = by_role(state, 'firewall')[0]['id']
    operations = by_role(state, 'operations')[0]['id']
    state['edges'] = [e for e in state['edges'] if (e['source'], e['target']) != (firewall, operations)]
    assert result(state)['status'] == 'violated'


def test_explicit_disks_do_not_fan_out_to_other_guests_and_keep_manual_edges():
    state = domain.new_solution('Per-VM disks', 'dedicated', '2 VMs, no DR')
    template = next(node for node in state['nodes'] if catalog.is_vm(node['sku']))
    state['nodes'] = []
    for ident in ('app-a', 'app-b'):
        state['nodes'].append({**deepcopy(template), 'id': ident, 'quantity': 1, 'architecture_role': 'app'})
        state['nodes'].append({**deepcopy(template), 'id': ident + '-disk', 'sku': 'NTT-BLK-STD', 'quantity': 128, 'architecture_role': 'storage'})
    state['workload_inputs'] = {ident: {'disk_os_node_ids': [ident + '-disk'], 'disk_app_node_ids': [], 'disk_data_node_ids': [], 'disk_logs_node_ids': [], 'disk_temp_node_ids': []} for ident in ('app-a', 'app-b')}
    state['edges'] = [{'id': 'manual-audit', 'source': 'app-a', 'target': 'app-b', 'label': 'Explicit application dependency', 'kind': 'dependency'}]
    state = topology.wire(state)
    pairs = {(edge['source'], edge['target']) for edge in state['edges']}
    assert ('app-a', 'app-a-disk') in pairs and ('app-b', 'app-b-disk') in pairs
    assert ('app-a', 'app-b-disk') not in pairs and ('app-b', 'app-a-disk') not in pairs
    assert any(edge['id'] == 'manual-audit' for edge in state['edges'])
    assert not any(topology.role(node) == 'database' for node in state['nodes'])


def test_gib_disks_remain_pure_allocations_on_recompile():
    state = compiled()
    template = state['nodes'][0]
    state['nodes'].append({**deepcopy(template), 'id': 'precise-gib-disk', 'sku': 'NTT-BLK-STD', 'quantity': 128,
                           'label': 'Explicit OS volume', 'architecture_role': 'storage'})
    state = compile_solution(state)
    entry = state['management']['nodes']['precise-gib-disk']
    assert entry['role'] == 'volume_allocation' and entry['cost_treatment'] == 'included'
    assert entry['covered_by'] == by_role(state, 'pure_storage')[0]['id']
    assert not any(line['node'] == 'precise-gib-disk' for line in domain.price(state)['lines'])
