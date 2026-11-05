from copy import deepcopy

import pytest

from services.ntt import builder, catalog, dpc, rule_controls as controls


def solution():
    return {'platform': 'openshift_virtualization', 'mode': 'dedicated', 'region': 'Mumbai', 'recovery_region': 'Bengaluru',
            'pricebook': dpc.PRICEBOOK, 'term': 36, 'discount': 0, 'facts': {}, 'workload_inputs': {}, 'nodes': [], 'edges': [],
            'management': {'profile': 'ntt_dpc', 'nodes': {}}, 'workloads': []}


def add(value, ident, sku, *, quantity=1, zone='Primary', role=None, **fields):
    node = {'id': ident, 'sku': sku, 'label': ident, 'quantity': quantity, 'zone': zone, 'placement': 'dedicated', **fields}
    value['nodes'].append(node)
    if role: value['management']['nodes'][ident] = {'role': role, 'cost_treatment': 'catalog'}
    return node


def link(value, source, target, kind='dependency'):
    value['edges'].append({'id': source + '-' + target + '-' + kind, 'source': source, 'target': target, 'kind': kind})


def inputs(value, node, **fields):
    value['workload_inputs'].setdefault(node['id'], {}).update(fields)


def run(ident, value, **parameters):
    rule = next(r for r in builder.imported_rules() if r['id'] == ident)
    defaults = {p['key']: p['default'] for p in controls.PARAMETER_SCHEMAS[ident]}
    return controls.REGISTRY[ident](rule, value, {**defaults, **parameters})


def catalog_patch(monkeypatch, value, extra):
    book = deepcopy(catalog.items_for(value['pricebook']))
    book.update(extra)
    monkeypatch.setattr(catalog, 'items_for', lambda *_: book)


def entry(code, *, unit='unit / month', family='network', category='Network', price=1, **kw):
    return {'sku': code, 'unit': unit, 'family': family, 'category': category, 'price': price, 'currency': 'USD', **kw}


def disk_solution():
    value = solution(); vm = add(value, 'intake-1', 'vm-m', architecture_role='app')
    value['workloads'] = [{'id': 'original-1', 'guest_os': 'RHEL 9', 'disk_gib': 100}]
    disk = add(value, 'os-volume', 'block')
    link(value, vm['id'], disk['id'])
    inputs(value, vm, disk_os_node_ids=['os-volume'], disk_app_node_ids=[], disk_data_node_ids=[], disk_logs_node_ids=[], disk_temp_node_ids=[])
    return value, vm, disk


def test_disk_purpose_uses_real_graph_capacity_and_editable_os_default():
    value, vm, disk = disk_solution()
    before = deepcopy(value)
    assert run('STO-001', value)['status'] == 'satisfied'
    assert value == before
    assert run('STO-001', value, os_disk_linux_gib=1000)['status'] == 'violated'
    value['workload_inputs'][vm['id']]['disk_data_node_ids'] = [disk['id']]
    assert run('STO-001', value)['status'] == 'violated'


def test_temporary_disk_cannot_be_backed_up_or_replicated():
    value, vm, _ = disk_solution(); temp = add(value, 'temp', 'block'); link(value, vm['id'], temp['id'])
    inputs(value, vm, disk_temp_node_ids=['temp']); inputs(value, temp, temp_backup_mode='excluded', temp_replication_mode='excluded')
    assert run('STO-001', value)['status'] == 'satisfied'
    link(value, temp['id'], 'backup', 'backup')
    assert run('STO-001', value)['status'] == 'violated'


def test_scoped_capacity_facts_cannot_leak_from_global_or_another_component():
    value, vm, _ = disk_solution()
    value['workload_inputs'] = {}; value['facts']['disk_os_node_ids'] = ['os-volume']
    result = run('STO-001', value)
    assert result['status'] == 'unknown'
    assert 'workload_inputs:intake-1:disk_os_node_ids' in result['missing']
    assert not result['reviewable_missing']


def test_array_capacity_requires_product_evidence_and_is_multiplied_by_graph_quantity():
    value, vm, disk = disk_solution(); disk['sku'] = 'dpc-pure'; disk['quantity'] = 2
    inputs(value, disk, component_capacity_gib=60)
    result = run('STO-001', value)
    assert result['status'] == 'unknown'
    assert result['calculation']['checks'][0]['total_gib'] == 120
    assert result['reviewable_missing'] == ['storage_component_capacity_reference:os-volume']


