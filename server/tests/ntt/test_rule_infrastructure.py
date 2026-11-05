from copy import deepcopy

import pytest

from services.ntt import rule_infrastructure as infra


def node(ident, role, zone='Primary', **extra):
    return {'id': ident, 'sku': 'vm-s' if role == 'app' else 'custom', 'quantity': 1,
            'zone': zone, 'architecture_role': role, 'security_zone': role, **extra}


def solution():
    result = {'platform': 'openshift_virtualization', 'facts': {}, 'nodes': [], 'edges': [],
              'workloads': [{'node_id': 'app', 'vcpu': 2, 'ram_gib': 8}],
              'management': {'production': True, 'nodes': {}, 'dpc_options': {'consolidate_clusters': True}}}
    result['nodes'] = [node('app', 'app'), node('disk', 'storage'), node('bkp', 'backup'),
                       node('cp', 'control_plane'), node('infra', 'infra'), node('mgmt', 'management_host'),
                       node('web', 'load_balancer'), node('db', 'database'), node('px', 'portworx'),
                       node('mirror', 'mirror_registry')]
    # The graph exposes separate application, database, web, management and backup segments.
    for item in result['nodes']:
        if item['id'] in ('cp', 'infra', 'mgmt'):
            item['security_zone'] = 'management'
    for index in range(3):
        worker = node('worker' + str(index), 'worker')
        result['nodes'].append(worker)
        result['management']['nodes'][worker['id']] = {
            'role': 'worker', 'host_profile': {'id': 'test-2x32', 'physical_cores': 64, 'sockets': 2,
                                             'allocatable_vcpu': 230, 'allocatable_memory_gib': 922}}
    for item in result['nodes']:
        result['management']['nodes'].setdefault(item['id'], {'role': item['architecture_role']})
    recovery = [node('dr-app', 'app', 'Recovery', recovery_of='app'), node('dr-db', 'database', 'Recovery', recovery_of='db')]
    recovery += [node('dr-' + role, role, 'Recovery') for role in ('internet', 'firewall', 'dns', 'identity', 'kms', 'backup', 'management_host')]
    for item in recovery:
        result['nodes'].append(item)
        result['management']['nodes'][item['id']] = {'role': item['architecture_role']}
    return result


ALL_GUESTS = ['app', 'db', 'dr-app', 'dr-db']
WORKERS = ['worker0', 'worker1', 'worker2']
ENDPOINTS = ALL_GUESTS + WORKERS + ['cp', 'infra', 'mgmt', 'dr-management_host']


