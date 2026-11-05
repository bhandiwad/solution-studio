"""Named deterministic adapters for imported rules; never execute rule prose."""
from copy import deepcopy
import math

from . import rule_parameters

VERSION = 'ntt-rule-adapters-2026-10-16.4'
_REGISTRY = {}
_CUSTOMER = {'GOV-001', 'GOV-002', 'GOV-003', 'GOV-005', 'GOV-011', 'GOV-012',
             'OCP-012', 'STO-003', 'DB-001', 'DB-002', 'MS-003', 'MS-006', 'DR-003',
             'ANL-001', 'ANL-007', 'MSG-004', 'COM-013'}
_MANUAL = {'DR-012', 'DR-013', 'BKP-011', 'BKP-012', 'MS-004', 'SAP-002', 'SAP-011',
           'COM-011', 'LIC-006', 'ORA-006'}
_PARTIAL = {
    'GOV-007': 'Catalog/node trace exists; explicit requirement/rule attribution is checked separately.',
    'CMP-005': 'Placement is computed; NUMA-sensitive workloads need verified socket-local capacity.',
    'OCP-005': 'NTT DPC subscription units are computed; vendor metric and edition rights need reference approval.',
    'OCP-009': 'Topology is checked; API/ingress VIP, DNS record and certificate coverage need configuration evidence.',
    'OCP-015': 'Backup graph is checked; etcd/cluster-state policy is separate.',
    'OCV-002': 'Storage graph is checked; an approved RWX storage class is separate.',
    'OCV-006': 'DPC unit counts are computed; OVE/full OpenShift suitability and cost alternatives are separate.',
    'NET-002': 'Perimeter traffic topology is checked; public IP, WAF and DDoS requirements are separate.',
    'NET-008': 'Load-balancer count is checked; service endpoint coverage and TLS scope are separate.',
    'NET-009': 'DNS presence is checked; zone and failover policy is separate.',
    'SEC-001': 'IP and threat-subscription quantities and logging/operations edges are checked; contracted scope and entitlement remain external obligations.',
    'SEC-006': 'Bastion path is checked; VPN/PAM and recording policy are separate.',
    'LIC-001': 'Datacenter population is calculated; the Standard/Datacenter crossover is separate.',
    'LIC-005': 'RHEL guest population is calculated; provider/BYOL/VDC option suitability is separate.',
    'MS-001': 'Managed OS units are counted; agent coverage and patch windows are separate.',
    'MS-002': 'Platform service presence is checked; individual service responsibility is separate.',
    'COM-003': 'Whole units and post-rounding placement are checked; per-line calculated need and leftover are separate.',
    'COM-006': 'Catalog floors are checked; true margin requires approved cost data.',
}


def _adapter(*ids, facts=()):
    def decorate(function):
        for ident in ids:
            _REGISTRY[ident] = (function, list(facts))
        return function
    return decorate


def describe(rule):
    from .rule_extensions import declarations
    packs = declarations()
    definition = rule.get('definition', rule)
    ident = rule['id']
    registered = ((packs['REGISTRY'][ident], packs['REQUIRED_FACTS'].get(ident, []))
                  if ident in packs['REGISTRY'] else _REGISTRY.get(ident))
    partial = {**_PARTIAL, **packs['PARTIAL']}
    drift = False
    if registered and rule.get('definition'):
        from .builder import BASELINE
        original = next((item for item in BASELINE['rules'] if item['id'] == ident), None)
        drift = original is None or any(definition.get(key) != original.get(key)
                                       for key in ('when', 'then', 'params', 'bom_impact', 'rule_type', 'source_type'))
        if drift:
            registered = None
    mode = ('deterministic' if registered else 'customer_confirmation' if ident in _CUSTOMER
            else 'manual' if ident in _MANUAL else 'reference' if definition.get('source_type') in ('vendor_constraint', 'ntt_catalog')
            else 'advisory' if definition.get('severity') == 'info' else 'manual')
    if drift:
        mode = 'manual'
    return {'mode': mode, 'adapter': registered[0].__name__ if registered else None,
            'supported': bool(registered), 'version': VERSION,
            'definition_drift': drift,
            'partial': bool(registered and partial.get(ident)),
            'coverage': partial.get(ident) if registered else None,
            'required_facts': registered[1] if registered else [],
            'parameter_schema': rule_parameters.schema(ident) if registered else []}


def _out(status, finding, *, inputs=None, missing=(), calculation=None, entity_ids=(), formula=None, reviewable_missing=()):
    return {'status': status, 'finding': finding, 'missing': list(missing), 'calculation': calculation,
            'reviewable_missing': list(reviewable_missing),
            'trace': {'inputs': inputs or {}, 'parameters': {}, 'entity_ids': sorted(set(entity_ids)),
                      'formula': formula}}


def _numeric(facts, key, *, minimum=0, maximum=1e12, integer=False):
    value = facts.get(key)
    if value is None:
        return None
    if (type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum
            or integer and value % 1):
        raise ValueError(key + ' has an invalid value or unit range.')
    return int(value) if integer else value


def _required(solution, fields):
    facts = solution.get('facts', {})
    missing = [key for key in fields if facts.get(key) is None]
    return facts, missing


def _metadata(solution):
    return solution.get('management', {}), {node['id']: node for node in solution.get('nodes', [])}


def _zones(solution):
    return sorted({node.get('zone') for node in solution.get('nodes', []) if node.get('zone')})


def _roles(solution, zone):
    meta, nodes = _metadata(solution)
    roles = {}
    for ident, entry in meta.get('nodes', {}).items():
        if ident in nodes and nodes[ident].get('zone') == zone:
            roles.setdefault(entry['role'], []).append(nodes[ident])
    return roles


def _quantity(nodes):
    total = 0
    for node in nodes:
        value = node.get('quantity')
        if type(value) is not int or not 1 <= value <= 10000:
            raise ValueError('Component quantities must be positive bounded whole numbers.')
        total += value
    return total


