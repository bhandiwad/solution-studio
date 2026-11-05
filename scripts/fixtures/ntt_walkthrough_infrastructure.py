"""Explicit proposed infrastructure for the synthetic clean-24 walkthrough.

This is a scenario declaration, not measured production capacity, a customer
requirement, vendor certification or an NTT-approved build. It runs the normal
DPC compiler and leaves all external review obligations for authenticated roles.
"""
from copy import deepcopy
import hashlib
import math

SCENARIO_VERSION = 'ntt-clean24-infrastructure-2026-10-16-v1'
MANIFEST = {
    'scope': '24 RHEL 9 virtual machines; private employee applications; Mumbai; NTT-managed; daily backup; no application DR.',
    'inventory': 'VM identity, allocated CPU/RAM/disk and VLAN labels come from the supplied synthetic workbook. Guest application inventory is explicitly empty for this scenario.',
    'disk_layout': 'Target proposal: first 64 GiB is OS; remaining allocated GiB is application filesystem. This does not claim RVTools proves filesystem purpose.',
    'storage': 'Pure planning build: 10 TiB usable, 15 TiB raw; no reduction benefit. Allocated guest capacity is conservatively treated as used; this is not a measurement.',
    'backup': 'Rubrik planning policy: 30 days, two retained fulls plus 28 daily increments at 2% change, one copy, 1:1 reduction, 32 TB repository. No offsite or application DR claim.',
    'network': 'Target re-IP plan 10.80.0.0/16 split into private segments; one 100 Mbps internet circuit. No link-failure SLA is claimed. Firewall HA remains enabled.',
    'performance': 'All IOPS, throughput and fsync figures are proposed planning characteristics; Delivery must review their evidence obligations.',
    'licensing': 'Registry and physical internet port use explicit planning-estimate catalog rates. Vendor support and hosted-service rights remain external review obligations.',
    'restore_tests': 'Four future 2027 restore exercises are scheduled; none is claimed completed.',
}


def _edge(solution, source, target, label, kind='dependency'):
    ident = 'scenario-' + hashlib.sha256((source + '|' + target + '|' + label).encode()).hexdigest()[:20]
    if not any(edge['id'] == ident for edge in solution['edges']):
        solution['edges'].append({'id': ident, 'source': source, 'target': target, 'label': label, 'kind': kind})