# Each registered check has a known adequate configuration, a concrete failing
# configuration (or an unresolved evidence change), and a missing-input case.
CASES = {
    'NET-001': ({'target_network_cidrs': ['10.0.0.0/24'], 'connected_network_cidrs': ['10.1.0.0/16']}, 'connected_network_cidrs', ['10.0.0.0/8'], 'target_network_cidrs'),
    'NET-003': ({'published_service_public_ips': 2, 'nat_public_ips': 1, 'vpn_public_ips': 0, 'dr_public_ips': 1, 'allocated_public_ips': 6}, 'allocated_public_ips', 5, 'vpn_public_ips'),
    'NET-004': ({'peak_concurrent_users': 100, 'outbound_content_mbps': 10, 'inbound_upload_mbps': 0, 'internet_commit_mbps': 20, 'internet_burst_mbps': 30}, 'internet_burst_mbps', 29, 'inbound_upload_mbps'),
    'NET-007': ({'network_isolation_control': 'both', 'network_isolation_node_ids': ['app', 'db', 'bkp', 'cp', 'infra', 'mgmt', 'web', 'dr-app', 'dr-db', 'dr-backup', 'dr-management_host']}, 'network_isolation_control', 'none', 'network_isolation_control'),
    'SEC-009': ({'log_events_per_second': 100, 'log_average_event_bytes': 100, 'log_hot_retention_days': 93, 'log_total_retention_days': 366, 'log_hot_capacity_gb': 100, 'log_archive_capacity_gb': 300, 'compliance_log_retention_days': 365, 'pci_in_scope': True}, 'log_hot_capacity_gb', 1, 'log_average_event_bytes'),
    'SEC-010': ({'edr_covered_node_ids': ENDPOINTS, 'vulnerability_scan_node_ids': ENDPOINTS}, 'edr_covered_node_ids', [], 'vulnerability_scan_node_ids'),
    'STO-004': ({'storage_provisioned_gib': 1000, 'storage_used_gib': 500, 'storage_usable_gib': 1000, 'storage_raw_gib': 2000, 'storage_catalog_capacity_basis': 'usable_gib', 'storage_catalog_quantity': 1000, 'storage_raw_to_usable_fraction': .5, 'storage_added_raid_overhead_pct': 0}, 'storage_added_raid_overhead_pct', 20, 'storage_used_gib'),
    'STO-006': ({'storage_base_gib': 100, 'storage_growth_reserve_gib': 10, 'storage_free_space_reserve_gib': 20, 'storage_resilience_reserve_gib': 0, 'storage_planned_gib': 130, 'storage_applied_reserves': ['growth', 'free_space']}, 'storage_applied_reserves', ['growth', 'growth', 'free_space'], 'storage_base_gib'),
    'STO-007': ({'storage_reduction_ratio': 1}, 'storage_reduction_ratio', 2, None),
    'DR-001': ({'rpo_minutes': 5, 'replication_method': 'asynchronous', 'replication_interval_minutes': 5, 'replication_node_ids': ['app', 'db']}, 'replication_interval_minutes', 6, 'replication_method'),
    'DR-002': ({'rto_minutes': 60, 'dr_operating_mode': 'warm_standby', 'dr_orchestration_node_ids': ['app', 'db'], 'dr_preprovisioned_node_ids': ['app', 'db']}, 'dr_operating_mode', 'restore', 'rto_minutes'),
    'DR-004': ({'dr_protected_node_ids': ['app']}, None, None, 'dr_protected_node_ids'),
    'DR-005': ({'dr_replicated_usable_gib': 1000, 'dr_test_clone_gib': 100, 'dr_storage_available_gib': 1250}, 'dr_storage_available_gib', 1249, 'dr_test_clone_gib'),
    'DR-007': ({'dr_initial_seed_tb': 1, 'link_gbps': 1, 'dr_change_gb_per_hour': 1, 'dr_catchup_window_hours': 1}, 'link_gbps', 0, 'dr_initial_seed_tb'),
    'DR-008': ({'dr_network_mode': 're_ip', 'dr_public_ips': 2, 'dr_partner_allowlist_actions': []}, 'dr_public_ips', 0, 'dr_network_mode'),
    'DR-011': ({'dr_recovery_order': ['dr-identity', 'dr-dns', 'dr-kms', 'dr-backup', 'dr-management_host', 'dr-app', 'dr-db']}, 'dr_recovery_order', ['dr-app', 'dr-identity', 'dr-dns', 'dr-kms', 'dr-backup', 'dr-management_host', 'dr-db'], 'dr_recovery_order'),
    'BKP-001': ({'backup_covered_node_ids': ALL_GUESTS + ['disk'], 'backup_retention_days': 30, 'backup_inventory_complete': True}, 'backup_covered_node_ids', ['app'], 'backup_retention_days'),
    'BKP-002': ({'backup_frequency_minutes': 60, 'rpo_minutes': 60, 'backup_covered_node_ids': ALL_GUESTS, 'database_log_backup_interval_minutes': 15, 'database_log_backup_node_ids': ['db', 'dr-db'], 'backup_inventory_complete': True}, 'backup_frequency_minutes', 1440, 'backup_frequency_minutes'),
    'BKP-003': ({'backup_license_metric': 'vm', 'backup_license_quantity': 4, 'backup_licensed_node_ids': ALL_GUESTS, 'backup_subscription_node_ids': ['bkp']}, 'backup_license_quantity', 3, 'backup_license_metric'),
    'BKP-005': ({'backup_tier': 'tier1', 'backup_copy_regions': ['India-South'], 'allowed_data_regions': ['India-South', 'India-West'], 'backup_offsite_node_ids': ALL_GUESTS}, 'backup_copy_regions', ['Europe'], 'backup_tier'),
    'BKP-006': ({'backup_immutable_mode': 'worm', 'backup_retained_data_tb': 10, 'backup_immutable_capacity_tb': 12}, 'backup_immutable_capacity_tb', 11, 'backup_retained_data_tb'),
    'BKP-007': ({'backup_retention_days': 365, 'backup_archive_schedule': ['monthly'], 'backup_archive_restore_frequency': 'rare', 'backup_archive_capacity_tb': 20, 'backup_archive_required_tb': 20}, 'backup_archive_capacity_tb', 19, 'backup_archive_schedule'),
    'BKP-009': ({'backup_job_gb': 360, 'backup_window_hours': 1, 'backup_parallel_jobs': 2, 'backup_engine_mbps': 200, 'backup_storage_mbps': 300, 'backup_network_mbps': 200}, 'backup_network_mbps', 199, 'backup_engine_mbps'),
    'BKP-012': ({'backup_restore_test_dates': ['2026-01-15', '2026-04-15', '2026-07-15', '2026-10-15'], 'backup_restore_test_year': 2026, 'backup_restore_test_node_ids': ALL_GUESTS}, 'backup_restore_test_dates', ['2026-01-15'], 'backup_restore_test_year'),
    'OCP-003': ({'control_plane_config_node_ids': ['cp'], 'control_plane_vcpu_each': 4, 'control_plane_ram_gib_each': 16, 'control_plane_fsync_p99_ms': 9, 'control_plane_storage_tier': 'performance'}, 'control_plane_fsync_p99_ms', 10, 'control_plane_ram_gib_each'),
    'OCP-007': ({'container_pod_cpu_request': 1, 'container_pod_ram_request_gib': 2, 'container_pod_replicas': 4, 'container_node_count': 3, 'container_node_vcpu': 4, 'container_node_ram_gib': 16, 'container_daemonset_cpu_each': 1, 'container_daemonset_ram_gib_each': 1, 'container_daemonset_pods_each': 2, 'container_uniform_profile_complete': True, 'container_pool_node_ids': ['k8s-workers']}, 'container_node_count', 2, 'container_pod_cpu_request'),
    'OCP-008': ({'pvc_storage_provider': 'portworx', 'pvc_access_modes': ['RWX'], 'pvc_storage_class': 'px-rwx', 'pvc_covered_node_ids': ['app'], 'pvc_inventory_complete': True}, None, None, 'pvc_storage_class'),
    'OCP-010': ({'registry_storage_kind': 'object', 'registry_storage_gib': 500, 'registry_product': 'internal', 'registry_node_ids': ['registry'], 'registry_storage_node_ids': ['registry-store'], 'registry_storage_other_allocations_gib': 0}, 'registry_storage_kind', 'local_disk', 'registry_storage_kind'),
    'OCP-011': ({'platform_logs_gib_per_day': 10, 'platform_log_retention_days': 30, 'platform_log_replicas': 2, 'platform_metrics_storage_gib': 100, 'platform_observability_storage_gib': 700}, 'platform_observability_storage_gib', 699, 'platform_logs_gib_per_day'),
    'OCP-013': ({'mirror_release_image_gib': 100, 'mirror_operator_image_gib': 50, 'mirror_available_gib': 150, 'disconnected_update_process': 'RUNBOOK-UPDATE-01', 'disconnected_update_effort_hours': 8}, 'mirror_available_gib', 149, 'disconnected_update_process'),
    'OCV-001': ({'ove_worker_execution': 'bare_metal', 'ove_worker_execution_node_ids': WORKERS}, 'ove_worker_execution', 'nested_virtual', 'ove_worker_execution'),
    'OCV-004': ({}, None, None, None),
    'OCV-008': ({'ove_secondary_network_type': 'nmstate_multus_localnet', 'ove_secondary_network_worker_ids': WORKERS, 'ove_trunk_vlan_ids': ['10', '20'], 'ove_preserved_vlan_ids': ['10']}, 'ove_trunk_vlan_ids', ['20'], 'ove_preserved_vlan_ids'),
}


