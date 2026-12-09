"""Bounded engineering checks over proposed configuration and the saved graph.

These checks calculate design adequacy; they do not confer vendor certification,
licence rights, operating evidence, or policy approval.
"""
from copy import deepcopy
import ipaddress
import math


REGISTRY = {}
FACT_SCHEMA = {}
PARAMETER_SCHEMAS = {}
REQUIRED_FACTS = {}
PARTIAL = {}


def _field(key, label, kind='number', values=None, minimum=0, maximum=1e12):
    spec = {'label': label, 'type': kind}
    if kind == 'number':
        spec.update(minimum=minimum, maximum=maximum)
    if values:
        spec['values'] = list(values)
    FACT_SCHEMA[key] = spec
    return key


def _parameter(key, label, unit, default, minimum=0, maximum=1e12, integer=False):
    return {'key': key, 'label': label, 'unit': unit, 'type': 'integer' if integer else 'number',
            'default': default, 'minimum': minimum, 'maximum': maximum, 'nullable': False}


def _register(ident, fields=(), parameters=(), partial=None):
    def decorate(function):
        REGISTRY[ident] = function
        REQUIRED_FACTS[ident] = list(fields)
        PARAMETER_SCHEMAS[ident] = list(parameters)
        if partial:
            PARTIAL[ident] = partial
        return function
    return decorate


class Check:
    def __init__(self, solution):
        self.solution = solution
        self.inputs, self.missing, self.failures, self.rows, self.review = {}, [], [], [], []
        self.entities = set()

    def get(self, key, optional=False):
        value = self.solution.get('facts', {}).get(key)
        self.inputs[key] = value
        if value is None:
            if not optional:
                self.missing.append(key)
            return None
        spec = FACT_SCHEMA[key]
        kind = spec['type']
        valid = (kind == 'number' and type(value) in (int, float) and math.isfinite(value)
                 and spec['minimum'] <= value <= spec['maximum']
                 or kind == 'boolean' and type(value) is bool
                 or kind == 'text' and isinstance(value, str) and bool(value.strip())
                 or kind == 'string_list' and isinstance(value, list) and len(value) <= 10000
                 and all(isinstance(item, str) and item.strip() for item in value))
        if not valid or spec.get('values') and any(item not in spec['values'] for item in (value if isinstance(value, list) else [value])):
            raise ValueError(key + ' has an invalid typed value.')
        return value

    def require(self, keys):
        return [self.get(key) for key in keys]

    def test(self, expression, finding):
        if not expression:
            self.failures.append(finding)

    def external(self, key):
        self.missing.append(key)
        self.review.append(key)

    def cover(self, key, nodes):
        expected = {node['id'] for node in nodes}
        self.entities.update(expected)
        supplied = self.get(key)
        if supplied is None:
            return
        unknown = set(supplied) - {node['id'] for node in self.solution.get('nodes', [])}
        self.test(not unknown, key + ': unknown graph ids ' + ', '.join(sorted(unknown)))
        absent = expected - set(supplied)
        self.test(not absent, key + ': uncovered ' + ', '.join(sorted(absent)))
        self.rows.append({'coverage_field': key, 'required_ids': sorted(expected), 'covered_ids': sorted(set(supplied))})

    def finish(self, finding, formula=None):
        from .rule_automation import _out
        result = _out('violated' if self.failures else 'unknown' if self.missing else 'satisfied', finding,
                      inputs=self.inputs, missing=sorted(set(self.missing)), entity_ids=self.entities,
                      calculation={'checks': self.rows, 'failures': self.failures}, formula=formula)
        result['reviewable_missing'] = sorted(set(self.review))
        return result


def _nodes(solution):
    return solution.get('nodes', [])


def _role(solution, node):
    return solution.get('management', {}).get('nodes', {}).get(node['id'], {}).get('role') or node.get('architecture_role')


def _selected(solution, roles, zone=None):
    return [node for node in _nodes(solution) if _role(solution, node) in roles and (zone is None or node.get('zone') == zone)]


def _guests(solution, zone=None):
    from .catalog import is_vm
    return [node for node in _nodes(solution) if (zone is None or node.get('zone') == zone)
            and (is_vm(node.get('sku')) or node.get('requirement_kind') == 'vm_capacity'
                 or node.get('architecture_role') in ('app', 'database', 'messaging', 'service_host'))]


def _quantity(nodes):
    from .rule_automation import _quantity as count
    return count(nodes)


def _linked(solution, source, target, kinds=None):
    return any(edge.get('source') == source and edge.get('target') == target
               and (kinds is None or edge.get('kind') in kinds) for edge in solution.get('edges', []))


def _catalog(solution, node):
    from .catalog import items_for
    from .builder import TEMPLATES
    item = items_for(solution.get('pricebook')).get(node.get('sku'), {})
    if node.get('template_sku'):
        template = TEMPLATES.get(node['template_sku'], {}) if isinstance(TEMPLATES, dict) else next((i for i in TEMPLATES if i['sku'] == node['template_sku']), {})
        item = {**item, **template}
    return item


def _record(solution, node):
    ident = node.get('recovery_of') or node['id']
    return next((record for index, record in enumerate(solution.get('workloads', []))
                 if record.get('node_id', f'intake-{index + 1}') == ident), {})


def _chosen(c, key):
    """Resolve a proposed scope to actual saved graph entities, never new entities."""
    identifiers = c.get(key)
    by_id = {node['id']: node for node in _nodes(c.solution)}
    if identifiers is None:
        return []
    if not identifiers:
        c.missing.append(key)
    c.test(len(identifiers) == len(set(identifiers)), key + ': duplicate component IDs.')
    c.test(set(identifiers) <= by_id.keys(), key + ': a selected component is absent from the graph.')
    selected = [by_id[ident] for ident in sorted(set(identifiers)) if ident in by_id]
    c.entities.update(node['id'] for node in selected)
    return selected


def _vm_capacity(solution, node):
    record, item = _record(solution, node), _catalog(solution, node)
    cpu = record.get('vcpu') if record.get('vcpu') is not None else item.get('cpu')
    ram = record.get('ram_gib') if record.get('ram_gib') is not None else item.get('memory')
    if (type(cpu) not in (int, float) or not math.isfinite(cpu) or cpu <= 0
            or type(ram) not in (int, float) or not math.isfinite(ram) or ram <= 0):
        return None
    return cpu, ram


def _param(parameters, ident, key):
    value = parameters.get(key, next(item['default'] for item in PARAMETER_SCHEMAS[ident] if item['key'] == key))
    spec = next(item for item in PARAMETER_SCHEMAS[ident] if item['key'] == key)
    if (type(value) not in (int, float) or not math.isfinite(value) or not spec['minimum'] <= value <= spec['maximum']
            or spec['type'] == 'integer' and value % 1):
        raise ValueError(key + ' is outside its execution range.')
    return value


_CIDRS = (_field('target_network_cidrs', 'Target network CIDRs', 'string_list'),
          _field('connected_network_cidrs', 'Connected on-premises, partner and cloud CIDRs', 'string_list'))


@_register('NET-001', _CIDRS)
def network_overlap(rule, solution, parameters):
    c = Check(solution)
    target, connected = c.require(_CIDRS)
    if target is not None and connected is not None:
        if not target:
            c.missing.append('target_network_cidrs')
        try:
            a = [ipaddress.ip_network(value, strict=True) for value in target]
            b = [ipaddress.ip_network(value, strict=True) for value in connected]
        except ValueError as exc:
            raise ValueError('Provide canonical IPv4/IPv6 network CIDRs: ' + str(exc)) from exc
        for index, network in enumerate(a):
            for other in a[index + 1:] + b:
                if network.version == other.version and network.overlaps(other):
                    c.failures.append(str(network) + ' overlaps ' + str(other))
        c.rows.append({'target_networks': [str(item) for item in a], 'connected_networks': [str(item) for item in b]})
    return c.finish('Target CIDRs are compared with each other and all declared connected address spaces. An explicitly empty connected list means no connected networks.', 'IPv4/IPv6 network intersection = empty')


_PUBLIC = tuple(_field(key, label) for key, label in (
    ('published_service_public_ips', 'Primary published-service public IPs'), ('nat_public_ips', 'Primary NAT egress public IPs'),
    ('vpn_public_ips', 'Primary VPN endpoint public IPs'), ('dr_public_ips', 'Recovery public IPs'),
    ('allocated_public_ips', 'Allocated public IPs, all sites')))