def _edge(solution, source, target):
    return any(edge.get('source') == source and edge.get('target') == target for edge in solution.get('edges', []))


def _vm_nodes(solution, zone=None):
    from .catalog import is_vm
    return [node for node in solution.get('nodes', []) if (zone is None or node.get('zone') == zone)
            and (is_vm(node.get('sku')) or node.get('requirement_kind') == 'vm_capacity')]


def _imported_records(solution):
    return {f'intake-{index + 1}': record for index, record in enumerate(solution.get('workloads', []))}


@_adapter('GOV-011')
def environment_declarations(rule, solution, parameters):
    records = _imported_records(solution)
    rows, missing = [], []
    for node in _vm_nodes(solution, 'Primary'):
        record = records.get(node['id'], {})
        environment = record.get('environment')
        label = record.get('environment_label')
        declared = (environment in ('production', 'nonproduction', 'template') and bool(label)
                    and record.get('environment_status') in ('reported', 'confirmed'))
        if not declared:
            missing.append('declared_environment:' + node['id'])
        rows.append({'node': node['id'], 'quantity': node['quantity'], 'environment': environment,
                     'label': label, 'source': record.get('environment_source'), 'declared': declared})
    prod = sum(row['quantity'] for row in rows if row['environment'] == 'production')
    nonprod = sum(row['quantity'] for row in rows if row['environment'] == 'nonproduction')
    if not rows:
        missing.append('workload_environment_inventory')
    if prod and not nonprod:
        missing.append('nonproduction_environment_scope')
    return _out('unknown' if missing else 'satisfied' if prod else 'not_applicable',
                'Environment labels are taken from declared workload inventory. Name-inferred labels require confirmation; absent nonproduction scope does not create a 40% synthetic estate, HA policy or backup policy.',
                missing=missing, calculation={'workloads': rows, 'production_instances': prod, 'nonproduction_instances': nonprod},
                entity_ids=[row['node'] for row in rows], formula='every imported VM has a declared environment; production inventory includes declared nonproduction scope')


@_adapter('CMP-007')
def minimum_worker_pools(rule, solution, parameters):
    from .rule_context import Context
    meta, nodes = _metadata(solution)
    if solution.get('platform') != 'openshift_virtualization':
        return _out('unknown', 'A provider-specific cluster minimum is required.', missing=['target_cluster_minimum'])
    if type(meta.get('production')) is not bool:
        return _out('unknown', 'Record the cluster production classification.', missing=['cluster_environment'])
    minimum = 3 if meta['production'] else 2
    rows, failures, missing = [], [], []
    declared_dr = Context(solution).dr().value is True
    for zone in _zones(solution):
        roles = _roles(solution, zone)
        deployed = any(node.get('zone') == zone and node.get('architecture_role') in ('app', 'database', 'messaging', 'service_host')
                       for node in solution.get('nodes', []))
        if not (roles.keys() & {'worker', 'control_plane', 'infra', 'management_host'} or _vm_nodes(solution, zone)
                or deployed or zone == 'Recovery' and declared_dr):
            continue
        pools = {}
        for worker in roles.get('worker', []):
            entry = meta['nodes'][worker['id']]
            label = entry.get('pool', 'Consolidated')
            pools.setdefault(label, []).append(worker)
        if not pools:
            missing.append('dedicated_worker_pool:' + zone)
        for pool, members in sorted(pools.items()):
            count = _quantity(members)
            if count < minimum:
                failures.append(zone + ':' + pool)
            rows.append({'zone': zone, 'pool': pool, 'host_count': count, 'minimum': minimum,
                         'recommended': 4 if meta['production'] else 2,
                         'maintenance_recommendation_met': count >= (4 if meta['production'] else 2)})
    if not rows and not missing:
        missing.append('dedicated_worker_pool')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'OpenShift dedicated worker pools require at least three production hosts or two nonproduction hosts per site. Four production hosts are recommended; separate management hosts do not make a worker pool larger. VMware/vSAN-specific minima are outside the target path.',
                inputs={'production': meta['production']}, missing=missing,
                calculation={'pools': rows, 'failures': failures},
                entity_ids=[node['id'] for node in nodes.values() if meta.get('nodes', {}).get(node['id'], {}).get('role') == 'worker'],
                formula='worker hosts per site and pool >= 3 (production) or 2 (nonproduction)')