def enrich(solution):
    """Return an explicit proposal; never manufacture evidence or approvals."""
    from services.ntt import dpc, management
    from services.ntt.catalog import is_vm
    from services.ntt.rules import validate_facts

    result = deepcopy(solution)
    source = deepcopy(result.get('migration', {}).get('source_estate'))
    workloads = result.get('workloads', [])
    if len(workloads) != 24 or any('9' not in row.get('guest_os', '') or not any(token in row.get('guest_os', '').lower() for token in ('red hat', 'rhel')) for row in workloads):
        raise ValueError('This explicit scenario applies only to the supplied 24 RHEL 9 workloads.')
    if any(node['zone'] == 'Recovery' for node in result['nodes']):
        raise ValueError('The clean-24 scenario is backup-only; existing recovery scope must not be silently removed.')
    result['recovery_region'] = ''
    profiles = result.setdefault('workload_inputs', {})
    # Replace the imported aggregate allocation with exact, individually linked
    # proposed guest volumes. The immutable source datastore inventory is kept.
    result['nodes'] = [node for node in result['nodes'] if node['id'] != 'inventory-storage']
    result['edges'] = [edge for edge in result['edges'] if 'inventory-storage' not in (edge['source'], edge['target'])]
    profiles.pop('inventory-storage', None)
    volumes = []
    for index, workload in enumerate(workloads):
        ident = workload.get('node_id') or 'intake-' + str(index + 1)
        vm = next((node for node in result['nodes'] if node['id'] == ident and is_vm(node['sku'])), None)
        if vm is None or vm['quantity'] != 1:
            raise ValueError('The walkthrough requires one target VM per imported workload.')
        disk = workload['disk_gib']
        if disk < 64 or int(disk) != disk:
            raise ValueError('Expected whole-GiB disks of at least 64 GiB.')
        profile = profiles.setdefault(ident, {})
        for purpose in ('os', 'app', 'data', 'logs', 'temp'):
            profile['disk_' + purpose + '_node_ids'] = []
        for purpose, size in (('os', 64), ('app', int(disk) - 64)):
            if not size:
                continue
            volume_id = 'scenario-' + ident + '-' + purpose
            node = {'id': volume_id, 'sku': 'NTT-BLK-STD', 'label': workload['name'] + ' · ' + purpose.upper(),
                    'quantity': size, 'zone': 'Primary', 'placement': 'dedicated', 'architecture_role': 'storage',
                    'security_zone': 'shared_services', 'position': {'x': 0, 'y': index * 100},
                    'note': 'Synthetic target disk-purpose proposal; allocated GiB preserved from the source workload.'}
            old = next((n for n in result['nodes'] if n['id'] == volume_id), None)
            if old is None: result['nodes'].append(node)
            else: old.update(node)
            volumes.append(volume_id)
            profile['disk_' + purpose + '_node_ids'].append(volume_id)
            _edge(result, ident, volume_id, purpose.upper() + ' persistent volume')
    result = dpc.materialize(result, management_host_count=3, live_migration=True, rwx=True)
    profiles = result.setdefault('workload_inputs', {})
    meta = result['management']['nodes']
    nodes = {node['id']: node for node in result['nodes']}

    def ids(*roles):
        return sorted(ident for ident, entry in meta.items() if entry.get('role') in roles and ident in nodes)

    def single(role):
        matches = ids(role)
        if len(matches) != 1: raise ValueError('Expected one ' + role + ' component.')
        return matches[0]

    guests = sorted(node['id'] for node in result['nodes'] if is_vm(node['sku']))
    workers = ids('worker')
    hosts = ids('worker', 'management_host')
    endpoints = ids('ingress_load_balancer', 'api_load_balancer')
    pure, backup, cert, registry, circuit = (single(role) for role in ('pure_storage', 'backup', 'certificates', 'registry', 'internet_circuit'))
    registry_volumes = [node['id'] for node in result['nodes'] if node['sku'] == 'file' and any(edge['source'] == registry and edge['target'] == node['id'] for edge in result['edges'])]
    if len(registry_volumes) != 1: raise ValueError('Registry requires its compiled RWX allocation.')
    total_guest_gib = sum(row['disk_gib'] for row in workloads)
    registry_gib = nodes[registry_volumes[0]]['quantity'] * 1e12 / 2**30
    storage_base = total_guest_gib + registry_gib + 1024 + 600
    growth, free = math.ceil(storage_base * .2), math.ceil(storage_base * .2)
    storage_planned = storage_base + growth + free
    if storage_planned > 10240: raise ValueError('The explicit 10 TiB Pure planning build is insufficient.')
    all_assets = sorted(set(guests + hosts + ids('control_plane', 'infra')))
    facts = result.setdefault('facts', {})
    facts.update(
        management_model='managed', application_inventory_complete=True, application_engines=[],
        criticality_tier='T3', vm_count=24, dr_required=False, replication_required=False,
        container_workloads=False, pvc_required=True, disconnected_cluster=False, multicluster_security_required=False,
        preserve_network_identity=False, snapshot_policy=False, multiwriter_required=False,
        encryption_at_rest=False, internet_facing=False, public_ips_required=True,
        private_connectivity_required=False, site_vpn_required=False, cross_site_app_database=False,
        dual_links=False, metered_network=False, multiple_customer_sites=False,
        firewall_required=True, http_service=True, sensitive_data=False, smb_required=False, sso_required=False,
        customer_managed_keys=False, hsm_required=False, ransomware_protection=False, immutable_required=False,
        tls_required=True, compliance_frameworks=[], data_residency='India',
        target_network_cidrs=['10.80.10.0/24', '10.80.100.0/24', '10.80.110.0/24', '10.80.200.0/24', '10.80.210.0/24'],
        connected_network_cidrs=[], published_service_public_ips=0, nat_public_ips=1, vpn_public_ips=0, dr_public_ips=0,
        allocated_public_ips=3, peak_concurrent_users=100, outbound_content_mbps=20, inbound_upload_mbps=10,
        internet_commit_mbps=100, internet_burst_mbps=100, network_isolation_control='both',
        network_isolation_node_ids=sorted(nodes), guaranteed_link_node_ids=[circuit],
        firewall_vendor_requirement='Palo Alto', firewall_policy_control='ntt', firewall_regulatory_dedicated=False,
        log_events_per_second=100, log_average_event_bytes=500, log_hot_retention_days=90,
        log_total_retention_days=90, log_hot_capacity_gb=500, log_archive_capacity_gb=0,
        compliance_log_retention_days=90, pci_in_scope=False,
        edr_covered_node_ids=all_assets, vulnerability_scan_node_ids=all_assets,
        storage_provisioned_gib=storage_base, storage_used_gib=storage_base,
        storage_usable_gib=10240, storage_raw_gib=15360, storage_catalog_capacity_basis='usable_gib',
        storage_catalog_quantity=10240, storage_raw_to_usable_fraction=2/3, storage_added_raid_overhead_pct=0,
        storage_base_gib=storage_base, storage_growth_reserve_gib=growth, storage_free_space_reserve_gib=free,
        storage_resilience_reserve_gib=0, storage_planned_gib=storage_planned,
        storage_applied_reserves=['growth', 'free_space'], storage_reduction_ratio=1,
        backup_inventory_complete=True, backup_retention_days=30, retention_days=30,
        backup_covered_node_ids=sorted(set(guests + volumes + registry_volumes + [pure])),
        rpo_minutes=1440, rto_minutes=1440, backup_frequency_minutes=1440,
        backup_license_metric='site', backup_license_quantity=1,
        backup_licensed_node_ids=sorted(set(guests + hosts)), backup_subscription_node_ids=[backup],
        protected_tb=10, fulls_retained=2, incrementals_retained=28, backup_copies=1,
        daily_change_pct=2, reduction_ratio=1, repository_tb=32,
        backup_job_gb=10000, backup_window_hours=12, backup_parallel_jobs=1,
        backup_engine_mbps=500, backup_storage_mbps=500, backup_network_mbps=500,
        restore_gb=10000, restart_minutes=120, restore_mbps=500,
        backup_restore_test_dates=['2027-01-15', '2027-04-15', '2027-07-15', '2027-10-15'],
        backup_restore_test_year=2027, backup_restore_test_node_ids=guests,
        control_plane_config_node_ids=ids('control_plane'), control_plane_vcpu_each=4,
        control_plane_ram_gib_each=16, control_plane_fsync_p99_ms=5, control_plane_storage_tier='performance',
        pvc_storage_provider='portworx', pvc_access_modes=['RWX'], pvc_storage_class='px-rwx',
        pvc_covered_node_ids=sorted(guests + [registry]), pvc_inventory_complete=True,
        registry_storage_kind='rwx_file', registry_storage_gib=500, registry_product='internal',
        registry_node_ids=[registry], registry_storage_node_ids=registry_volumes, registry_storage_other_allocations_gib=0,
        platform_logs_gib_per_day=5, platform_log_retention_days=30, platform_log_replicas=2,
        platform_metrics_storage_gib=100, platform_observability_storage_gib=400,
        ove_worker_execution='bare_metal', ove_worker_execution_node_ids=workers,
        platform_operator='ntt', platform_minor_upgrade_interval_months=12,
        tls_endpoint_node_ids=endpoints, residency_allowed_regions=['Mumbai'], residency_remote_support_regions=['Mumbai'],
    )
    for ident, node in nodes.items():
        role = meta.get(ident, {}).get('role')
        if role == 'ingress_load_balancer': node['security_zone'] = 'partner_dmz'
        elif role == 'backup': node['security_zone'] = 'backup'
        elif ident in guests: node['security_zone'] = 'application'
        elif role == 'firewall': node['security_zone'] = 'perimeter'
        elif role in ('internet', 'internet_circuit'): node['security_zone'] = 'internet'
        else: node['security_zone'] = 'management' if role in ('control_plane', 'infra', 'management_host', 'bastion', 'monitoring', 'api_load_balancer', 'registry', 'dns', 'certificates', 'logging', 'image_deployment') else 'shared_services'
        if not management.included(result, ident): profiles.setdefault(ident, {})['residency_service_data_regions'] = []
    profiles.setdefault(pure, {})['component_capacity_gib'] = 10240
    for ident in ids('firewall'):
        profiles.setdefault(ident, {}).update(firewall_required_mbps=100, firewall_threat_mbps_each=500,
                                            security_failure_units=1, security_load_sharing='active_passive', shared_firewall_tier_mbps=100)
    profiles.setdefault(circuit, {}).update(link_committed_mbps_each=100, link_required_mbps=50, link_failed_units=0)
    profiles.setdefault(cert, {}).update(certificate_issuer='Synthetic private CA', certificate_renewal_owner='NTT operations · scenario role',
                                        certificate_coverage_node_ids=endpoints)
    for ident in endpoints:
        profiles.setdefault(ident, {})['endpoint_certificate_node_id'] = cert
        _edge(result, ident, cert, 'TLS lifecycle coverage')
    for volume in volumes + registry_volumes:
        _edge(result, volume, backup, 'Daily persistent-volume protection', 'backup')
    result['facts'] = validate_facts(facts)
    if result.get('migration', {}).get('source_estate') != source:
        raise AssertionError('Infrastructure fixture cannot rewrite source estate evidence.')
    return result


def report(solution, policies=None):
    from services.ntt.builder import imported_rules
    from services.ntt.rules import evaluate
    results = evaluate(solution, policies if policies is not None else imported_rules())
    selected = [row for row in results if row['id'].startswith(('OCP-', 'OCV-', 'STO-', 'NET-', 'SEC-', 'DR-', 'BKP-'))]
    return {'scenario_version': SCENARIO_VERSION, 'manifest': deepcopy(MANIFEST),
            'remaining': [{'rule_id': row['id'], 'status': row['status'], 'finding': row['finding'],
                           'reviewable_obligations': row.get('reviewable_missing', []),
                           'required_corrections': sorted(set(row.get('missing', [])) - set(row.get('reviewable_missing', [])))}
                          for row in selected if row['status'] not in ('satisfied', 'not_applicable')],
            'production_approved': False}