@_register('NET-003', _PUBLIC, (_parameter('public_ip_spare', 'Spare public IPs', 'IPs', 2, 0, 10000, True),))
def public_addresses(rule, solution, parameters):
    c = Check(solution)
    values = c.require(_PUBLIC)
    if None not in values:
        if any(value % 1 for value in values):
            raise ValueError('Public IP counts must be whole numbers.')
        need = sum(values[:-1]) + _param(parameters, rule['id'], 'public_ip_spare')
        c.test(values[-1] >= need, 'Public IP allocation is below the calculated requirement.')
        c.rows.append({'required': need, 'available': values[-1], 'unit': 'IPs'})
    return c.finish('Public IP demand includes primary, recovery and explicit spares.', 'published + NAT + VPN + recovery + spare IPs')


_BANDWIDTH = tuple(_field(key, label) for key, label in (
    ('peak_concurrent_users', 'Peak concurrent users'), ('outbound_content_mbps', 'Peak outbound content Mbps'),
    ('inbound_upload_mbps', 'Peak inbound upload Mbps'), ('internet_commit_mbps', 'Internet committed Mbps'),
    ('internet_burst_mbps', 'Internet burst Mbps')))


@_register('NET-004', _BANDWIDTH, (_parameter('kbps_per_user', 'Estimated traffic per concurrent user', 'kbps/user', 200, 0, 1e7),))
def internet_bandwidth(rule, solution, parameters):
    c = Check(solution)
    users, outbound, inbound, commit, burst = c.require(_BANDWIDTH)
    if None not in (users, outbound, inbound, commit, burst):
        need = users * _param(parameters, rule['id'], 'kbps_per_user') / 1000 + outbound + inbound
        c.test(burst >= commit, 'Burst capacity cannot be below committed capacity.')
        c.test(burst >= need, 'Peak internet requirement exceeds configured burst capacity.')
        c.rows.append({'required_peak': need, 'committed': commit, 'burst': burst, 'uses_burst': need > commit, 'unit': 'Mbps', 'basis': 'planning traffic model'})
    return c.finish('Peak and committed internet capacity are compared separately; user traffic is an editable planning estimate.', 'users × kbps/user / 1000 + outbound Mbps + inbound Mbps')


_field('network_isolation_control', 'Planned east-west isolation', 'text', ('network_policy', 'firewall', 'both', 'none'))
_field('network_isolation_node_ids', 'Nodes covered by east-west policy', 'string_list')


@_register('NET-007', ('network_isolation_control', 'network_isolation_node_ids'), partial='Segment and policy coverage are checked; the actual firewall/NetworkPolicy rules require scoped security review.')
def network_zones(rule, solution, parameters):
    c = Check(solution)
    groups = {'web': {'dmz', 'load_balancer', 'ingress_load_balancer'}, 'application': {'app', 'service_host', 'messaging'},
              'database': {'database'}, 'management': {'control_plane', 'infra', 'management_host', 'bastion', 'monitoring', 'api_load_balancer'}, 'backup': {'backup'}}
    selected = []
    zones = {}
    for group, roles in groups.items():
        members = [node for node in _nodes(solution) if _role(solution, node) in roles]
        selected.extend(members)
        for node in members:
            segment = node.get('security_zone')
            c.entities.add(node['id'])
            if not segment:
                c.missing.append('security_zone:' + node['id'])
            else:
                zones.setdefault((node.get('zone'), segment), set()).add(group)
    if not selected:
        c.missing.append('segmented_workload_graph')
    for (site, segment), roles in zones.items():
        c.test(len(roles) <= 1, f'{site}/{segment} combines required separate tiers: ' + ', '.join(sorted(roles)))
        c.rows.append({'site': site, 'segment': segment, 'tiers': sorted(roles)})
    control = c.get('network_isolation_control')
    if control is not None:
        c.test(control != 'none', 'An east-west control is required between the declared tiers.')
    c.cover('network_isolation_node_ids', selected)
    c.external('east_west_policy_review')
    return c.finish('Web, application, database, management and backup tiers are checked by site. VLAN labels alone do not establish isolation.', 'each required tier has a separate segment and planned isolation coverage')


_LOGS = tuple(_field(key, label) for key, label in (
    ('log_events_per_second', 'Log events per second'), ('log_average_event_bytes', 'Average log event bytes'),
    ('log_hot_retention_days', 'Immediately accessible log retention days'), ('log_total_retention_days', 'Total log retention days'),
    ('log_hot_capacity_gb', 'Hot log capacity GB'), ('log_archive_capacity_gb', 'Archive log capacity GB'),
    ('compliance_log_retention_days', 'Required total log retention days')))
_field('pci_in_scope', 'PCI workload in scope', 'boolean')


@_register('SEC-009', (*_LOGS, 'pci_in_scope'), (_parameter('log_hot_days', 'Minimum hot log retention', 'days', 90, 1, 36500),))
def security_logs(rule, solution, parameters):
    c = Check(solution)
    eps, size, hot_days, total_days, hot, archive, obligation = c.require(_LOGS)
    pci = c.get('pci_in_scope')
    if None not in (eps, size, hot_days, total_days, hot, archive, obligation):
        daily = eps * size * 86400 / 1e9
        c.test(total_days >= hot_days, 'Total retention must include hot retention.')
        c.test(hot_days >= _param(parameters, rule['id'], 'log_hot_days'), 'Hot log retention is below the configured policy minimum.')
        c.test(total_days >= obligation, 'Total log retention is below the supplied retention obligation.')
        # 93/366 days conservatively cover three calendar months/a leap year.
        if pci is True:
            c.test(hot_days >= 93 and total_days >= 366, 'PCI planning minimum is three calendar months accessible and twelve months total (93/366-day conservative sizing).')
        c.test(hot >= daily * hot_days, 'Hot log storage is undersized.')
        archive_need = daily * max(0, total_days - hot_days)
        c.test(archive >= archive_need, 'Archive log storage is undersized.')
        c.rows.append({'daily_gb': daily, 'hot_required_gb': daily * hot_days, 'archive_required_gb': archive_need,
                       'hot_available_gb': hot, 'archive_available_gb': archive, 'reduction_ratio': 1})
    return c.finish('Raw event-volume retention sizing is checked without assumed compression. This is a design check, not a compliance certification.', 'GB/day = EPS × event bytes × 86400 / 10^9')


for key, label in [('edr_covered_node_ids', 'Planned EDR coverage node IDs'), ('vulnerability_scan_node_ids', 'Planned vulnerability scanning node IDs')]:
    _field(key, label, 'string_list')


@_register('SEC-010', ('edr_covered_node_ids', 'vulnerability_scan_node_ids'), partial='Planned asset coverage is checked; agent compatibility and deployment responsibility need a security reference.')
def endpoint_coverage(rule, solution, parameters):
    c = Check(solution)
    assets = {node['id']: node for node in _guests(solution) + _selected(solution, {'worker', 'management_host', 'control_plane', 'infra'})}
    if not assets:
        c.missing.append('managed_asset_inventory')
    for key in ('edr_covered_node_ids', 'vulnerability_scan_node_ids'):
        c.cover(key, list(assets.values()))
    c.rows.append({'asset_instances': _quantity(list(assets.values())), 'unit': 'VMs/nodes', 'basis': 'planned coverage, not deployed agents'})
    c.external('endpoint_agent_platform_compatibility')
    return c.finish('Every managed guest and platform node has explicit planned endpoint and vulnerability coverage. Agent support is reviewed independently.')


_STORAGE = (_field('storage_provisioned_gib', 'Provisioned logical storage GiB'), _field('storage_used_gib', 'Used logical storage GiB'),
            _field('storage_usable_gib', 'Target usable storage GiB'), _field('storage_raw_gib', 'Target raw storage GiB'),
            _field('storage_catalog_capacity_basis', 'Storage SKU capacity basis', 'text', ('usable_gib', 'usable_tb', 'raw_gib', 'raw_tb')),
            _field('storage_catalog_quantity', 'Storage catalog capacity quantity'),
            _field('storage_raw_to_usable_fraction', 'Raw-to-usable fraction', minimum=.000001, maximum=1),
            _field('storage_added_raid_overhead_pct', 'Additional RAID overhead applied percent', maximum=10000))


@_register('STO-004', _STORAGE)
def storage_units(rule, solution, parameters):
    c = Check(solution)
    provisioned, used, usable, raw, basis, quantity, fraction, overhead = c.require(_STORAGE)
    if None not in (provisioned, used, usable, raw, basis, quantity, fraction, overhead):
        normalized = quantity * (1e12 / 2 ** 30 if basis.endswith('_tb') else 1)
        expected = usable if basis.startswith('usable') else raw
        c.test(math.isclose(normalized, expected, rel_tol=1e-6, abs_tol=.001), 'Catalog quantity does not match the declared capacity basis.')
        c.test(used <= provisioned, 'Used logical capacity exceeds provisioned capacity.')
        c.test(usable <= raw * fraction + .001, 'Usable capacity exceeds raw capacity after the stated conversion.')
        if basis.startswith('usable'):
            c.test(overhead == 0, 'Usable-capacity SKUs must not receive an additional RAID overhead.')
        c.rows.append({'provisioned_gib': provisioned, 'used_gib': used, 'usable_gib': usable, 'raw_gib': raw,
                       'catalog_gib': normalized, 'catalog_basis': basis, 'thin_provisioning': provisioned > usable})
    return c.finish('Logical provisioned, used, usable and raw storage remain separate quantities. TB is decimal; GiB is binary.', '1 TB = 10^12 / 2^30 GiB; raw × usable fraction; no second RAID uplift on usable SKUs')