@_adapter('CMP-015')
def guest_os_coverage(rule, solution, parameters):
    from .catalog import items_for
    from .guest_os_policy import assess_guest_os
    from . import licensing
    catalog = items_for(solution.get('pricebook'))
    records = _imported_records(solution)
    meta, _ = _metadata(solution)
    missing, failures, rows, entities = [], [], [], []
    for zone in _zones(solution):
        populations = {'rhel': [], 'windows_server': [], 'sles': [], 'ubuntu': []}
        for node in _vm_nodes(solution, zone):
            record = records.get(node['id']) or records.get(node.get('recovery_of'), {})
            os_name = record.get('guest_os')
            entities.append(node['id'])
            if not isinstance(os_name, str) or not os_name.strip():
                missing.append('guest_os:' + node['id'])
                continue
            family = assess_guest_os(os_name)['family']
            byol = [item for item in solution['nodes'] if item['zone'] == zone
                    and catalog.get(item['sku'], {}).get('sku') == 'NTT-LIC-BYOL-RECORD'
                    and (_edge(solution, node['id'], item['id']) or _edge(solution, item['id'], node['id']))
                    and isinstance(item.get('note'), str) and len(item['note'].strip()) >= 15]
            if record.get('customer_built_image') or record.get('custom_image'):
                missing.append('custom_image_managed_support:' + node['id'])
            if byol:
                # This establishes a scoped record only, never licence-transfer rights.
                rows.append({'node': node['id'], 'guest_os': os_name, 'coverage': 'scoped_byol_record', 'records': [item['id'] for item in byol]})
                continue
            if family in populations:
                populations[family].append(node)
            else:
                missing.append('os_image_or_byol_mapping:' + node['id'])
        for family, guests in populations.items():
            if not guests:
                continue
            if family == 'rhel':
                sku = 'NTT-LIC-RHEL-VM'
                required = _quantity(guests)
            elif family in ('sles', 'ubuntu') and meta.get('profile') == 'ntt_dpc':
                sku = 'NTT-DPC-SLES-VM' if family == 'sles' else 'NTT-DPC-UBUNTU-VM'
                required = _quantity(guests)
            elif meta.get('profile') == 'ntt_dpc':
                workers = _roles(solution, zone).get('worker', [])
                profiles = [meta['nodes'][node['id']].get('host_profile') for node in workers]
                if not profiles or any(not profile or profile != profiles[0] for profile in profiles):
                    missing.append('windows_eligible_host_scope:' + zone)
                    continue
                plan = licensing.windows(_quantity(workers), profile=profiles[0], guest_count=_quantity(guests))
                sku, required = plan['sku'], plan['quantity']
            else:
                missing.append('windows_provider_metric:' + zone)
                continue
            lines = [node for node in solution['nodes'] if node['zone'] == zone and catalog.get(node['sku'], {}).get('sku') == sku]
            available = _quantity(lines)
            if available < required:
                failures.append(zone + ':' + family)
            entities.extend(node['id'] for node in lines)
            rows.append({'zone': zone, 'family': family, 'guest_instances': _quantity(guests), 'catalog_sku': sku,
                         'required_units': required, 'purchased_units': available,
                         'workloads': [node['id'] for node in guests], 'lines': [node['id'] for node in lines]})
    if not _vm_nodes(solution):
        return _out('not_applicable', 'No VM guest population is present.')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'Each known guest OS has a matching catalog licence population or a directly linked BYOL record. Generic image-deployment and managed-OS services do not substitute for the OS line. Vendor support and BYOL rights remain separate reviews.',
                missing=missing, calculation={'coverage': rows, 'failures': failures}, entity_ids=entities,
                formula='matching OS catalogue units >= guest/physical-core metric per site; otherwise a scoped BYOL record is required')


@_adapter('COM-001')
def customer_bom_boundary(rule, solution, parameters):
    from .catalog import items_for
    from .domain import price
    from .management import included
    from .dpc import LOGICAL_ROLES
    catalog = items_for(solution.get('pricebook'))
    meta, _ = _metadata(solution)
    if not solution.get('nodes'):
        return _out('unknown', 'Add the customer resource and service scope before checking the BoM boundary.', missing=['customer_bom'])
    rows, missing, failures = [], [], []
    for node in solution.get('nodes', []):
        entry = meta.get('nodes', {}).get(node['id'], {})
        item = catalog.get(node['sku'])
        excluded = included(solution, node['id'])
        placement = node.get('placement', solution.get('mode'))
        physical = entry.get('role') in ('worker', 'management_host') or item and item.get('family') == 'compute_dedicated'
        if physical and placement == 'shared' and not excluded:
            failures.append('shared_internal_host:' + node['id'])
        if meta.get('profile') == 'ntt_dpc' and entry.get('role') in LOGICAL_ROLES and not excluded:
            failures.append('double_billed_logical_allocation:' + node['id'])
        if not excluded and item is None:
            missing.append('sellable_catalog_mapping:' + node['id'])
        rows.append({'node': node['id'], 'sku': node['sku'], 'placement': placement,
                     'catalog_sku': item.get('sku') if item else None, 'customer_billable': not excluded,
                     'role': entry.get('role')})
    priced = price(solution)
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'Customer BoM lines are catalog offerings; shared-platform physical hosts remain internal, and DPC logical allocations are included in the explicit physical/service pool. Mapping does not imply approved price or entitlement.',
                inputs={'mode': solution.get('mode'), 'pricebook': solution.get('pricebook')}, missing=missing,
                calculation={'boundary': rows, 'priced_line_nodes': [row['node'] for row in priced['lines']], 'failures': failures},
                entity_ids=[row['node'] for row in rows], formula='customer billable = sellable catalog offering minus included allocations; no shared internal hosts')


@_adapter('CMP-001')
def vm_mapping(rule, solution, parameters):
    from .catalog import items_for
    catalog = items_for(solution.get('pricebook'))
    records = {f'intake-{index + 1}': record for index, record in enumerate(solution.get('workloads', []))}
    missing, failures, rows = [], [], []
    guests = _vm_nodes(solution)
    for node in guests:
        record = records.get(node['id']) or records.get(node.get('recovery_of'), {})
        item = catalog.get(node['sku'], {})
        requested = (record.get('vcpu'), record.get('ram_gib')) if record else (item.get('cpu'), item.get('memory'))
        if any(value is None or value == 0 for value in requested) or not item.get('cpu') or not item.get('memory'):
            missing.append('workload_sizing:' + node['id'])
            continue
        cpu, ram = (_numeric({'value': value}, 'value', minimum=.001) for value in requested)
        fits = item['cpu'] >= cpu and item['memory'] >= ram
        rows.append({'node': node['id'], 'requested_vcpu': cpu, 'requested_memory_gib': ram,
                     'mapped_vcpu': item['cpu'], 'mapped_memory_gib': item['memory'], 'fits': fits})
        if not fits:
            failures.append(node['id'])
    requested_count = _numeric(solution.get('facts', {}), 'vm_count', integer=True)
    primary_count = _quantity(_vm_nodes(solution, 'Primary'))
    if requested_count is not None and primary_count != requested_count:
        failures.append('vm_count')
    if not guests:
        missing.append('workloads')
    dpc = solution.get('management', {}).get('profile') == 'ntt_dpc'
    # DPC guest allocation is included in host pricing; a per-VM cheapest-price claim is inapplicable.
    if not dpc:
        missing.append('catalog_flavour_price_optimization')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'Mapped VM capacity must not round down CPU or RAM; the primary VM total must match the requirement. DPC guests are host-backed allocations; standalone cheapest-flavour selection is not asserted.',
                inputs={'requested_vm_count': requested_count, 'primary_vm_count': primary_count}, missing=missing,
                calculation={'workloads': rows, 'failures': failures}, entity_ids=[n['id'] for n in guests],
                formula='mapped vCPU >= required vCPU AND mapped GiB >= required GiB')