def test_snapshot_reserve_is_additional_graph_capacity_and_age_is_enforced():
    value = solution(); volume = add(value, 'protected', 'block', quantity=10); reserve = add(value, 'reserve', 'block')
    value['facts']['snapshot_volume_node_ids'] = ['protected']; link(value, 'protected', 'reserve')
    inputs(value, volume, snapshot_reserve_node_id='reserve', snapshot_max_age_hours=48)
    assert run('STO-008', value)['status'] == 'satisfied'
    assert run('STO-008', value, snapshot_reserve_pct=20)['status'] == 'violated'
    inputs(value, volume, snapshot_reserve_node_id='protected')
    assert run('STO-008', value)['status'] == 'violated'


def test_multiwriter_requires_two_linked_guests_and_rwx_is_not_vendor_certification():
    value, vm, disk = disk_solution(); second = add(value, 'second', 'vm-m'); link(value, 'second', disk['id'])
    value['facts']['multiwriter_volume_node_ids'] = [disk['id']]; inputs(value, disk, storage_class_name='shared-block', storage_access_mode='RWX')
    result = run('STO-009', value)
    assert result['status'] == 'unknown' and result['missing'] == result['reviewable_missing']
    inputs(value, disk, storage_access_mode='RWO')
    assert run('STO-009', value)['status'] == 'violated'


def test_storage_encryption_key_dependency_cannot_point_at_arbitrary_or_remote_node():
    value, _, disk = disk_solution(); key = add(value, 'key', 'custom', role='kms', zone='Recovery')
    value['facts']['encrypted_storage_node_ids'] = [disk['id']]
    inputs(value, disk, storage_class_name='encrypted-block', storage_encryption_mode='encrypted', storage_key_provider_node_id='key')
    link(value, disk['id'], 'key')
    assert run('STO-010', value)['status'] == 'violated'
    key['zone'] = 'Primary'
    result = run('STO-010', value)
    assert result['status'] == 'unknown' and result['reviewable_missing'] == ['storage_class_encryption_capability:os-volume']


def test_object_forecast_archive_capacity_and_pinned_cost_delta(monkeypatch):
    value = solution(); hot = add(value, 'hot', 'object', quantity=100); cold = add(value, 'cold', 'archive', quantity=100)
    catalog_patch(monkeypatch, value, {'object': entry('NTT-OBJ-STD', unit='GiB / month', family='storage_object', category='Storage', price=2),
                                     'archive': entry('NTT-OBJ-ARCH', unit='GiB / month', family='storage_object', category='Storage', price=.5)})
    inputs(value, hot, object_current_gib=100, object_monthly_growth_gib=10, object_review_months=10,
           object_access_pattern='mixed', object_archive_after_days=90, object_cold_fraction_pct=50, object_archive_node_id='cold')
    link(value, 'hot', 'cold')
    result = run('STO-011', value)
    assert result['status'] == 'satisfied'
    row = result['calculation']['checks'][0]
    assert row['forecast_gib'] == 200 and row['archive_required_gib'] == 100 and row['monthly_archive_delta'] == '-150.00'
    cold['quantity'] = 99
    assert run('STO-011', value)['status'] == 'violated'


def test_private_connectivity_quantity_two_is_not_two_diverse_paths(monkeypatch):
    value = solution(); circuit = add(value, 'link', 'circuit', quantity=2)
    catalog_patch(monkeypatch, value, {'circuit': entry('NTT-NET-XCONN', unit='port / month')})
    value['facts'].update(private_link_node_ids=['link'], criticality_tier='T1')
    inputs(value, circuit, customer_router_reference='Router A', carrier_name='Carrier A', bgp_local_asn=64512, bgp_peer_asn=64513, bgp_peer_address='192.0.2.1')
    result = run('NET-005', value)
    assert result['status'] == 'violated'
    assert result['calculation']['checks'][0]['purchased_ports'] == 2