def run(ident, state, **parameters):
    return infra.REGISTRY[ident]({'id': ident}, state, parameters)


def fixture(ident):
    state = solution()
    state['facts'] = deepcopy(CASES[ident][0])
    if ident == 'BKP-003':
        from services.ntt.catalog import PRICEBOOK
        state['pricebook'] = PRICEBOOK
        next(item for item in state['nodes'] if item['id'] == 'bkp').update(sku='NTT-BKP-CV-LIC-VM', quantity=4)
    if ident == 'OCP-007':
        state['nodes'].append(node('k8s-workers', 'app', sku='vm-m', quantity=3))
        state['management']['nodes']['k8s-workers'] = {'role': 'kubernetes_guest'}
    if ident == 'OCP-010':
        state['nodes'].extend([node('registry', 'registry'), node('registry-store', 'storage', sku='object')])
        state['edges'].append({'id': 'registry-storage', 'source': 'registry', 'target': 'registry-store'})
    if ident == 'OCV-004':
        state['nodes'] = [item for item in state['nodes'] if item['id'] in ['app'] + WORKERS]
        # management._workloads accepts generic imported intake IDs.
        state['nodes'][0]['id'] = 'intake-1'
        state['workloads'][0]['node_id'] = 'intake-1'
    return state


@pytest.mark.parametrize('ident', sorted(CASES))
def test_all_adapters_have_trace_and_no_unreviewable_gap_for_complete_supported_input(ident):
    state = fixture(ident)
    before = deepcopy(state)
    result = run(ident, state)
    assert result['status'] in ('satisfied', 'unknown'), result
    assert not result['calculation']['failures'], result
    assert set(result['missing']) == set(result['reviewable_missing']), result
    assert result['trace']['inputs'] or result['trace']['entity_ids']
    assert state == before