@_adapter('CMP-005', 'CMP-006', 'CMP-009', 'CMP-010')
def worker_capacity(rule, solution, parameters):
    from . import management, placement
    meta, nodes = _metadata(solution)
    if solution.get('platform') != 'openshift_virtualization':
        return _out('unknown', 'A target-specific capacity adapter is required.', missing=['target_capacity_adapter'])
    missing, calculations, entities, failures = [], [], [], []
    production = meta.get('production', True)
    lost = parameters.get('prod_host_failures_tolerated', 0) if production else 0
    for zone in _zones(solution):
        workers = _roles(solution, zone).get('worker', [])
        workloads = management._workloads(solution, zone)
        if not workers:
            missing.append('worker_pool:' + zone)
            continue
        pools = {}
        for worker in workers:
            entry = meta['nodes'][worker['id']]
            pools.setdefault(entry.get('pool', 'Consolidated'), []).append(worker)
        records = {f'intake-{index + 1}': record for index, record in enumerate(solution.get('workloads', []))}
        isolated = meta.get('dpc_options', {}).get('consolidate_clusters') is False
        for label, members in sorted(pools.items()):
            profiles = [meta['nodes'][node['id']].get('host_profile') for node in members]
            if any(not profile for profile in profiles) or any(profile != profiles[0] for profile in profiles):
                missing.append('homogeneous_host_profile:' + zone + ':' + label)
                continue
            selected = []
            for workload in workloads:
                node = nodes[workload['id']]
                record = records.get(node['id']) or records.get(node.get('recovery_of'), {})
                if not isolated and len(pools) == 1 or str(record.get('cluster_label') or 'Unassigned') == label:
                    selected.append(workload)
            if (isolated or len(pools) > 1) and not selected:
                missing.append('workload_pool_mapping:' + zone + ':' + label)
            profile = profiles[0]
            cpu_ratio = 1 if profile.get('allocatable_vcpu') is not None else _numeric(solution.get('facts', {}), 'cpu_ratio', minimum=1) or 1
            memory_ratio = profile.get('memory_ratio', 1)
            plan = placement.assess(selected, _quantity(members), failed_hosts=lost, cpu_ratio=cpu_ratio,
                                    memory_ratio=memory_ratio, production=production, profile=profile)
            if rule['id'] == 'CMP-010' and plan['status'] == 'satisfied':
                for allocation in plan['placements']:
                    if (allocation['vcpu_used'] / plan['vcpu_per_host'] * 100 > parameters['max_cpu_util_after_failure']
                            or allocation['memory_gib_used'] / plan['allocatable_memory_gib_per_host'] * 100 > parameters['max_ram_util_after_failure']):
                        plan['status'] = 'violated'
            if plan['status'] == 'unknown':
                missing.extend('workload_sizing:' + ident for ident in plan['missing_sizing'])
            elif plan['status'] == 'violated':
                failures.append(zone + ':' + label)
            entities.extend(node['id'] for node in members)
            entities.extend(item['id'] for item in selected)
            calculations.append({'zone': zone, 'pool': label, **plan})
            if rule['id'] == 'CMP-005':
                for workload in selected:
                    node = nodes[workload['id']]
                    record = records.get(node['id']) or records.get(node.get('recovery_of'), {})
                    if record.get('numa_sensitive') is True or node.get('architecture_role') == 'database':
                        # Aggregate host RAM cannot establish socket-local memory or NUMA pinning.
                        missing.append('numa_socket_capacity:' + workload['id'])
        if isolated or len(pools) > 1:
            for workload in workloads:
                node = nodes[workload['id']]
                record = records.get(node['id']) or records.get(node.get('recovery_of'), {})
                if str(record.get('cluster_label') or 'Unassigned') not in pools:
                    missing.append('workload_pool_mapping:' + workload['id'])
    return _out('violated' if failures else 'unknown' if missing or not calculations else 'satisfied',
                'Capacity is recalculated from actual worker quantities per site and pool. Explicit allocatable CPU and RAM already contain platform reserve; no second overcommit or reserve is applied. NUMA and anti-affinity are separate constraints.',
                inputs={'production': production}, missing=missing, calculation={'pools': calculations, 'failed_pools': failures},
                entity_ids=entities, formula='first-fit decreasing on surviving homogeneous hosts; production memory ratio = 1')