_RESERVES = tuple(_field(key, label) for key, label in (
    ('storage_base_gib', 'Storage base capacity GiB'), ('storage_growth_reserve_gib', 'Growth reserve GiB'),
    ('storage_free_space_reserve_gib', 'Free-space reserve GiB'), ('storage_resilience_reserve_gib', 'Resilience reserve GiB'),
    ('storage_planned_gib', 'Planned total storage GiB')))
_field('storage_applied_reserves', 'Applied reserve labels, one entry per uplift', 'string_list', ('growth', 'free_space', 'resilience'))


@_register('STO-006', (*_RESERVES, 'storage_applied_reserves'))
def storage_reserves(rule, solution, parameters):
    c = Check(solution)
    values = c.require(_RESERVES)
    labels = c.get('storage_applied_reserves')
    if None not in values and labels is not None:
        c.test(len(labels) == len(set(labels)), 'A storage reserve has been applied more than once.')
        for label, value in zip(('growth', 'free_space', 'resilience'), values[1:4]):
            c.test((label in labels) == (value > 0), label + ' reserve amount and applied label disagree.')
        need = sum(values[:-1])
        c.test(math.isclose(values[-1], need, abs_tol=.001), 'Planned capacity must equal the base plus the three labelled reserve lines.')
        c.rows.append({'base': values[0], 'growth': values[1], 'free_space': values[2], 'resilience': values[3],
                       'required': need, 'planned': values[-1], 'unit': 'GiB'})
    return c.finish('Storage growth, free space and resilience are each counted once.', 'base + growth + free-space + resilience = planned GiB')


_field('storage_reduction_ratio', 'Storage data reduction ratio', minimum=1)


@_register('STO-007', ('storage_reduction_ratio',), partial='Reduction above 1:1 requires a current scoped source-array measurement review.')
def storage_reduction(rule, solution, parameters):
    c = Check(solution)
    ratio = c.get('storage_reduction_ratio', optional=True)
    ratio = 1 if ratio is None else ratio
    c.inputs['effective_reduction_ratio'] = ratio
    c.inputs['basis'] = 'unmeasured_1_to_1' if ratio == 1 else 'proposed_measured_ratio'
    if ratio > 1:
        c.external('source_array_reduction_measurement')
    c.rows.append({'ratio': ratio, 'unit': 'logical/physical', 'unmeasured_savings': 0 if ratio == 1 else None})
    return c.finish('No storage reduction benefit is assumed without a scoped source-array measurement. Allocated/used capacity is not a compression ratio.')


_field('rpo_minutes', 'Recovery point objective minutes')
_field('rto_minutes', 'Recovery time objective minutes')
_field('replication_method', 'Planned replication method', 'text', ('synchronous', 'asynchronous', 'database_native', 'backup_copy'))
_field('replication_interval_minutes', 'Replication/copy interval minutes')
_field('replication_rtt_ms', 'Planned inter-site round-trip latency ms')
_field('replication_node_ids', 'Workloads covered by replication policy', 'string_list')


def _recovery_guests(solution):
    plan = solution.get('recovery_plan', {})
    return [node for node in _guests(solution, 'Primary')
            if plan.get(node['id'], {}).get('decision') != 'exclude']


@_register('DR-001', ('rpo_minutes', 'replication_method', 'replication_interval_minutes', 'replication_node_ids'), partial='Method and schedule are checked; product-specific RPO and latency capability require a scoped reference.')
def recovery_point(rule, solution, parameters):
    c = Check(solution)
    rpo, method, interval = c.require(('rpo_minutes', 'replication_method', 'replication_interval_minutes'))
    c.cover('replication_node_ids', _recovery_guests(solution))
    if None not in (rpo, method, interval):
        c.test(interval <= rpo, 'Replication/copy interval exceeds the recovery point objective.')
        if rpo == 0:
            c.test(method == 'synchronous' and interval == 0, 'Zero RPO requires synchronous replication.')
            c.get('replication_rtt_ms')
        elif rpo <= 15:
            c.test(method in ('synchronous', 'asynchronous', 'database_native'), 'Sub-15-minute RPO requires continuous/async or database-native replication.')
        elif method == 'backup_copy':
            c.test(rpo >= 1440, 'The baseline backup-copy recovery tier requires a daily or longer RPO.')
        c.rows.append({'rpo_minutes': rpo, 'method': method, 'interval_minutes': interval})
    c.external('selected_replication_product_rpo_capability')
    return c.finish('The replication method and schedule must cover every protected application workload. A vSAN-specific latency limit is never applied to Pure/Portworx or another target.')


_field('dr_operating_mode', 'Recovery operating mode', 'text', ('warm_standby', 'pilot_light', 'restore'))
_field('dr_orchestration_node_ids', 'Workloads covered by recovery orchestration', 'string_list')
_field('dr_preprovisioned_node_ids', 'Recovery workloads with preprovisioned capacity', 'string_list')


@_register('DR-002', ('rto_minutes', 'dr_operating_mode'), partial='Operating mode and capacity presence are checked; measured application restart time is reviewed separately.')
def recovery_time(rule, solution, parameters):
    c = Check(solution)
    rto, mode = c.require(('rto_minutes', 'dr_operating_mode'))
    primary = _recovery_guests(solution)
    if rto is not None and mode is not None:
        if rto <= 60:
            c.test(mode == 'warm_standby', 'RTO at or below one hour requires warm standby.')
            c.cover('dr_orchestration_node_ids', primary)
            c.cover('dr_preprovisioned_node_ids', primary)
        elif rto <= 1440:
            c.test(mode in ('warm_standby', 'pilot_light'), 'RTO at or below 24 hours requires warm standby or pilot light.')
            c.cover('replication_node_ids', primary)
        c.rows.append({'rto_minutes': rto, 'mode': mode})
    c.external('application_recovery_timing_validation')
    return c.finish('Recovery mode is checked against the requested RTO. Presence and planned coverage are not a successful recovery drill.')


_field('dr_protected_node_ids', 'Primary workloads protected by DR', 'string_list')


@_register('DR-004', ('dr_protected_node_ids',), (_parameter('dr_capacity_pct', 'Recovery workload capacity', '%', 100, 1, 100),),
           partial='Per-workload quantity and VM sizing are checked; reduced-capacity and nonproduction-reuse exceptions require a scoped owner decision.')
def recovery_capacity(rule, solution, parameters):
    c = Check(solution)
    protected = c.get('dr_protected_node_ids')
    fraction = _param(parameters, rule['id'], 'dr_capacity_pct') / 100
    nodes = {node['id']: node for node in _nodes(solution)}
    if protected is not None:
        primary_ids = {node['id'] for node in _guests(solution, 'Primary')}
        c.test(set(protected) <= primary_ids, 'DR scope must contain primary application workload IDs.')
        if primary_ids - set(protected):
            c.external('partial_dr_scope_owner_acceptance')
        for ident in sorted(set(protected) & primary_ids):
            source = nodes[ident]
            copies = [node for node in _guests(solution, 'Recovery') if node.get('recovery_of') == ident]
            required = math.ceil(source['quantity'] * fraction)
            available = _quantity(copies)
            c.entities.update([ident] + [node['id'] for node in copies])
            c.test(available >= required, ident + ': insufficient mapped recovery instances.')
            # A different target SKU must be explicitly sized, not treated as equivalent.
            for node in copies:
                if node.get('sku') != source.get('sku') or node.get('sku') == 'custom':
                    c.missing.append('recovery_size_mapping:' + node['id'])
            c.rows.append({'primary': ident, 'recovery_ids': [node['id'] for node in copies],
                           'required': required, 'available': available, 'unit': 'instances', 'capacity_percent': fraction * 100})
    if fraction < 1:
        c.external('reduced_dr_capacity_owner_acceptance')
    return c.finish('Each protected primary workload is matched to explicit recovery components. Nonproduction reuse is not counted automatically.', 'ceil(primary instances × recovery capacity %) per workload')