@pytest.mark.parametrize('ident', sorted(CASES))
def test_known_insufficient_or_unsubstantiated_design_never_passes(ident):
    state = fixture(ident)
    _, key, value, _ = CASES[ident]
    if key:
        state['facts'][key] = value
    elif ident == 'DR-004':
        state['nodes'] = [item for item in state['nodes'] if item['id'] != 'dr-app']
    elif ident == 'OCP-008':
        state['nodes'] = [item for item in state['nodes'] if item['id'] != 'px']
    elif ident == 'OCV-004':
        state['workloads'][0]['ram_gib'] = 10000
    result = run(ident, state)
    assert result['status'] == ('unknown' if ident == 'STO-007' else 'violated'), result
    assert result['trace']['inputs'] or result['trace']['entity_ids']


@pytest.mark.parametrize('ident', sorted(CASES))
def test_missing_design_input_does_not_become_reviewable_approval(ident):
    state = fixture(ident)
    key = CASES[ident][3]
    if key:
        state['facts'].pop(key)
    elif ident == 'OCV-004':
        state['management']['nodes']['worker0'].pop('host_profile')
    elif ident == 'STO-007':
        # This is the documented conservative default, the one deliberate optional input.
        state['facts'].pop('storage_reduction_ratio')
        assert run(ident, state)['status'] == 'satisfied'
        return
    result = run(ident, state)
    assert result['status'] == 'unknown', result
    assert set(result['missing']) - set(result['reviewable_missing']), result
    if key:
        assert key in result['missing']


def test_registry_and_contract_cover_exactly_the_requested_rule_ids():
    assert set(CASES) == set(infra.REGISTRY)
    assert len(CASES) == 33
    for ident in CASES:
        assert set(infra.REQUIRED_FACTS[ident]) <= infra.FACT_SCHEMA.keys()
    assert all(spec['type'] in ('number', 'text', 'boolean', 'string_list') for spec in infra.FACT_SCHEMA.values())


def test_cidr_ipv6_and_explicit_empty_connections_are_supported():
    state = {'facts': {'target_network_cidrs': ['2001:db8::/64', '10.0.0.0/24'], 'connected_network_cidrs': []}}
    assert run('NET-001', state)['status'] == 'satisfied'
    state['facts']['target_network_cidrs'] = ['10.0.0.0/24', '10.0.0.0/25']
    assert run('NET-001', state)['status'] == 'violated'
    state['facts']['target_network_cidrs'] = ['10.0.0.1/24']
    with pytest.raises(ValueError, match='canonical'):
        run('NET-001', state)


def test_zero_input_is_known_and_units_are_explicit():
    state = fixture('NET-004')
    for key in state['facts']:
        state['facts'][key] = 0
    result = run('NET-004', state)
    assert result['status'] == 'satisfied'
    assert result['calculation']['checks'][0]['required_peak'] == 0
    assert result['calculation']['checks'][0]['unit'] == 'Mbps'
    state = fixture('STO-004')
    state['facts']['storage_catalog_capacity_basis'] = 'usable_tb'
    state['facts']['storage_catalog_quantity'] = 1000 * 2 ** 30 / 1e12
    assert run('STO-004', state)['status'] == 'satisfied'