def test_network_diversity_needs_distinct_paths_and_entry_points(monkeypatch):
    value = solution(); first = add(value, 'circuit-a', 'circuit'); second = add(value, 'circuit-b', 'circuit')
    catalog_patch(monkeypatch, value, {'circuit': entry('NTT-NET-XCONN', unit='port / month')})
    value['facts']['resilient_link_node_ids'] = ['circuit-a', 'circuit-b']
    for n in (first, second): inputs(value, n, carrier_name='A', circuit_path_reference='same-path', circuit_entry_point='same-entry')
    assert run('NET-013', value)['status'] == 'violated'
    inputs(value, second, circuit_path_reference='other-path', circuit_entry_point='other-entry')
    result = run('NET-013', value)
    assert result['status'] == 'unknown' and result['reviewable_missing'] == ['carrier_path_and_entry_diversity']


def security_solution():
    value = solution(); firewall = add(value, 'firewall', 'dpc-palo', quantity=2, role='firewall')
    value['facts'].update(site_vpn_required=False)
    inputs(value, firewall, firewall_required_mbps=100, firewall_threat_mbps_each=100, security_failure_units=1, security_load_sharing='active_passive')
    return value, firewall


def test_firewall_ha_pair_is_not_double_the_threat_prevention_throughput():
    value, firewall = security_solution()
    assert run('SEC-003', value)['status'] == 'violated'
    result = run('SEC-003', value, firewall_throughput_headroom_pct=0)
    assert result['status'] == 'unknown'
    assert result['calculation']['checks'][0]['available_mbps'] == 100
    firewall['quantity'] = 1
    assert run('SEC-003', value, firewall_throughput_headroom_pct=0)['status'] == 'violated'


def test_vpn_uses_ipsec_metric_not_plain_firewall_capacity():
    value, firewall = security_solution(); value['facts']['vpn_gateway_node_ids'] = ['firewall']
    inputs(value, firewall, vpn_customer_endpoint_ip='192.0.2.5', vpn_customer_device='Customer appliance', vpn_required_mbps=50, vpn_ipsec_mbps_each=40)
    assert run('NET-006', value)['status'] == 'violated'
    inputs(value, firewall, vpn_ipsec_mbps_each=60)
    result = run('NET-006', value)
    assert result['status'] == 'unknown' and result['calculation']['checks'][0]['available_mbps'] == 60


def test_ha_pair_catalog_is_two_appliances_but_vpn_tunnels_are_not_appliances(monkeypatch):
    value, firewall = security_solution(); firewall['sku'] = 'pair'; firewall['quantity'] = 1
    catalog_patch(monkeypatch, value, {'pair': entry('NTT-SEC-FW-VIRT-Test-small', unit='HA pair / month', category='Security')})
    result = run('SEC-003', value, firewall_throughput_headroom_pct=0)
    assert result['status'] == 'unknown'
    assert result['calculation']['checks'][0]['purchased_appliances'] == 2
    tunnel = add(value, 'vpn', 'NTT-NET-VPN', quantity=100)
    value['facts']['vpn_gateway_node_ids'] = ['vpn']
    inputs(value, tunnel, vpn_customer_endpoint_ip='192.0.2.5', vpn_customer_device='Endpoint', vpn_required_mbps=50,
           vpn_ipsec_mbps_each=100, security_failure_units=0, security_load_sharing='active_active')
    result = run('NET-006', value)
    assert 'underlying_appliance_unit_mapping:vpn' in result['missing']
    assert result['calculation']['checks'][0]['available_mbps'] is None
    assert 'underlying_appliance_unit_mapping:vpn' not in result['reviewable_missing']


def test_dedicated_vendor_mandate_must_match_the_actual_catalog_appliance():
    value, firewall = security_solution()
    value['facts'].update(firewall_vendor_requirement='Fortinet', firewall_policy_control='customer', firewall_regulatory_dedicated=False)
    inputs(value, firewall, shared_firewall_tier_mbps=1000)
    assert run('SEC-002', value)['status'] == 'violated'
    value['facts']['firewall_vendor_requirement'] = 'Palo Alto'
    assert run('SEC-002', value)['status'] == 'unknown'
    firewall['placement'] = 'shared'
    assert run('SEC-002', value)['status'] == 'violated'