@_adapter('OCP-002', 'OCP-004', 'OCP-009', 'OCP-015', 'NET-002', 'NET-008', 'NET-009', 'SEC-006', 'OCV-002', 'SEC-001')
def platform_graph(rule, solution, parameters):
    meta, nodes = _metadata(solution)
    if not meta.get('nodes'):
        return _out('unknown', 'Apply a target platform graph before dependency validation.', missing=['management_graph'])
    if solution.get('platform') != 'openshift_virtualization':
        return _out('unknown', 'This adapter currently covers OpenShift platform topology.', missing=['target_graph_adapter'])
    failures, missing, checks, entities = [], [], [], []
    ident = rule['id']
    for zone in _zones(solution):
        roles = _roles(solution, zone)
        counts = {role: _quantity(members) for role, members in roles.items()}
        entities.extend(node['id'] for members in roles.values() for node in members)
        required = []
        if ident == 'OCP-002':
            if counts.get('control_plane', 0) != 3 or counts.get('worker', 0) < (3 if meta.get('production', True) else 2):
                failures.append(zone + ':control_plane_or_workers')
        elif ident == 'OCP-004':
            if not meta.get('production', True):
                continue
            from .management import _owned_waiver
            if counts.get('infra', 0) < 3 and not _owned_waiver(meta.get('infra_waiver')):
                failures.append(zone + ':infra_or_owned_waiver')
        elif ident == 'OCP-009':
            required = ['api_load_balancer', 'ingress_load_balancer', 'dns', 'certificates']
            missing.append('api_ingress_vip_dns_certificate_coverage:' + zone)
            for dep in ('dns', 'certificates'):
                for destination in ('api_load_balancer', 'ingress_load_balancer'):
                    if not any(_edge(solution, a['id'], b['id']) for a in roles.get(dep, []) for b in roles.get(destination, [])):
                        failures.append(zone + ':' + dep + '->' + destination)
        elif ident == 'OCP-015':
            required = ['backup']
            for node in roles.get('worker', []) + roles.get('management_host', []):
                if not any(_edge(solution, node['id'], backup['id']) for backup in roles.get('backup', [])):
                    failures.append(node['id'] + ':platform_backup_edge')
            # Platform state is not proven by a generic VM/config backup edge.
            missing.append('platform_state_backup_policy:' + zone)
        elif ident in ('NET-002', 'NET-008'):
            required = ['internet', 'firewall', 'ingress_load_balancer'] if ident == 'NET-002' else ['ingress_load_balancer']
            if ident == 'NET-002':
                missing.extend(['public_ip_allocation:' + zone, 'http_waf_and_criticality_ddos_scope:' + zone])
                for a, b in (('internet', 'firewall'), ('firewall', 'ingress_load_balancer')):
                    if not any(_edge(solution, x['id'], y['id']) for x in roles.get(a, []) for y in roles.get(b, [])):
                        failures.append(zone + ':' + a + '->' + b)
            if meta.get('production', True) and counts.get('ingress_load_balancer', 0) < 2:
                failures.append(zone + ':load_balancer_ha_pair')
            if ident == 'NET-008':
                missing.append('service_endpoint_and_tls_coverage:' + zone)
        elif ident == 'NET-009':
            required = ['dns']
            missing.append('external_dns_and_failover_policy:' + zone)
        elif ident == 'SEC-006':
            required = ['bastion', 'api_load_balancer']
            missing.append('vpn_pam_and_session_recording_policy:' + zone)
            if not any(_edge(solution, a['id'], b['id']) for a in roles.get('bastion', []) for b in roles.get('api_load_balancer', [])):
                failures.append(zone + ':private_admin_path')
            for a in roles.get('internet', []):
                for b in roles.get('worker', []) + roles.get('management_host', []) + roles.get('control_plane', []):
                    if _edge(solution, a['id'], b['id']):
                        failures.append(a['id'] + '->' + b['id'])
        elif ident == 'OCV-002':
            required = ['portworx', 'pure_storage'] if meta.get('profile') == 'ntt_dpc' else ['odf']
            if meta.get('profile') == 'ntt_dpc':
                if not any(_edge(solution, a['id'], b['id']) for a in roles.get('portworx', []) for b in roles.get('pure_storage', [])):
                    failures.append(zone + ':portworx->pure_storage')
                for guest in _vm_nodes(solution, zone):
                    if not any(_edge(solution, guest['id'], storage['id']) for storage in roles.get('portworx', [])):
                        failures.append(guest['id'] + ':persistent_storage_edge')
            missing.append('approved_rwx_storage_class:' + zone)
        elif ident == 'SEC-001':
            required = ['firewall', 'internet', 'logging', 'operations']
            from .catalog import items_for
            catalog = items_for(solution.get('pricebook'))
            site_nodes = [node for node in solution['nodes'] if node['zone'] == zone]
            addresses = [node for node in site_nodes if node['sku'] in ('ip', 'dpc-public-ip')
                         or meta['nodes'].get(node['id'], {}).get('role') == 'public_ip']
            subscriptions = [node for node in site_nodes if catalog.get(node['sku'], {}).get('sku') in
                             ('NTT-SEC-FW-SUB-TP', 'NTT-DPC-PA-TP')]
            address_key = 'dr_public_ips' if zone == 'Recovery' else 'allocated_public_ips'
            allocated = _numeric(solution.get('facts', {}), address_key, integer=True)
            if allocated is None:
                missing.append(address_key)
            elif allocated < 1 or allocated != _quantity(addresses):
                failures.append(zone + ':public_ip_quantity_does_not_match_configuration')
            if not addresses:
                failures.append(zone + ':public_ip_components_absent')
            for address in addresses:
                if catalog.get(address['sku'], {}).get('unit', '').split('/')[0].strip().lower() not in ('ip', 'address'):
                    missing.append('public_ip_catalog_unit:' + address['id'])
            subscription_owners = {}
            for firewall in roles.get('firewall', []):
                unit = catalog.get(firewall['sku'], {}).get('unit', '').split('/')[0].strip().lower()
                appliances = firewall['quantity'] * (2 if unit == 'ha pair' else 1) if unit in ('ha pair', 'virtual appliance', 'physical appliance', 'appliance', 'device') else None
                attached = [node for node in subscriptions if _edge(solution, firewall['id'], node['id'])]
                if appliances is None:
                    missing.append('firewall_appliance_unit:' + firewall['id'])
                elif _quantity(attached) < appliances:
                    failures.append(firewall['id'] + ':threat_subscription_quantity_below_appliance_count')
                for subscription in attached:
                    previous_owner = subscription_owners.setdefault(subscription['id'], firewall['id'])
                    if previous_owner != firewall['id']:
                        missing.append('threat_subscription_allocation:' + subscription['id'])
                    if catalog.get(subscription['sku'], {}).get('unit', '').split('/')[0].strip().lower() not in ('per firewall', 'virtual appliance', 'physical appliance', 'appliance'):
                        missing.append('threat_subscription_catalog_unit:' + subscription['id'])
                for dep in ('logging', 'operations'):
                    if not any(_edge(solution, firewall['id'], target['id']) for target in roles.get(dep, [])):
                        failures.append(firewall['id'] + ':missing_' + dep + '_relationship')
                if not any(_edge(solution, firewall['id'], address['id']) for address in addresses):
                    failures.append(firewall['id'] + ':missing_public_ip_relationship')
                checks.append({'firewall': firewall['id'], 'appliances': appliances, 'threat_subscription_units': _quantity(attached),
                               'subscription_ids': [node['id'] for node in attached]})
            checks.append({'zone': zone, 'public_ip_fact': address_key, 'configured_public_ips': allocated, 'purchased_public_ips': _quantity(addresses)})
            missing.extend(['threat_prevention_entitlement:' + zone, 'firewall_siem_and_management_scope:' + zone])
        for role in required:
            if not counts.get(role):
                failures.append(zone + ':' + role)
        checks.append({'zone': zone, 'quantities': counts, 'required_roles': required})
    dangling = [edge['id'] for edge in solution.get('edges', []) if edge.get('source') not in nodes or edge.get('target') not in nodes]
    failures.extend(dangling)
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'Graph roles, quantities and explicit dependencies are checked per deployment site. Presence does not certify appliance throughput, subscription inclusions or recovery support.',
                missing=missing, calculation={'zones': checks, 'failures': failures}, entity_ids=entities,
                formula='required node roles + minimum quantities + required directed edges; no dangling endpoints')