def test_pci_ninety_days_is_not_three_calendar_months():
    state = fixture('SEC-009')
    state['facts']['log_hot_retention_days'] = 90
    assert run('SEC-009', state)['status'] == 'violated'


def test_coverage_missing_one_guest_and_unknown_id_cannot_pass():
    state = fixture('SEC-010')
    state['facts']['edr_covered_node_ids'] = [ident for ident in ENDPOINTS if ident != 'dr-app'] + ['invented']
    result = run('SEC-010', state)
    assert result['status'] == 'violated'
    assert any('dr-app' in reason for reason in result['calculation']['failures'])
    assert any('invented' in reason for reason in result['calculation']['failures'])


def test_network_shared_management_and_backup_is_not_separate_security_tiers():
    state = fixture('NET-007')
    next(item for item in state['nodes'] if item['id'] == 'bkp')['security_zone'] = 'management'
    assert run('NET-007', state)['status'] == 'violated'


def test_backlog_must_allow_for_new_changes_not_just_original_outage_payload():
    state = fixture('DR-007')
    state['facts'].update(link_gbps=1, dr_change_gb_per_hour=300, dr_catchup_window_hours=24)
    result = run('DR-007', state)
    # .7 Gbps is 315 GB/hour; only 15 GB/hour remains for the 7200 GB backlog.
    assert result['calculation']['checks'][0]['catchup_hours'] == 480
    assert result['status'] == 'violated'


def test_zero_rpo_requires_synchronous_product_review_not_vsan_latency_rule():
    state = fixture('DR-001')
    state['facts'].update(rpo_minutes=0, replication_method='synchronous', replication_interval_minutes=0, replication_rtt_ms=8)
    result = run('DR-001', state)
    assert result['status'] == 'unknown'
    assert result['missing'] == ['selected_replication_product_rpo_capability']
    assert not result['calculation']['failures']


def test_backup_metric_cannot_turn_disk_allocation_into_fet_or_assume_rubrik_commvault():
    state = fixture('BKP-003')
    state['facts']['backup_license_metric'] = 'front_end_tb'
    state['facts']['storage_provisioned_gib'] = 10000
    assert 'backup_largest_full_used_tb' in run('BKP-003', state)['missing']
    state['facts'].update(backup_license_metric='site', backup_license_quantity=2,
                          backup_licensed_node_ids=ALL_GUESTS + WORKERS + ['mgmt', 'dr-management_host'],
                          backup_subscription_node_ids=['bkp', 'dr-backup'])
    from services.ntt.catalog import DPC_PRICEBOOK
    state['pricebook'] = DPC_PRICEBOOK
    for item in state['nodes']:
        if item['id'] in ('bkp', 'dr-backup'):
            item.update(sku='dpc-rubrik', quantity=1)
    result = run('BKP-003', state)
    assert not result['calculation']['failures']
    assert result['calculation']['checks'][-1]['metric'] == 'site'


def test_ove_memory_overhead_uses_mib_to_gib_and_reserve_once():
    result = run('OCV-004', fixture('OCV-004'))
    row = result['calculation']['checks'][0]
    expected = 8 * 1.002 + (218 + 8 * 2) / 1024
    assert row['workloads'][0]['effective_ram_gib'] == expected
    assert row['placement']['allocatable_memory_gib_per_host'] == 922
    assert row['placement']['surviving_hosts'] == 2


def test_container_limits_or_heterogeneous_summary_does_not_prove_pod_placement():
    state = fixture('OCP-007')
    state['facts']['container_uniform_profile_complete'] = False
    result = run('OCP-007', state)
    assert result['status'] == 'unknown'
    assert 'heterogeneous_pod_request_placement' in result['missing']
    assert not result['reviewable_missing']


def test_edited_execution_parameters_change_calculation():
    state = fixture('DR-005')
    assert run('DR-005', state)['status'] == 'satisfied'
    assert run('DR-005', state, dr_journal_pct=20)['status'] == 'violated'
    state = fixture('NET-003')
    assert run('NET-003', state, public_ip_spare=3)['status'] == 'violated'