def test_committed_bandwidth_uses_graph_quantity_after_failure(monkeypatch):
    value = solution(); node = add(value, 'circuit', 'circuit', quantity=2)
    catalog_patch(monkeypatch, value, {'circuit': entry('NTT-NET-XCONN', unit='port / month')})
    value['facts']['guaranteed_link_node_ids'] = ['circuit']
    inputs(value, node, link_committed_mbps_each=100, link_required_mbps=150, link_failed_units=1)
    assert run('NET-011', value)['status'] == 'violated'
    node['quantity'] = 3
    result = run('NET-011', value)
    assert result['status'] == 'unknown' and result['calculation']['checks'][0]['surviving_committed_mbps'] == 200


def test_bandwidth_billing_units_are_not_counted_as_circuits():
    value = solution(); node = add(value, 'internet', 'dpc-internet', quantity=100)
    value['facts']['guaranteed_link_node_ids'] = ['internet']
    inputs(value, node, link_committed_mbps_each=100, link_required_mbps=1000, link_failed_units=1)
    result = run('NET-011', value)
    assert result['status'] == 'unknown'
    assert 'physical_circuit_unit_mapping:internet' in result['missing']
    assert result['calculation']['checks'][0]['surviving_committed_mbps'] is None


def test_cross_site_latency_does_not_clear_above_threshold_without_app_evidence():
    value = solution(); app = add(value, 'app', 'vm-m', architecture_role='app'); add(value, 'db', 'db', architecture_role='database', zone='Recovery')
    value['facts']['cross_site_app_database'] = True; link(value, 'app', 'db'); inputs(value, app, app_database_rtt_ms=8)
    result = run('NET-012', value)
    assert result['status'] == 'unknown' and 'application_tolerance_above_rtt_threshold:app' in result['reviewable_missing']
    assert 'application_tolerance_above_rtt_threshold:app' not in run('NET-012', value, app_db_max_rtt_ms=10)['missing']
    value['edges'] = []
    assert run('NET-012', value)['missing'] == ['cross_site_app_database_edges']


def test_metered_traffic_requires_priced_actual_gb_line_and_scope(monkeypatch):
    value = solution(); add(value, 'source', 'vm-m'); add(value, 'destination', 'db'); charge = add(value, 'egress', 'egress', quantity=99)
    catalog_patch(monkeypatch, value, {'egress': entry('NTT-NET-EGRESS-GB', unit='GB / month', price=.1)})
    value['facts']['metered_transfer_node_ids'] = ['egress']
    inputs(value, charge, monthly_transfer_gb=100, transfer_source_node_ids=['source'], transfer_destination_node_ids=['destination']); link(value, 'source', 'egress')
    assert run('NET-014', value)['status'] == 'violated'
    charge['quantity'] = 100
    assert run('NET-014', value)['status'] == 'violated'
    link(value, 'egress', 'destination')
    assert run('NET-014', value)['status'] == 'satisfied'


def test_waf_certificate_and_ddos_require_actual_endpoint_edges(monkeypatch):
    value = solution(); app = add(value, 'app', 'vm-m'); add(value, 'waf', 'waf'); add(value, 'cert', 'dpc-certs', role='certificates'); add(value, 'ddos', 'ddos')
    catalog_patch(monkeypatch, value, {'waf': entry('NTT-SEC-WAF', category='Security'), 'ddos': entry('NTT-SEC-DDOS', category='Security')})
    value['facts']['public_web_node_ids'] = ['app']; inputs(value, app, endpoint_waf_node_id='waf', endpoint_certificate_node_id='cert', endpoint_ddos_node_id='ddos')
    assert run('SEC-004', value)['status'] == 'violated'
    assert run('SEC-005', value)['status'] == 'violated'
    link(value, 'waf', 'app'); link(value, 'cert', 'waf'); link(value, 'ddos', 'app')
    assert run('SEC-004', value)['status'] == run('SEC-005', value)['status'] == 'unknown'