@_adapter('MS-001', 'MS-002')
def managed_coverage(rule, solution, parameters):
    facts = solution.get('facts', {})
    tier = facts.get('management_tier')
    # The adopted NTT managed OS offering is the 24x7 service.
    sku = 'managed' if tier == 'business-hours' else 'managed-24'
    failures, rows, missing = [], [], []
    if facts.get('management_model') != 'managed':
        return _out('unknown', 'Record managed-service scope and explicit customer exclusions.', missing=['management_model'])
    for zone in _zones(solution):
        for location in ('shared', 'dedicated'):
            guests = [n for n in _vm_nodes(solution, zone) if n.get('placement', solution.get('mode')) == location]
            services = [n for n in solution['nodes'] if n['zone'] == zone and n['sku'] == sku and n.get('placement', solution.get('mode')) == location]
            need, available = _quantity(guests), _quantity(services)
            if need > available:
                failures.append(zone + ':' + location)
            rows.append({'zone': zone, 'placement': location, 'required_guests': need, 'managed_units': available})
            if need and rule['id'] == 'MS-001':
                missing.append('monitoring_agent_and_patch_window:' + zone + ':' + location)
        if rule['id'] == 'MS-002':
            roles = _roles(solution, zone)
            if roles.get('worker') and not roles.get('operations'):
                failures.append(zone + ':platform_operations')
            if roles.get('firewall') or roles.get('backup'):
                missing.append('managed_firewall_backup_scope:' + zone)
            # Platform operations are not a blanket DB/middleware support contract.
            if any(n.get('architecture_role') in ('database', 'messaging', 'service_host') for n in solution['nodes'] if n['zone'] == zone):
                missing.append('database_middleware_managed_service_scope:' + zone)
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'Managed OS quantities cover guest instances by site and tenancy; dedicated platform operations are separately represented. Database and middleware support requires explicit scope.',
                inputs={'management_model': facts.get('management_model'), 'management_tier': tier or 'catalog 24x7 service'},
                missing=missing, calculation={'coverage': rows, 'failures': failures}, entity_ids=[n['id'] for n in _vm_nodes(solution)],
                formula='managed OS units >= guest VM instances per site and tenancy')


@_adapter('GOV-007', 'GOV-008', 'COM-003', 'COM-004', 'COM-006')
def commercial(rule, solution, parameters):
    from .domain import price
    from .management import included
    priced = price(solution)
    ident = rule['id']
    missing = [row['id'] for row in priced['unpriced_nodes']]
    failures = []
    if ident == 'COM-003':
        _quantity(solution['nodes'])
        # Catalog conversion and capacity after rounding remain explicit checks.
        from .catalog import items_for
        catalog = items_for(solution.get('pricebook'))
        missing.extend('unit_conversion:' + n['id'] for n in solution['nodes']
                       if not included(solution, n['id']) and catalog.get(n['sku'], {}).get('quantity_conversion'))
        missing.append('per_line_calculated_need_and_purchase_remainder')
    if ident == 'GOV-007':
        metadata = solution.get('management', {}).get('nodes', {})
        for node in solution['nodes']:
            entry = metadata.get(node['id'], {})
            if not (entry.get('requirement_id') or entry.get('rule_id') or node.get('requirement_id') or node.get('rule_id')):
                missing.append('requirement_trace:' + node['id'])
    if ident == 'COM-006':
        failures = [line['node'] for line in priced['lines'] if line['below_floor']]
        # Price floors are not cost prices. Expose no editable margin setting until
        # the cost contract exists; source min_margin_pct remains reference metadata.
        missing.append('finance_margin_policy')
    trace = {'pricebook': priced['pricebook'], 'currency': priced['currency'], 'discount_percent': solution.get('discount'),
             'monthly': priced['monthly'], 'one_time': priced['setup'], 'contract': priced['contract'],
             'lines': priced['lines'], 'included_nodes': [n['id'] for n in solution['nodes'] if included(solution, n['id'])],
             'below_floor_nodes': failures, 'estimated_prices': any(line.get('estimated') for line in priced['lines'])}
    if ident == 'COM-003' and solution.get('platform') == 'openshift_virtualization':
        placement_result = worker_capacity({'id': 'CMP-006'}, solution, rule_parameters.defaults('CMP-006'))
        trace['post_rounding_placement'] = placement_result['calculation']
        missing.extend(placement_result['missing'])
        if placement_result['status'] == 'violated':
            failures.append('post_rounding_placement')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied',
                'Server-priced lines reconcile to the versioned catalog; included allocations are identified separately. Estimated catalog prices do not grant commercial approval. Floors are not cost prices.',
                inputs={'term_months': solution.get('term')}, missing=missing, calculation=trace,
                entity_ids=[n['id'] for n in solution['nodes']], formula='domain.price: purchasable units × catalog rate × authorized requested discount; recurring and setup separated')