_DR_STORAGE = tuple(_field(key, label) for key, label in (
    ('dr_replicated_usable_gib', 'Replicated usable data GiB'), ('dr_test_clone_gib', 'Failover test clone capacity GiB'),
    ('dr_storage_available_gib', 'Available recovery usable storage GiB')))


@_register('DR-005', _DR_STORAGE, (_parameter('dr_journal_pct', 'Replication journal reserve', '%', 15, 0, 1000),))
def recovery_storage(rule, solution, parameters):
    c = Check(solution)
    data, clones, available = c.require(_DR_STORAGE)
    if None not in (data, clones, available):
        journal = data * _param(parameters, rule['id'], 'dr_journal_pct') / 100
        need = data + journal + clones
        c.test(available >= need, 'Recovery storage does not cover replicas, journals and test clones.')
        c.rows.append({'replicated': data, 'journal': journal, 'test_clones': clones, 'required': need, 'available': available, 'unit': 'GiB'})
    return c.finish('Recovery storage includes explicit journal and test-clone capacity.', 'replicated usable GiB × (1 + journal %) + test clones GiB')


_SEED = tuple(_field(key, label, minimum=minimum) for key, label, minimum in (
    ('dr_initial_seed_tb', 'Initial replication seed TB', 0), ('link_gbps', 'Replication WAN Gb/s', 0),
    ('dr_change_gb_per_hour', 'Continuous changed data GB/hour', 0), ('dr_catchup_window_hours', 'Permitted backlog catch-up hours', .001)))


@_register('DR-007', _SEED, (_parameter('usable_link_fraction', 'Usable replication link fraction', 'fraction', .7, .001, 1),
                           _parameter('max_seed_days', 'Maximum initial seed duration', 'days', 7, .001, 3650),
                           _parameter('max_wan_outage_hours', 'WAN outage backlog planning window', 'hours', 24, 0, 87600)))
def recovery_seed(rule, solution, parameters):
    c = Check(solution)
    seed, gbps, change, catchup = c.require(_SEED)
    if None not in (seed, gbps, change, catchup):
        capacity = gbps * _param(parameters, rule['id'], 'usable_link_fraction') * 3600 / 8
        spare = capacity - change
        outage = _param(parameters, rule['id'], 'max_wan_outage_hours')
        backlog = change * outage
        seed_hours = seed * 1000 / spare if spare > 0 else (0 if seed == 0 and change == 0 else None)
        catchup_hours = backlog / spare if spare > 0 else (0 if backlog == 0 and change == 0 else None)
        c.test(spare > 0 or seed == 0 and change == 0, 'WAN capacity has no headroom after continuous changes.')
        c.test(seed_hours is not None and seed_hours <= _param(parameters, rule['id'], 'max_seed_days') * 24, 'Initial seed exceeds the permitted window.')
        c.test(catchup_hours is not None and catchup_hours <= catchup, 'Outage backlog cannot clear within the permitted catch-up window.')
        c.rows.append({'wan_gb_per_hour': capacity, 'change_gb_per_hour': change, 'backlog_gb': backlog,
                       'initial_seed_hours': seed_hours, 'catchup_hours': catchup_hours, 'catchup_limit_hours': catchup})
    return c.finish('Seeding and outage catch-up account for the bandwidth continuously consumed by new changes.', 'available GB/hour = Gb/s × fraction × 3600 / 8 − continuous changes; transfer hours = payload GB / available')


_field('dr_network_mode', 'Recovery addressing', 'text', ('preserve_ip', 're_ip'))
_field('dr_partner_allowlist_actions', 'Planned partner allowlist update actions; empty if none', 'string_list')


@_register('DR-008', ('dr_network_mode', 'dr_public_ips', 'dr_partner_allowlist_actions'), partial='Recovery infrastructure and addressing are checked; firewall replication and partner failover procedures require review.')
def recovery_network(rule, solution, parameters):
    c = Check(solution)
    mode, public, actions = c.require(('dr_network_mode', 'dr_public_ips', 'dr_partner_allowlist_actions'))
    for role in ('internet', 'firewall', 'dns'):
        members = [node for node in _nodes(solution) if node.get('zone') == 'Recovery'
                   and (_role(solution, node) == role or node.get('architecture_role') == role)]
        c.entities.update(node['id'] for node in members)
        c.test(bool(members), 'Recovery ' + role + ' component is absent.')
    if public is not None:
        c.test(public >= 1, 'Recovery public IP allocation is required for the internet path.')
    if mode == 'preserve_ip':
        c.external('recovery_l2_extension_capability')
    c.external('recovery_firewall_dns_partner_runbook')
    c.rows.append({'addressing_mode': mode, 'recovery_public_ips': public, 'partner_actions': actions})
    return c.finish('Recovery includes a complete internet, firewall and DNS path plus an explicit addressing plan.')


_field('dr_recovery_order', 'Ordered recovery node IDs', 'string_list')
FACT_SCHEMA['dr_recovery_order']['ordered'] = True


@_register('DR-011', ('dr_recovery_order',))
def recovery_dependencies(rule, solution, parameters):
    c = Check(solution)
    order = c.get('dr_recovery_order')
    required_roles = {'identity', 'dns', 'kms', 'backup', 'management_host'}
    roles = {role: _selected(solution, {role}, 'Recovery') for role in required_roles}
    for role, members in roles.items():
        c.test(bool(members), 'Recovery dependency absent: ' + role)
    apps = _guests(solution, 'Recovery')
    if not apps:
        c.missing.append('recovery_workload_graph')
    if order is not None:
        ids = {node['id'] for node in _nodes(solution) if node.get('zone') == 'Recovery'}
        c.test(len(order) == len(set(order)) and set(order) <= ids, 'Recovery order contains duplicate or non-recovery IDs.')
        position = {ident: index for index, ident in enumerate(order)}
        deps = [node for members in roles.values() for node in members]
        for node in deps + apps:
            c.entities.add(node['id'])
            c.test(node['id'] in position, 'Recovery order omits ' + node['id'])
        if all(node['id'] in position for node in deps + apps) and deps and apps:
            c.test(max(position[node['id']] for node in deps) < min(position[node['id']] for node in apps), 'Identity, DNS, keys, backup and management must recover before applications.')
        c.rows.append({'order': order, 'dependencies': [node['id'] for node in deps], 'applications': [node['id'] for node in apps]})
    return c.finish('The saved recovery sequence restores foundational services before application workloads.')


_field('backup_covered_node_ids', 'Workloads and volumes covered by backup', 'string_list')
_field('backup_retention_days', 'Backup retention days')
_field('backup_inventory_complete', 'Backup inventory covers guest applications and persistent volumes', 'boolean')


@_register('BKP-001', ('backup_covered_node_ids', 'backup_retention_days', 'backup_inventory_complete'), partial='Planned graph coverage is checked; application-consistent backup policy requires scoped review.')
def backup_scope(rule, solution, parameters):
    c = Check(solution)
    complete, retention = c.require(('backup_inventory_complete', 'backup_retention_days'))
    if complete is False:
        c.missing.append('complete_backup_application_inventory')
    if retention is not None:
        c.test(retention > 0, 'Backup retention must be positive.')
    assets = {node['id']: node for node in _guests(solution) + _selected(solution, {'storage', 'persistent_volume'})}
    if not assets:
        c.missing.append('backup_workload_inventory')
    c.cover('backup_covered_node_ids', list(assets.values()))
    c.external('application_consistent_backup_policy')
    return c.finish('The planned backup scope covers all declared workloads and persistent volumes. Nonproduction is included unless an owned scope exception is recorded.')


_field('backup_frequency_minutes', 'Backup interval minutes')
_field('backup_rpo_minutes', 'Backup restore-point objective minutes')
_field('database_log_backup_interval_minutes', 'Database log backup interval minutes')
_field('database_log_backup_node_ids', 'Databases covered by log backup or replication', 'string_list')


@_register('BKP-002', ('rpo_minutes', 'backup_rpo_minutes', 'backup_frequency_minutes', 'backup_covered_node_ids'))
def backup_frequency(rule, solution, parameters):
    c = Check(solution)
    objective = 'backup_rpo_minutes' if 'backup_rpo_minutes' in solution.get('facts', {}) else 'rpo_minutes'
    rpo, frequency = c.require((objective, 'backup_frequency_minutes'))
    c.cover('backup_covered_node_ids', _guests(solution))
    databases = [node for node in _guests(solution) if node.get('architecture_role') == 'database']
    if None not in (rpo, frequency):
        c.test(frequency > 0, 'Backup frequency must be positive; zero cannot meet zero RPO.')
        c.test(frequency <= rpo, 'Backup interval exceeds the recovery point objective.')
        c.rows.append({'rpo_minutes': rpo, 'objective_field': objective, 'backup_interval_minutes': frequency})
    if databases:
        interval = c.get('database_log_backup_interval_minutes')
        c.cover('database_log_backup_node_ids', databases)
        if interval is not None and rpo is not None:
            c.test(0 < interval <= rpo, 'Database log backup interval must be positive and no longer than RPO.')
    complete = c.get('backup_inventory_complete')
    if complete is False:
        c.missing.append('complete_backup_application_inventory')
    return c.finish('Backup schedules are checked against the backup restore-point objective when specified, otherwise the service RPO. DR replication is validated independently by DR-001. Unknown guest application inventory cannot pass.')