@pytest.mark.parametrize('value', [True, float('nan'), float('inf'), -1, '100'])
def test_invalid_numeric_configuration_is_rejected(value):
    state = fixture('NET-004')
    state['facts']['peak_concurrent_users'] = value
    with pytest.raises(ValueError):
        run('NET-004', state)


def test_container_capacity_is_bound_to_actual_graph_workers():
    state = fixture('OCP-007')
    state['facts']['container_node_count'] = 100
    assert run('OCP-007', state)['status'] == 'violated'
    state = fixture('OCP-007')
    state['facts']['container_node_vcpu'] = 100
    assert run('OCP-007', state)['status'] == 'violated'
    state = fixture('OCP-007')
    state['nodes'] = [item for item in state['nodes'] if item['id'] != 'k8s-workers']
    assert run('OCP-007', state)['status'] == 'violated'


def test_registry_facts_without_graph_and_storage_edges_cannot_pass():
    state = fixture('OCP-010')
    state['nodes'] = [item for item in state['nodes'] if item['id'] not in ('registry', 'registry-store')]
    assert run('OCP-010', state)['status'] == 'violated'
    state = fixture('OCP-010')
    state['edges'] = []
    assert run('OCP-010', state)['status'] == 'violated'
    state = fixture('OCP-010')
    state['facts']['registry_storage_other_allocations_gib'] = 800
    assert run('OCP-010', state)['status'] == 'violated'


def test_backup_license_quantity_is_taken_from_bom_not_detached_fact():
    state = fixture('BKP-003')
    next(item for item in state['nodes'] if item['id'] == 'bkp')['quantity'] = 1
    result = run('BKP-003', state)
    assert result['status'] == 'violated'
    assert result['calculation']['checks'][-1]['available'] == 1
    state = fixture('BKP-003')
    state['facts']['backup_subscription_node_ids'] = []
    result = run('BKP-003', state)
    assert result['status'] != 'satisfied'
    assert 'backup_subscription_node_ids' in result['missing']


def test_pvc_cannot_be_approved_without_workload_inventory_or_provider_at_each_site():
    state = fixture('OCP-008')
    state['facts']['pvc_covered_node_ids'] = []
    result = run('OCP-008', state)
    assert result['status'] == 'unknown'
    assert 'pvc_covered_node_ids' not in result['reviewable_missing']
    state = fixture('OCP-008')
    state['facts']['pvc_covered_node_ids'] = ['app', 'dr-app']
    assert run('OCP-008', state)['status'] == 'violated'


def test_odf_minimum_is_bound_to_storage_workers_per_site():
    state = fixture('OCP-008')
    state['facts'].update(pvc_storage_provider='odf', odf_storage_node_ids=WORKERS)
    state['nodes'].append(node('odf-service', 'odf'))
    result = run('OCP-008', state)
    assert not result['calculation']['failures']
    state['facts']['odf_storage_node_ids'] = WORKERS[:2]
    assert run('OCP-008', state)['status'] == 'violated'


def test_explicit_imported_node_mapping_overrides_catalog_shape_for_memory():
    state = fixture('OCV-004')
    state['nodes'][0]['id'] = 'named-import'
    state['workloads'][0].update(node_id='named-import', vcpu=32, ram_gib=512)
    result = run('OCV-004', state)
    row = result['calculation']['checks'][0]['workloads'][0]
    assert row['vcpu'] == 32 and row['guest_ram_gib'] == 512
    assert result['status'] == 'satisfied'


def test_validation_preserves_recovery_execution_order_but_normalizes_sets():
    from services.ntt.rules import validate_facts
    state = fixture('DR-011')
    order = list(state['facts']['dr_recovery_order'])
    state['facts'] = validate_facts(state['facts'])
    assert state['facts']['dr_recovery_order'] == order
    assert run('DR-011', state)['status'] == 'satisfied'
    wrong = ['dr-app'] + [ident for ident in order if ident != 'dr-app']
    state['facts'] = validate_facts({'dr_recovery_order': wrong})
    assert state['facts']['dr_recovery_order'] == wrong
    assert run('DR-011', state)['status'] == 'violated'
    assert validate_facts({'backup_covered_node_ids': ['z', 'a']})['backup_covered_node_ids'] == ['a', 'z']