@_adapter('OCP-005', 'OCV-006', 'LIC-001', 'LIC-005')
def subscription_units(rule, solution, parameters):
    from . import licensing
    from .catalog import items_for
    meta, nodes = _metadata(solution)
    if meta.get('profile') != 'ntt_dpc':
        return _out('unknown', 'This adapter validates the dedicated NTT physical and guest subscription populations.', missing=['dpc_subscription_scope'])
    rows, missing, failures, entities = [], [], [], []
    records = {f'intake-{index + 1}': record for index, record in enumerate(solution.get('workloads', []))}
    catalog = items_for(solution.get('pricebook'))
    for zone in _zones(solution):
        roles = _roles(solution, zone)
        workers, managers, guests = roles.get('worker', []), roles.get('management_host', []), _vm_nodes(solution, zone)
        profiles = [meta['nodes'][node['id']].get('host_profile') for node in workers + managers]
        if not profiles or any(not profile for profile in profiles) or any(profile != profiles[0] for profile in profiles):
            missing.append('physical_host_profile:' + zone)
            continue
        if rule['id'] in ('OCP-005', 'OCV-006'):
            plans = licensing.dpc(_quantity(workers), _quantity(managers), _quantity(guests), profile=profiles[0])
        else:
            windows = rhel = 0
            for guest in guests:
                record = records.get(guest['id']) or records.get(guest.get('recovery_of'), {})
                text = str(record.get('guest_os') or '').lower()
                if not text:
                    missing.append('guest_os:' + guest['id'])
                if 'windows' in text:
                    windows += guest['quantity']
                if 'red hat' in text or 'rhel' in text:
                    rhel += guest['quantity']
            count = windows if rule['id'] == 'LIC-001' else rhel
            if not count:
                continue
            plans = {'windows': licensing.windows(_quantity(workers), profile=profiles[0], guest_count=windows)} if rule['id'] == 'LIC-001' else {'rhel': licensing.rhel(rhel)}
        for name, plan in plans.items():
            matching = [node for node in solution['nodes'] if node['zone'] == zone and
                        (node['sku'] == plan['sku'] or catalog.get(node['sku'], {}).get('sku') == plan['sku'])]
            actual = _quantity(matching)
            required = plan['quantity']
            if actual != required:
                failures.append(zone + ':' + name)
            rows.append({'zone': zone, 'subscription': name, 'sku': plan['sku'], 'unit': plan['unit'],
                         'required': required, 'purchased': actual, 'entitlement_status': plan['status']})
            entities.extend(node['id'] for node in matching)
        if rule['id'] == 'OCV-006':
            missing.append('ove_full_openshift_edition_comparison:' + zone)
        elif rule['id'] == 'LIC-001':
            missing.append('windows_standard_datacenter_crossover:' + zone)
        elif rule['id'] == 'LIC-005':
            missing.append('rhel_provider_byol_vdc_option_selection:' + zone)
    status = 'violated' if failures else 'unknown' if missing else 'satisfied' if rows else 'not_applicable'
    return _out(status,
                'Subscription quantities are recalculated from physical hosts and guest populations. Logical control-plane/infra allocations and CPU threads are not additional physical licence units. Edition, hosted-service rights and contract approval remain separate evidence.',
                missing=missing, calculation={'subscriptions': rows, 'failures': failures}, entity_ids=entities,
                formula='OVE/ACM/Portworx = worker hosts + management hosts per site; AAP = guest VM instances; guest OS uses licensing.py')


@_adapter('BKP-004', facts=('protected_tb', 'fulls_retained', 'incrementals_retained', 'backup_copies', 'repository_tb'))
def backup_retention(rule, solution, parameters):
    fields = _REGISTRY[rule['id']][1]
    facts, missing = _required(solution, fields)
    if missing:
        return _out('unknown', 'Confirm protected data, retained fulls/increments, copies and repository capacity.', missing=missing)
    full = _numeric(facts, 'protected_tb')
    fulls = _numeric(facts, 'fulls_retained', minimum=1, integer=True)
    increments = _numeric(facts, 'incrementals_retained', integer=True)
    copies = _numeric(facts, 'backup_copies', minimum=1, integer=True)
    available = _numeric(facts, 'repository_tb')
    change = _numeric(facts, 'daily_change_pct', maximum=100)
    if change is None:
        change = parameters['daily_change_pct']
    reduction = _numeric(facts, 'reduction_ratio', minimum=1) or parameters['reduction_ratio_default']
    required = (full * fulls + full * change / 100 * increments) * copies / reduction
    if reduction > 1:
        from .rules import signature
        review = solution.get('evidence', {}).get(rule['id'], {})
        if not (review.get('rule_signature') == signature(rule) and review.get('status') == 'satisfied'
                and review.get('actor') and review.get('role') in ('architect', 'delivery')
                and len(str(review.get('measurement_source', '')).strip()) >= 10
                and review.get('measured_reduction_ratio') == reduction):
            missing.append('measured_reduction_evidence')
    return _out('violated' if available < required else 'unknown' if missing else 'satisfied',
                'Retained-full and incremental sizing uses equal-policy copies; periodic-full schedules, metadata and legal holds must be represented separately. Unmeasured reduction defaults to 1:1.',
                inputs={'protected_tb': full, 'fulls_retained': fulls, 'daily_change_pct': change,
                        'daily_change_basis': 'supplied_fact' if facts.get('daily_change_pct') is not None else 'planning_parameter',
                        'incrementals_retained': increments, 'backup_copies': copies, 'reduction_ratio': reduction},
                missing=missing, calculation={'required': round(required, 6), 'available': available, 'unit': 'TB'},
                formula='(protected TB × fulls + protected TB × daily change % / 100 × increments) × copies / reduction')