_field('backup_license_metric', 'Backup catalog metric', 'text', ('front_end_tb', 'vm', 'socket', 'node', 'site'))
_field('backup_license_quantity', 'Backup licensed quantity')
_field('backup_largest_full_used_tb', 'Largest protected full backup used TB')
_field('backup_licensed_node_ids', 'Assets covered by the backup subscription', 'string_list')
_field('backup_subscription_node_ids', 'Backup subscription components in the BoM', 'string_list')


@_register('BKP-003', ('backup_license_metric', 'backup_license_quantity', 'backup_licensed_node_ids', 'backup_subscription_node_ids'), partial='BoM metric quantities are calculated; product entitlement and commercial rights require reference approval.')
def backup_metric(rule, solution, parameters):
    c = Check(solution)
    metric, available = c.require(('backup_license_metric', 'backup_license_quantity'))
    subscriptions = _chosen(c, 'backup_subscription_node_ids')
    # Explicit SKU metric mappings keep repository TB and an agent instance from
    # being counted as FET or a VM subscription merely because the family matches.
    fixed_metrics = {'NTT-BKP-CV-LIC-FET': 'front_end_tb', 'NTT-BKP-CV-LIC-VM': 'vm',
                     'NTT-BACKUP': 'front_end_tb', 'NTT-DPC-RUBRIK': 'site'}
    measured_units = []
    for subscription in subscriptions:
        item = _catalog(solution, subscription)
        code = item.get('sku')
        selected_metric = fixed_metrics.get(code)
        if selected_metric is None:
            c.missing.append('backup_subscription_catalog_metric:' + subscription['id'])
        elif metric is not None:
            c.test(selected_metric == metric, subscription['id'] + ': catalog backup metric differs from the declared metric.')
        measured_units.append({'id': subscription['id'], 'sku': code, 'metric': selected_metric,
                               'quantity': subscription['quantity'], 'site': subscription.get('zone')})
    purchased = _quantity(subscriptions)
    if subscriptions and available is not None:
        c.test(available == purchased, 'Declared backup quantity differs from saved BoM subscription quantities.')
    c.rows.append({'subscription_lines': measured_units, 'bom_quantity': purchased})
    guests = _guests(solution)
    hosts = _selected(solution, {'worker', 'management_host'})
    need = None
    if metric == 'front_end_tb':
        full = c.get('backup_largest_full_used_tb')
        need = math.ceil(full) if full is not None else None
        c.cover('backup_licensed_node_ids', guests)
    elif metric == 'vm':
        need = _quantity(guests)
        c.cover('backup_licensed_node_ids', guests)
    elif metric == 'node':
        need = _quantity(hosts)
        c.cover('backup_licensed_node_ids', hosts)
        if not hosts:
            c.missing.append('backup_licensed_host_inventory')
    elif metric == 'site':
        need = len({node.get('zone') for node in guests + hosts})
        c.cover('backup_licensed_node_ids', guests + hosts)
        for zone in {node.get('zone') for node in guests + hosts}:
            c.test(any(node.get('zone') == zone for node in subscriptions), str(zone) + ': no backup site subscription is mapped.')
    elif metric == 'socket':
        need = 0
        c.cover('backup_licensed_node_ids', hosts)
        if not hosts:
            c.missing.append('backup_licensed_host_inventory')
        for node in hosts:
            sockets = solution.get('management', {}).get('nodes', {}).get(node['id'], {}).get('host_profile', {}).get('sockets')
            if type(sockets) is not int or sockets < 1:
                c.missing.append('host_socket_count:' + node['id'])
            else:
                need += sockets * node['quantity']
    if need is not None and available is not None:
        c.test(available % 1 == 0 and purchased >= need, 'Saved backup BoM subscriptions are below the required whole metric units.')
        c.rows.append({'metric': metric, 'required': need, 'available': purchased, 'declared_quantity': available, 'repository_storage_excluded': True})
    c.external('backup_catalog_metric_entitlement')
    return c.finish('Backup licensing is sized by its selected metric. FET uses protected used data; Rubrik site licensing is not converted to Commvault FET.')


_field('backup_offsite_node_ids', 'Workloads with an offsite backup copy', 'string_list')
_field('backup_copy_regions', 'Planned offsite backup regions', 'string_list')
_field('allowed_data_regions', 'Permitted data-residency regions', 'string_list')
_field('backup_tier', 'Backup protection tier', 'text', ('tier1', 'tier2', 'tier3'))


@_register('BKP-005', ('backup_tier', 'backup_copy_regions', 'allowed_data_regions', 'backup_offsite_node_ids'), partial='Offsite scope and declared residency are checked; independent failure-domain placement requires review.')
def backup_offsite(rule, solution, parameters):
    c = Check(solution)
    tier, copies, allowed = c.require(('backup_tier', 'backup_copy_regions', 'allowed_data_regions'))
    if tier in ('tier1', 'tier2'):
        c.cover('backup_offsite_node_ids', _guests(solution))
        if copies is not None:
            c.test(bool(copies), 'Tier 1/2 requires an offsite copy location.')
        c.external('backup_independent_failure_domain')
    if copies is not None and allowed is not None:
        c.test(set(copies) <= set(allowed), 'An offsite copy is outside the declared permitted residency regions.')
        c.rows.append({'copy_regions': copies, 'allowed_regions': allowed, 'tier': tier})
    return c.finish('Offsite protection and residency are evaluated independently of application DR.')


_IMMUTABLE = (_field('backup_immutable_mode', 'Planned immutable retention mode', 'text', ('worm', 'none')),
              _field('backup_retained_data_tb', 'Retained backup data before immutable overhead TB'),
              _field('backup_immutable_capacity_tb', 'Immutable repository usable capacity TB'))


@_register('BKP-006', _IMMUTABLE, (_parameter('immutability_overhead_pct', 'Immutable retention overhead', '%', 20, 0, 1000),),
           partial='WORM selection and capacity are checked; lock/retention behaviour requires product and security evidence.')
def backup_immutability(rule, solution, parameters):
    c = Check(solution)
    mode, retained, available = c.require(_IMMUTABLE)
    if mode is not None:
        c.test(mode == 'worm', 'Immutable backups require a WORM retention mode.')
    if None not in (retained, available):
        need = retained * (1 + _param(parameters, rule['id'], 'immutability_overhead_pct') / 100)
        c.test(available >= need, 'Immutable storage is below retention plus overhead.')
        c.rows.append({'required': need, 'available': available, 'unit': 'TB'})
    c.external('immutable_retention_lock_capability')
    return c.finish('Immutable capacity is calculated once on the supplied retained-data requirement.', 'retained TB × (1 + immutable overhead %)')


_field('backup_archive_schedule', 'Long-term backup archive schedule', 'string_list', ('monthly', 'yearly'))
_field('backup_archive_restore_frequency', 'Expected archive restore frequency', 'text', ('rare', 'monthly', 'weekly', 'daily'))
_field('backup_archive_capacity_tb', 'Archive backup usable capacity TB')
_field('backup_archive_required_tb', 'Calculated retained archive backup TB')


@_register('BKP-007', ('backup_retention_days',), (_parameter('long_retention_days', 'Archive retention threshold', 'days', 90, 1, 36500),))
def backup_archive(rule, solution, parameters):
    c = Check(solution)
    days = c.get('backup_retention_days')
    if days is not None and days > _param(parameters, rule['id'], 'long_retention_days'):
        schedule, frequency, capacity, required = c.require(('backup_archive_schedule', 'backup_archive_restore_frequency', 'backup_archive_capacity_tb', 'backup_archive_required_tb'))
        if schedule is not None:
            c.test(bool(schedule), 'Long-term retention needs a monthly/yearly archive schedule.')
        if capacity is not None and required is not None:
            c.test(capacity >= required, 'Archive storage is below the retained archive requirement.')
        c.rows.append({'retention_days': days, 'archive_schedule': schedule, 'restore_frequency': frequency,
                       'archive_required_tb': required, 'archive_capacity_tb': capacity})
    return c.finish('Retention beyond the archive threshold includes a long-term schedule, restore frequency and capacity.')