def test_domain_controllers_need_two_individual_windows_guests_on_distinct_hosts():
    value = solution(); value['facts']['identity_deployment'] = 'target_domain_controllers'
    for i in (1, 2):
        vm = add(value, f'intake-{i}', 'vm-m'); host = add(value, f'host-{i}', 'dpc-host', role='worker')
        value['workloads'].append({'id': f'source-{i}', 'guest_os': 'Windows Server 2022'})
        inputs(value, vm, identity_role='domain_controller', identity_host_node_id=host['id']); link(value, vm['id'], host['id'])
    result = run('SEC-007', value)
    assert result['status'] == 'unknown' and result['missing'] == result['reviewable_missing']
    inputs(value, value['nodes'][2], identity_host_node_id='host-1'); link(value, 'intake-2', 'host-1')
    assert run('SEC-007', value)['status'] == 'violated'


def test_hsm_pair_must_exist_at_recovery_site_and_be_dedicated():
    value = solution(); value['facts'].update(customer_managed_keys=True, hsm_required=True)
    for site in ('Primary', 'Recovery'):
        add(value, 'vm-' + site, 'vm-m', zone=site); add(value, 'kms-' + site, 'custom', role='kms', zone=site)
    add(value, 'hsm-primary', 'custom', quantity=2, role='hsm')
    assert run('SEC-008', value)['status'] == 'violated'
    recovery = add(value, 'hsm-recovery', 'custom', quantity=2, role='hsm', zone='Recovery')
    assert run('SEC-008', value)['status'] == 'unknown'
    recovery['placement'] = 'shared'
    assert run('SEC-008', value)['status'] == 'violated'


def test_certificate_service_is_not_one_certificate_and_endpoint_inventory_cannot_omit_api():
    value = solution(); ingress = add(value, 'ingress', 'dpc-f5', role='ingress_load_balancer'); api = add(value, 'api', 'dpc-f5', role='api_load_balancer'); cert = add(value, 'cert', 'dpc-certs', role='certificates')
    value['facts']['tls_endpoint_node_ids'] = ['ingress']
    for endpoint in (ingress, api): inputs(value, endpoint, endpoint_certificate_node_id='cert'); link(value, endpoint['id'], 'cert')
    inputs(value, cert, certificate_issuer='Corporate CA', certificate_renewal_owner='Platform delivery', certificate_coverage_node_ids=['ingress', 'api'])
    assert run('SEC-012', value)['status'] == 'violated'
    value['facts']['tls_endpoint_node_ids'].append('api')
    result = run('SEC-012', value)
    assert result['status'] == 'unknown' and result['missing'] == ['certificate_san_and_service_unit_coverage:cert']


def test_residency_covers_actual_recovery_and_remote_support_not_only_prod():
    value = solution(); primary = add(value, 'primary', 'vm-m'); recovery = add(value, 'recovery', 'vm-m', zone='Recovery')
    value['facts'].update(residency_allowed_regions=['Mumbai'], residency_remote_support_regions=['Mumbai'])
    for node in (primary, recovery): inputs(value, node, residency_service_data_regions=[])
    assert run('SEC-013', value)['status'] == 'violated'
    value['facts']['residency_allowed_regions'].append('Bengaluru')
    assert run('SEC-013', value)['status'] == 'unknown'
    value['facts']['residency_remote_support_regions'] = ['Singapore']
    assert run('SEC-013', value)['status'] == 'violated'


def test_managed_platform_needs_real_service_per_site_and_upgrade_cadence():
    value = solution(); add(value, 'worker', 'dpc-host', role='worker')
    value['facts'].update(platform_operator='ntt', platform_minor_upgrade_interval_months=24)
    assert run('OCP-012', value)['status'] == 'violated'
    add(value, 'operations', 'dpc-operations', role='operations')
    value['facts']['platform_minor_upgrade_interval_months'] = 12
    result = run('OCP-012', value)
    assert result['status'] == 'unknown'
    assert result['reviewable_missing'] == ['managed_platform_site_to_cluster_coverage:operations', 'ntt_platform_operations_raci_and_upgrade_scope']


@pytest.mark.parametrize('ident', sorted(controls.REGISTRY))
def test_empty_design_cannot_pass_controls(ident):
    value = solution()
    result = run(ident, value)
    assert result['status'] in ('unknown', 'violated', 'not_applicable')
    assert set(result.get('reviewable_missing', [])) <= set(result['missing'])