@_adapter('DR-006', facts=('replication_gb', 'replication_seconds', 'link_gbps'))
def replication(rule, solution, parameters):
    facts, missing = _required(solution, _REGISTRY[rule['id']][1])
    if missing:
        return _out('unknown', 'Measure replication payload and its busy transfer window; record link capacity.', missing=missing)
    payload = _numeric(facts, 'replication_gb')
    seconds = _numeric(facts, 'replication_seconds', minimum=.001)
    available = _numeric(facts, 'link_gbps')
    fraction = _numeric(facts, 'link_fraction', minimum=.001, maximum=1)
    fraction = fraction if fraction is not None else parameters['usable_link_fraction']
    required = payload * 8 / seconds / fraction
    return _out('satisfied' if available >= required else 'violated', 'Replication bandwidth meets the recorded busy-window inputs only; initial seeding and outage catch-up are separate checks.',
                inputs={'replication_gb': payload, 'replication_seconds': seconds, 'usable_link_fraction': fraction},
                calculation={'required': round(required, 6), 'available': available, 'unit': 'Gb/s'},
                formula='busy-window GB × 8 / seconds / usable link fraction')


@_adapter('BKP-010', facts=('restore_gb', 'rto_minutes', 'restart_minutes'))
def restore(rule, solution, parameters):
    facts, missing = _required(solution, _REGISTRY[rule['id']][1])
    if missing:
        return _out('unknown', 'Record restore size, recovery objective and application recovery time.', missing=missing)
    data = _numeric(facts, 'restore_gb')
    rto = _numeric(facts, 'rto_minutes', minimum=.001)
    restart = _numeric(facts, 'restart_minutes')
    throughput = _numeric(facts, 'restore_mbps', minimum=.001)
    assumed = throughput is None
    throughput = throughput if throughput is not None else (_numeric(facts, 'planned_restore_mbps', minimum=.001) or parameters['restore_throughput_tb_per_hour'] * 1e6 / 3600)
    required = data * 1000 / throughput / 60 + restart
    if assumed:
        missing.append('measured_restore_throughput')
    return _out('violated' if required > rto else 'unknown' if missing else 'satisfied',
                'Restore and application recovery are calculated together. A planning throughput gives a projection, not a successful restore test.',
                inputs={'restore_gb': data, 'restore_mbps': throughput, 'throughput_basis': 'planning_parameter' if assumed else 'supplied_fact', 'restart_minutes': restart},
                missing=missing, calculation={'required': round(required, 6), 'available': rto, 'unit': 'minutes'},
                formula='restore GB × 1000 / MB per second / 60 + application recovery minutes')


def evaluate(rule, solution, context=None):
    """Return a technical verdict; policy ownership and authorization are separate."""
    if not rule.get('definition'):
        return None
    metadata = describe(rule)
    parameters = rule_parameters.resolve(rule)
    from .rule_extensions import declarations
    extension = declarations()['REGISTRY'].get(rule['id'])
    adapter = (extension, []) if extension else _REGISTRY.get(rule['id'])
    if not metadata['supported']:
        adapter = None
    if adapter:
        try:
            result = adapter[0](rule, solution, parameters)
        except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
            result = _out('violated', 'Invalid calculation input: ' + str(exc)[:240], missing=['valid_typed_inputs'])
    else:
        labels = {'reference': 'A versioned catalog or vendor reference is required; no executable adapter is configured.',
                  'customer_confirmation': 'A named customer or service-owner confirmation is required.',
                  'manual': 'An accountable technical or commercial judgment is required; this rule is not automated.',
                  'advisory': 'This is guidance; it is not an automated pass.'}
        message = ('The source rule definition has changed. Its registered calculator does not execute the revised prose; an adapter review is required.'
                   if metadata.get('definition_drift') else labels[metadata['mode']])
        result = _out('unknown', message, missing=[metadata['mode'] + ':' + rule['id']])
    result['automation'] = metadata
    # These are external configuration/contract documents, not missing numeric
    # inputs or a failed calculation. The result must explicitly enumerate them.
    legacy_reviews = {
        'OCP-009': ('api_ingress_vip_dns_certificate_coverage:',),
        'OCP-015': ('platform_state_backup_policy:',),
        'OCV-002': ('approved_rwx_storage_class:',),
        'OCV-006': ('ove_full_openshift_edition_comparison:',),
        'NET-008': ('service_endpoint_and_tls_coverage:',),
        'NET-009': ('external_dns_and_failover_policy:',),
        'SEC-001': ('threat_prevention_entitlement:', 'firewall_siem_and_management_scope:'),
        'SEC-006': ('vpn_pam_and_session_recording_policy:',),
        'MS-001': ('monitoring_agent_and_patch_window:',),
        'MS-002': ('managed_firewall_backup_scope:', 'database_middleware_managed_service_scope:'),
        'LIC-001': ('windows_standard_datacenter_crossover:',),
        'LIC-005': ('rhel_provider_byol_vdc_option_selection:',),
        'CMP-015': ('custom_image_managed_support:', 'windows_provider_metric:'),
    }
    if not extension and rule['id'] in legacy_reviews:
        result['reviewable_missing'] = [key for key in result['missing'] if key.startswith(legacy_reviews[rule['id']])]
    permitted = set(result.get('reviewable_missing', [])) & set(result.get('missing', []))
    result['reviewable_missing'] = sorted(permitted)
    result['review_ready'] = bool(metadata['supported'] and result['status'] == 'unknown'
                                  and result['missing'] and set(result['missing']) <= permitted)
    result['trace']['parameters'] = parameters
    result['trace']['rule_id'] = rule['id']
    result['trace']['adapter_version'] = VERSION
    return result