_THROUGHPUT = tuple(_field(key, label, minimum=minimum) for key, label, minimum in (
    ('backup_job_gb', 'Largest backup job transfer GB', 0), ('backup_window_hours', 'Backup job window hours', .001),
    ('backup_parallel_jobs', 'Concurrent backup jobs sharing the bottleneck', 1), ('backup_engine_mbps', 'Backup engine MB/s', 0),
    ('backup_storage_mbps', 'Backup storage MB/s', 0), ('backup_network_mbps', 'Backup network MB/s', 0)))


@_register('BKP-009', _THROUGHPUT, partial='Window throughput is calculated; declared bottleneck rates require scoped performance validation.')
def backup_throughput(rule, solution, parameters):
    c = Check(solution)
    data, window, jobs, engine, storage, network = c.require(_THROUGHPUT)
    if None not in (data, window, jobs, engine, storage, network):
        c.test(jobs % 1 == 0, 'Concurrent backup jobs must be a whole count.')
        need = data * 1000 * jobs / (window * 3600)
        capacity = min(engine, storage, network)
        c.test(capacity >= need, 'The backup bottleneck cannot complete concurrent jobs within the window.')
        c.rows.append({'required_mbps': need, 'bottleneck_mbps': capacity, 'unit': 'MB/s',
                       'engine_mbps': engine, 'storage_mbps': storage, 'network_mbps': network})
    c.external('backup_throughput_measurement')
    return c.finish('The conservative model assumes every concurrent job is as large as the supplied largest transfer. MB/s is bytes per second; Rubrik does not require a Commvault MediaAgent.', 'largest job GB × 1000 × concurrency / window seconds <= min(engine, storage, network MB/s)')


_field('backup_restore_test_dates', 'Scheduled backup restore test dates (YYYY-MM-DD)', 'string_list')
_field('backup_restore_test_node_ids', 'Workloads included in restore-test service scope', 'string_list')
_field('backup_restore_test_year', 'Restore-test plan calendar year', minimum=2020, maximum=2100)


@_register('BKP-012', ('backup_restore_test_dates', 'backup_restore_test_node_ids', 'backup_restore_test_year'),
           (_parameter('restore_tests_per_year', 'Scheduled restore tests per year', 'tests/year', 4, 1, 366, True),),
           partial='Calendar and workload scope are checked; service ownership and completed restore evidence are separate.')
def backup_restore_schedule(rule, solution, parameters):
    from datetime import date
    c = Check(solution)
    dates, year = c.require(('backup_restore_test_dates', 'backup_restore_test_year'))
    c.cover('backup_restore_test_node_ids', _guests(solution))
    if dates is not None and year is not None:
        parsed = [date.fromisoformat(value) for value in dates]
        c.test(year % 1 == 0 and all(value.year == year for value in parsed), 'Every scheduled test must be in the declared plan year.')
        c.test(len(set(parsed)) >= _param(parameters, rule['id'], 'restore_tests_per_year'), 'Insufficient distinct restore tests are scheduled in the plan year.')
        c.rows.append({'plan_year': year, 'distinct_test_count': len(set(parsed)), 'dates': dates})
    c.external('backup_restore_service_responsibility')
    return c.finish('A named restore-test schedule covers the workload inventory. A schedule is not evidence that tests have passed.')


_CP = (_field('control_plane_config_node_ids', 'Control-plane nodes using this sizing policy', 'string_list'),
       _field('control_plane_vcpu_each', 'vCPU per control-plane node', minimum=1),
       _field('control_plane_ram_gib_each', 'RAM GiB per control-plane node', minimum=1),
       _field('control_plane_fsync_p99_ms', 'Control-plane disk fsync p99 ms'),
       _field('control_plane_storage_tier', 'Control-plane disk tier', 'text', ('performance', 'standard')))


@_register('OCP-003', _CP, partial='Control-plane sizing and declared disk performance are checked; measured fsync evidence remains a scoped validation.')
def control_plane_sizing(rule, solution, parameters):
    c = Check(solution)
    control_nodes = _selected(solution, {'control_plane'})
    c.cover(_CP[0], control_nodes)
    if not control_nodes:
        c.missing.append('control_plane_graph')
    cpu, ram, fsync, tier = c.require(_CP[1:])
    zones = sorted({node.get('zone') for node in _selected(solution, {'worker', 'control_plane'})})
    if not zones:
        c.missing.append('openshift_cluster_graph')
    for zone in zones:
        count = _quantity(_selected(solution, {'worker'}, zone))
        minimum = (4, 16) if count <= 24 else (8, 32) if count <= 120 else (16, 64) if count <= 252 else None
        if not minimum:
            c.missing.append('control_plane_sizing_above_252_workers:' + str(zone))
        elif cpu is not None and ram is not None:
            c.test(cpu >= minimum[0] and ram >= minimum[1], str(zone) + ': control-plane CPU/RAM is undersized.')
        c.rows.append({'zone': zone, 'worker_count': count, 'required_vcpu': minimum[0] if minimum else None,
                       'required_ram_gib': minimum[1] if minimum else None, 'configured_vcpu': cpu, 'configured_ram_gib': ram})
    if fsync is not None:
        c.test(fsync < 10, 'Control-plane disk fsync p99 must be below 10 ms.')
    if tier is not None:
        c.test(tier == 'performance', 'Control-plane disks require the performance tier.')
    c.external('control_plane_fsync_measurement')
    return c.finish('Per-site worker count determines each control-plane node minimum. The configured fsync value needs measurement evidence.')


_CONTAINER = tuple(_field(key, label, minimum=minimum) for key, label, minimum in (
    ('container_pod_cpu_request', 'Uniform pod CPU request vCPU', .001), ('container_pod_ram_request_gib', 'Uniform pod RAM request GiB', .001),
    ('container_pod_replicas', 'Replicas of this uniform pod profile', 0), ('container_node_count', 'Nodes in this container worker pool', 1),
    ('container_node_vcpu', 'vCPU per container node', .001), ('container_node_ram_gib', 'RAM GiB per container node', .001),
    ('container_daemonset_cpu_each', 'DaemonSet CPU request per node', 0), ('container_daemonset_ram_gib_each', 'DaemonSet RAM request GiB per node', 0),
    ('container_daemonset_pods_each', 'DaemonSet pods per node', 0)))
_field('container_uniform_profile_complete', 'All application pods use this declared request profile', 'boolean')
_field('container_pool_node_ids', 'Graph components forming this Kubernetes worker pool', 'string_list')


@_register('OCP-007', (*_CONTAINER, 'container_uniform_profile_complete', 'container_pool_node_ids'),
           (_parameter('ocp_reserved_cpu', 'System CPU reserve per node', 'vCPU', 1, 0, 1024),
            _parameter('ocp_reserved_ram_pct', 'System RAM reserve', '%', 10, 0, 99),
            _parameter('max_pods_per_node', 'Maximum pods per node', 'pods', 250, 1, 10000, True)))
def container_requests(rule, solution, parameters):
    if (solution.get('facts',{}).get('container_sizing_mode')=='existing_vms'
            and solution.get('workloads') and not solution.get('guest_clusters')):
        return Check(solution).finish('Existing container platforms remain in their imported VMs. Host/VM capacity is validated separately; no new pod-sizing scope is declared.')
    c = Check(solution)
    cpu, ram, replicas, nodes, node_cpu, node_ram, daemon_cpu, daemon_ram, daemon_pods = c.require(_CONTAINER)
    complete = c.get('container_uniform_profile_complete')
    pool = _chosen(c, 'container_pool_node_ids')
    explicit_workers = {ident for cluster in solution.get('guest_clusters', []) for ident in cluster.get('worker_ids', [])}
    control_ids = {ident for cluster in solution.get('guest_clusters', []) for ident in cluster.get('control_plane_ids', [])}
    pool_profiles = []
    for member in pool:
        role = _role(solution, member)
        if member['id'] in control_ids or not (member['id'] in explicit_workers or role in ('container_worker', 'kubernetes_guest')):
            c.missing.append('container_worker_pool_mapping:' + member['id'])
        profile = _vm_capacity(solution, member)
        if profile is None:
            c.missing.append('container_worker_sizing:' + member['id'])
        else:
            if node_cpu is not None and node_ram is not None:
                c.test(profile == (node_cpu, node_ram), member['id'] + ': declared container node size differs from its saved workload/catalog size.')
            pool_profiles.append({'id': member['id'], 'quantity': member['quantity'], 'vcpu': profile[0], 'ram_gib': profile[1]})
    actual_count = _quantity(pool)
    if pool and nodes is not None:
        c.test(nodes == actual_count, 'Declared container node count differs from saved worker pool quantities.')
    c.rows.append({'pool': pool_profiles, 'graph_worker_count': actual_count})
    if complete is False:
        c.missing.append('heterogeneous_pod_request_placement')
    if None not in (cpu, ram, replicas, nodes, node_cpu, node_ram, daemon_cpu, daemon_ram, daemon_pods):
        if any(value % 1 for value in (replicas, nodes, daemon_pods)):
            raise ValueError('Pod, replica and node quantities must be whole numbers.')
        available_cpu = max(0, node_cpu - _param(parameters, rule['id'], 'ocp_reserved_cpu') - daemon_cpu)
        available_ram = max(0, node_ram * (1 - _param(parameters, rule['id'], 'ocp_reserved_ram_pct') / 100) - daemon_ram)
        per_node = max(0, min(math.floor(available_cpu / cpu), math.floor(available_ram / ram),
                              _param(parameters, rule['id'], 'max_pods_per_node') - daemon_pods))
        required_nodes = math.ceil(replicas / per_node) + 1 if per_node else None
        c.test(required_nodes is not None and nodes >= required_nodes, 'Container nodes cannot place all requested replicas after one node loss.')
        c.rows.append({'pod_cpu_request': cpu, 'pod_ram_request_gib': ram, 'replicas': replicas, 'pods_per_node': per_node,
                       'required_nodes_including_n_plus_one': required_nodes, 'available_nodes': nodes,
                       'allocatable_cpu_each': available_cpu, 'allocatable_ram_gib_each': available_ram})
    return c.finish('Uniform pod requests are placed after system and DaemonSet reserves, with one spare node. Limits are not requests; heterogeneous profiles remain unresolved.', 'pods/node = min(floor(alloc CPU/request), floor(alloc RAM/request), pod limit − DaemonSets); ceil(replicas/pods per node)+1')


_field('pvc_storage_provider', 'Target persistent-volume provider', 'text', ('odf', 'portworx', 'nfs', 'cloud_csi'))
_field('pvc_access_modes', 'Required persistent-volume access modes', 'string_list', ('RWO', 'RWX', 'ROX'))
_field('pvc_storage_class', 'Target storage class', 'text')
_field('pvc_covered_node_ids', 'Applications/PVC nodes mapped to the storage class', 'string_list')
_field('pvc_inventory_complete', 'All persistent-volume workloads are included in the mapping', 'boolean')
_field('odf_storage_node_ids', 'Worker/storage nodes running ODF storage', 'string_list')


@_register('OCP-008', ('pvc_storage_provider', 'pvc_access_modes', 'pvc_storage_class', 'pvc_covered_node_ids', 'pvc_inventory_complete'),
           partial='Target storage topology and mappings are checked; CSI/access-mode support and subscription rights require references.')
def persistent_volumes(rule, solution, parameters):
    c = Check(solution)
    provider, modes, storage_class = c.require(('pvc_storage_provider', 'pvc_access_modes', 'pvc_storage_class'))
    mapped = _chosen(c, 'pvc_covered_node_ids')
    complete = c.get('pvc_inventory_complete')
    if complete is False:
        c.missing.append('complete_pvc_workload_inventory')
    c.cover('pvc_covered_node_ids', _selected(solution, {'persistent_volume'}))
    if modes is not None:
        c.test(bool(modes), 'At least one persistent-volume access mode is required.')
    if provider == 'odf':
        nodes = _chosen(c, 'odf_storage_node_ids')
        for member in nodes:
            c.test(_role(solution, member) in ('worker', 'storage_worker', 'odf_storage'), member['id'] + ': ODF storage must run on worker/storage nodes.')
        for zone in {member.get('zone') for member in mapped}:
            c.test(_quantity([member for member in nodes if member.get('zone') == zone]) >= 3, str(zone) + ': ODF requires at least three storage nodes.')
            c.test(bool(_selected(solution, {'odf'}, zone)), str(zone) + ': ODF storage service is absent.')
    if provider == 'portworx':
        nodes = _selected(solution, {'portworx'})
        c.test(bool(nodes), 'The Portworx provider has no component in the target graph.')
        for zone in {member.get('zone') for member in mapped}:
            c.test(any(member.get('zone') == zone for member in nodes), str(zone) + ': Portworx storage service is absent.')
        c.entities.update(node['id'] for node in nodes)
    c.external('target_csi_storage_class_capability')
    if provider in ('odf', 'portworx'):
        c.external('persistent_storage_subscription_entitlement')
    c.rows.append({'provider': provider, 'access_modes': modes, 'storage_class': storage_class})
    return c.finish('Persistent volumes map to the selected target storage provider. VMware CSI is never a target or an implied prerequisite.')


_field('registry_storage_kind', 'Internal registry storage', 'text', ('object', 'rwx_file', 'local_disk'))
_field('registry_storage_gib', 'Internal registry storage GiB')
_field('registry_product', 'Registry product', 'text', ('internal', 'quay'))
_field('registry_node_ids', 'Registry components in the target graph', 'string_list')
_field('registry_storage_node_ids', 'Storage allocations backing the registries', 'string_list')
_field('registry_storage_other_allocations_gib', 'Other consumers of selected registry backing storage GiB')


@_register('OCP-010', ('registry_storage_kind', 'registry_storage_gib', 'registry_product',
                     'registry_node_ids', 'registry_storage_node_ids', 'registry_storage_other_allocations_gib'),
           (_parameter('registry_minimum_gib', 'Registry planning capacity', 'GiB', 500, 1, 1e9),),
           partial='Registry backing capacity is checked; Quay subscription rights require a reference.')
def registry_storage(rule, solution, parameters):
    c = Check(solution)
    kind, capacity, product = c.require(('registry_storage_kind', 'registry_storage_gib', 'registry_product'))
    registries, storage = _chosen(c, 'registry_node_ids'), _chosen(c, 'registry_storage_node_ids')
    other = c.get('registry_storage_other_allocations_gib')
    storage_gib = 0
    storage_rows = []
    for registry in registries:
        if _role(solution, registry) not in ('registry', 'image_registry', 'mirror_registry'):
            c.missing.append('registry_component_mapping:' + registry['id'])
        c.test(any(_linked(solution, registry['id'], member['id']) or _linked(solution, member['id'], registry['id']) for member in storage),
               registry['id'] + ': no edge connects the registry to its storage allocation.')
    for member in storage:
        item = _catalog(solution, member)
        family, code = item.get('family'), item.get('sku')
        actual_kind = ('object' if family == 'storage_object' or code == 'NTT-OBJECT' else
                       'rwx_file' if family == 'storage_file' or code == 'NTT-FILE' else None)
        if actual_kind is None:
            c.missing.append('registry_storage_catalog_mapping:' + member['id'])
        elif kind is not None:
            c.test(actual_kind == kind, member['id'] + ': saved storage product differs from registry storage selection.')
        unit = item.get('unit', '').split('/')[0].strip().lower()
        factor = {'gib': 1, 'tb': 1e12 / 2 ** 30, 'tb planning scope': 1e12 / 2 ** 30}.get(unit)
        if factor is None:
            c.missing.append('registry_storage_capacity_unit:' + member['id'])
        else:
            storage_gib += member['quantity'] * factor
        storage_rows.append({'id': member['id'], 'sku': code, 'quantity': member['quantity'], 'unit': unit})
    if storage and capacity is not None and other is not None:
        c.test(storage_gib >= capacity + other, 'Registry allocation and other consumers exceed the selected storage BoM capacity.')
    c.rows.append({'registry_ids': [node['id'] for node in registries], 'storage_lines': storage_rows,
                   'bom_capacity_gib': storage_gib, 'other_consumers_gib': other})
    if kind is not None:
        c.test(kind in ('object', 'rwx_file'), 'Registry storage must use object storage or RWX file storage.')
    if capacity is not None:
        c.test(capacity >= _param(parameters, rule['id'], 'registry_minimum_gib') * max(1, _quantity(registries)), 'Registry storage is below its planning capacity.')
    if product == 'quay':
        databases = _selected(solution, {'registry_database'})
        c.test(bool(databases), 'Quay requires a dedicated registry database component.')
        c.entities.update(node['id'] for node in databases)
        c.external('quay_subscription_entitlement')
    c.rows.append({'storage_kind': kind, 'capacity_gib': capacity, 'product': product})
    return c.finish('Internal registry storage is sized explicitly. Quay database and subscription obligations remain visible.')


_PLATFORM_LOGS = tuple(_field(key, label, minimum=minimum) for key, label, minimum in (
    ('platform_logs_gib_per_day', 'Cluster platform log ingestion GiB/day', 0), ('platform_log_retention_days', 'Platform log retention days', 0),
    ('platform_log_replicas', 'Platform log storage copies', 1), ('platform_metrics_storage_gib', 'Platform metrics retained storage GiB', 0),
    ('platform_observability_storage_gib', 'Combined platform logs and metrics usable GiB', 0)))


@_register('OCP-011', _PLATFORM_LOGS)
def platform_logging(rule, solution, parameters):
    c = Check(solution)
    daily, days, copies, metrics, available = c.require(_PLATFORM_LOGS)
    if None not in (daily, days, copies, metrics, available):
        if copies % 1:
            raise ValueError('Platform log storage copies must be whole.')
        need = daily * days * copies + metrics
        c.test(available >= need, 'Platform observability storage is below retained logs plus metrics.')
        c.rows.append({'log_required_gib': daily * days * copies, 'metrics_required_gib': metrics,
                       'required_gib': need, 'available_gib': available})
    return c.finish('Platform log replicas and metrics retention are sized explicitly without an unlabelled reduction assumption.', 'daily GiB × retention days × copies + metrics GiB')


_field('mirror_release_image_gib', 'Mirrored release image storage GiB')
_field('mirror_operator_image_gib', 'Mirrored operator image storage GiB')
_field('mirror_available_gib', 'Available mirror registry storage GiB')
_field('disconnected_update_process', 'Disconnected update process reference', 'text')
_field('disconnected_update_effort_hours', 'Planned update effort hours per cycle')


@_register('OCP-013', ('mirror_release_image_gib', 'mirror_operator_image_gib', 'mirror_available_gib',
                     'disconnected_update_process', 'disconnected_update_effort_hours'),
           partial='Mirror presence, storage and planned update effort are checked; the disconnected update procedure needs owner review.')
def disconnected_cluster(rule, solution, parameters):
    c = Check(solution)
    releases, operators, available, process, effort = c.require(REQUIRED_FACTS[rule['id']])
    mirrors = [node for node in _nodes(solution) if _role(solution, node) == 'mirror_registry'
               or _catalog(solution, node).get('sku') == 'NTT-OCP-MIRROR']
    c.test(bool(mirrors), 'Disconnected target has no mirror registry component.')
    c.entities.update(node['id'] for node in mirrors)
    if None not in (releases, operators, available):
        c.test(available >= releases + operators, 'Mirror storage is below release plus operator images.')
        c.rows.append({'releases_gib': releases, 'operators_gib': operators, 'required_gib': releases + operators, 'available_gib': available})
    if effort is not None:
        c.test(effort > 0, 'Disconnected update effort must be planned.')
    c.external('disconnected_update_runbook_review')
    return c.finish('Disconnected operation includes a mirror registry, explicit image capacity and an update process.')


_field('ove_worker_execution', 'OVE worker execution layer', 'text', ('bare_metal', 'nested_virtual'))
_field('ove_worker_execution_node_ids', 'Workers covered by the execution-layer declaration', 'string_list')


@_register('OCV-001', ('ove_worker_execution', 'ove_worker_execution_node_ids'))
def virtualization_workers(rule, solution, parameters):
    c = Check(solution)
    layer = c.get('ove_worker_execution')
    workers = _selected(solution, {'worker'})
    if not workers:
        c.missing.append('ove_worker_graph')
    c.cover('ove_worker_execution_node_ids', workers)
    if layer is not None:
        c.test(layer == 'bare_metal', 'The OVE target requires bare-metal workers; production nested virtualization is excluded.')
    return c.finish('Every OVE worker is explicitly declared as bare metal. Guest Kubernetes clusters may still run inside OVE VMs.')


@_register('OCV-004', (), (_parameter('prod_host_failures_tolerated', 'Unavailable workers per pool', 'hosts', 1, 0, 16, True),))
def virtualization_memory(rule, solution, parameters):
    from . import management, placement
    c = Check(solution)
    meta = solution.get('management', {})
    mapping = meta.get('nodes', {})
    production = meta.get('production')
    if type(production) is not bool:
        c.missing.append('cluster_environment')
    pools = {}
    for node in _selected(solution, {'worker'}):
        entry = mapping[node['id']]
        pools.setdefault((node.get('zone'), entry.get('pool', 'Consolidated')), []).append(node)
    if not pools:
        c.missing.append('ove_worker_pool')
    covered = set()
    isolated = meta.get('dpc_options', {}).get('consolidate_clusters') is False
    all_nodes = {node['id']: node for node in _nodes(solution)}
    for (zone, label), members in sorted(pools.items()):
        profiles = [mapping[node['id']].get('host_profile') for node in members]
        if any(not profile for profile in profiles) or any(profile != profiles[0] for profile in profiles):
            c.missing.append('homogeneous_host_profile:' + str(zone) + ':' + label)
            continue
        selected, overhead_rows = [], []
        site_pools = sum(1 for site, _ in pools if site == zone)
        for workload in management._workloads(solution, zone):
            node = all_nodes[workload['id']]
            record = _record(solution, node)
            if not (not isolated and site_pools == 1 or str(record.get('cluster_label') or 'Unassigned') == label):
                continue
            covered.add(workload['id'])
            cpu, ram = workload.get('vcpu'), workload.get('memory_gib')
            # Imported explicit node mappings outrank a generic VM catalog flavour.
            if record:
                cpu = record.get('vcpu') if 'vcpu' in record else cpu
                ram = record.get('ram_gib') if 'ram_gib' in record else ram
            if cpu is None or ram is None:
                c.missing.append('workload_sizing:' + workload['id'])
                continue
            if type(cpu) not in (int, float) or type(ram) not in (int, float) or cpu <= 0 or ram <= 0:
                raise ValueError('VM CPU and memory must be positive numeric quantities.')
            effective = ram * 1.002 + (218 + 8 * cpu) / 1024
            selected.append({**workload, 'memory_gib': effective})
            overhead_rows.append({'id': workload['id'], 'guest_ram_gib': ram, 'vcpu': cpu,
                                  'effective_ram_gib': effective, 'quantity': workload['quantity']})
        plan = placement.assess(selected, _quantity(members),
                                failed_hosts=int(_param(parameters, rule['id'], 'prod_host_failures_tolerated')) if production else 0,
                                cpu_ratio=1, memory_ratio=1, production=production is not False, profile=profiles[0])
        if plan['status'] == 'violated':
            c.failures.append(str(zone) + '/' + label + ': overhead-adjusted workloads do not fit the configured placement.')
        elif plan['status'] == 'unknown':
            c.missing.extend('workload_sizing:' + ident for ident in plan['missing_sizing'])
        c.entities.update([node['id'] for node in members] + [row['id'] for row in overhead_rows])
        c.rows.append({'zone': zone, 'pool': label, 'workloads': overhead_rows, 'placement': plan,
                       'reserve_basis': 'host allocatable memory already excludes platform reserve'})
    for node in _guests(solution):
        if node['id'] not in covered:
            c.missing.append('workload_pool_mapping:' + node['id'])
    return c.finish('VM memory overhead is added before per-host placement. Allocatable host RAM already excludes platform reserve, which is not subtracted again.', 'per VM GiB = guest RAM × 1.002 + (218 + 8 × vCPU) / 1024')


_field('ove_secondary_network_type', 'OVE secondary-network implementation', 'text', ('nmstate_multus_localnet', 'none'))
_field('ove_secondary_network_worker_ids', 'Workers with secondary NIC and network configuration', 'string_list')
_field('ove_trunk_vlan_ids', 'VLAN IDs permitted on target switch trunks', 'string_list')
_field('ove_preserved_vlan_ids', 'Source workload VLAN IDs to retain', 'string_list')


@_register('OCV-008', ('ove_secondary_network_type', 'ove_secondary_network_worker_ids', 'ove_trunk_vlan_ids', 'ove_preserved_vlan_ids'),
           partial='Secondary-network worker coverage and VLAN membership are checked; NIC/switch capability and the L2 migration runbook require review.')
def virtualization_network(rule, solution, parameters):
    c = Check(solution)
    kind, trunks, preserved = c.require(('ove_secondary_network_type', 'ove_trunk_vlan_ids', 'ove_preserved_vlan_ids'))
    c.cover('ove_secondary_network_worker_ids', _selected(solution, {'worker'}))
    if kind is not None:
        c.test(kind == 'nmstate_multus_localnet', 'Retained L2/IP requires an explicit NMState/Multus localnet design.')
    if trunks is not None and preserved is not None:
        for value in trunks + preserved:
            if not value.isdigit() or not 1 <= int(value) <= 4094:
                raise ValueError('VLAN IDs must be integers from 1 to 4094.')
        c.test({int(value) for value in preserved} <= {int(value) for value in trunks}, 'A preserved workload VLAN is absent from target switch trunks.')
        c.rows.append({'preserved_vlan_ids': preserved, 'trunk_vlan_ids': trunks})
    c.external('secondary_nic_switch_and_l2_migration_review')
    return c.finish('L2 preservation includes a secondary-network design, every worker and the required VLAN trunks.')
