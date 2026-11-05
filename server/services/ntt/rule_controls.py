"""Graph-bound storage, connectivity and security design checks.

Entered component characteristics are design inputs, never catalogue prices or
vendor approvals. Every supplied quantity is reconciled to an actual graph node.
"""
from decimal import Decimal, ROUND_HALF_UP
import ipaddress
import math

REGISTRY, FACT_SCHEMA, PARAMETER_SCHEMAS, REQUIRED_FACTS, PARTIAL = {}, {}, {}, {}, {}
WORKLOAD_FIELDS = set()


def field(key, label, kind='number', *, values=None, minimum=0, maximum=1e12, scoped=True):
    spec = {'label': label, 'type': kind}
    if kind == 'number': spec.update(minimum=minimum, maximum=maximum)
    if values is not None: spec['values'] = values
    FACT_SCHEMA[key] = spec
    if scoped: WORKLOAD_FIELDS.add(key)
    return key


def parameter(key, label, default, unit, minimum=0, maximum=1e9):
    return {'key': key, 'label': label, 'type': 'number', 'default': default, 'unit': unit,
            'minimum': minimum, 'maximum': maximum, 'nullable': False}


def adapter(*ids, facts=(), parameters=(), partial=None):
    def decorate(fn):
        for ident in ids:
            REGISTRY[ident] = fn; REQUIRED_FACTS[ident] = list(facts)
            PARAMETER_SCHEMAS[ident] = list(parameters)
            PARTIAL[ident] = partial
        return fn
    return decorate


class Check:
    def __init__(self, solution):
        self.solution = solution
        self.nodes = {node['id']: node for node in solution.get('nodes', [])}
        self.rows, self.missing, self.failures, self.review = [], [], [], []
        self.inputs, self.entities = {}, set()

    def read(self, key, node=None, *, optional=False):
        ident = node['id'] if node else None
        scope = self.solution.get('workload_inputs', {}).get(ident, {}) if ident else self.solution.get('facts', {})
        path = 'workload_inputs:' + ident + ':' + key if ident else key
        value = scope.get(key)
        self.inputs[path] = value
        if ident: self.entities.add(ident)
        if value is None:
            if not optional: self.missing.append(path)
            return None
        spec = FACT_SCHEMA[key]; kind = spec['type']
        valid = (kind == 'number' and type(value) in (int, float) and math.isfinite(value) and spec['minimum'] <= value <= spec['maximum']
                 or kind == 'boolean' and type(value) is bool
                 or kind == 'text' and isinstance(value, str) and bool(value.strip())
                 or kind == 'string_list' and isinstance(value, list) and len(value) <= 10000
                 and all(isinstance(v, str) and v.strip() for v in value))
        if not valid or spec.get('values') and any(v not in spec['values'] for v in (value if isinstance(value, list) else [value])):
            raise ValueError(path + ' has an invalid typed value.')
        return value

    def refs(self, key, node=None, *, optional=False, allowed=None):
        value = self.read(key, node, optional=optional)
        if value is None: return None
        values = value if isinstance(value, list) else [value]
        if len(values) != len(set(values)): self.failures.append(key + ': duplicate graph IDs')
        result = []
        for ident in values:
            target = self.nodes.get(ident)
            if not target or allowed and not allowed(target):
                self.failures.append(key + ': invalid component ' + ident)
            else:
                result.append(target); self.entities.add(ident)
        return result

    def external(self, key, node=None):
        key += ':' + node['id'] if node else ''
        self.missing.append(key); self.review.append(key)

    def test(self, condition, message):
        if not condition: self.failures.append(message)

    def finish(self, finding, formula=None):
        from .rule_automation import _out
        return _out('violated' if self.failures else 'unknown' if self.missing else 'satisfied', finding,
                    inputs=self.inputs, missing=sorted(set(self.missing)), calculation={'checks': self.rows, 'failures': self.failures},
                    entity_ids=self.entities, formula=formula, reviewable_missing=sorted(set(self.review)))


def item(solution, node):
    from .catalog import items_for
    return items_for(solution.get('pricebook')).get(node['sku'], {})


def role(solution, node):
    return solution.get('management', {}).get('nodes', {}).get(node['id'], {}).get('role') or node.get('architecture_role')


def select(solution, *, roles=(), codes=(), ids=()):
    return [n for n in solution.get('nodes', []) if role(solution, n) in roles or n['sku'] in ids
            or any(item(solution, n).get('sku', '').startswith(prefix) for prefix in codes)]


def guests(solution):
    from .rule_automation import _vm_nodes
    return _vm_nodes(solution)


def records(solution):
    return {f'intake-{i+1}': record for i, record in enumerate(solution.get('workloads', []))}


def linked(solution, left, right, *, kind=None, either=False):
    return any(((e.get('source') == left and e.get('target') == right)
                or either and e.get('source') == right and e.get('target') == left)
               and (kind is None or e.get('kind') == kind) for e in solution.get('edges', []))


def quantity(nodes):
    return sum(n['quantity'] for n in nodes)


def active_sites(solution):
    return sorted({n.get('zone') for n in guests(solution) + select(solution, roles=('worker', 'management_host'))})


def storage(solution, node):
    entry = item(solution, node)
    return (entry.get('family') in ('storage_block', 'storage_file', 'storage_object', 'storage_array')
            or node['sku'] in ('block', 'file', 'object', 'dpc-pure')
            or entry.get('sku', '').startswith(('NTT-BLK-', 'NTT-FILE-', 'NTT-OBJ-')))


field('component_capacity_gib', 'Capacity per storage component (GiB)')


def storage_gib(c, node):
    entry = item(c.solution, node)
    if not storage(c.solution, node): c.failures.append('not_storage:' + node['id']); return None
    unit = entry.get('unit', '').lower().replace(' / month', '').replace('/month', '').strip()
    factor = 1 if unit == 'gib' else 1024 if unit == 'tib' else 1e9 / 2**30 if unit == 'gb' else 1e12 / 2**30 if unit in ('tb', 'tb planning scope') else None
    if factor is not None: return node['quantity'] * factor
    capacity = c.read('component_capacity_gib', node)
    c.external('storage_component_capacity_reference', node)
    return capacity * node['quantity'] if capacity is not None else None


_DISKS = tuple(field('disk_' + purpose + '_node_ids', purpose.upper() + ' disk components', 'string_list') for purpose in ('os', 'app', 'data', 'logs', 'temp'))
field('temp_backup_mode', 'Temporary disk backup policy', 'text', values=['excluded', 'protected'])
field('temp_replication_mode', 'Temporary disk replication policy', 'text', values=['excluded', 'replicated'])


@adapter('STO-001', parameters=(parameter('os_disk_linux_gib', 'Linux OS disk default', 50, 'GiB', 1), parameter('os_disk_windows_gib', 'Windows OS disk default', 100, 'GiB', 1)))
def disk_purpose(rule, solution, parameters):
    c = Check(solution); imported = records(solution); allocations = {}
    if not guests(solution): c.missing.append('workload_disk_inventory')
    for vm in guests(solution):
        record = imported.get(vm['id']) or imported.get(vm.get('recovery_of'), {})
        os = str(record.get('guest_os') or '').lower(); required = None
        if 'windows' in os: required = parameters.get('os_disk_windows_gib', 100)
        elif any(name in os for name in ('linux', 'rhel', 'ubuntu', 'centos', 'debian', 'suse')): required = parameters.get('os_disk_linux_gib', 50)
        else: c.missing.append('guest_os:' + vm['id'])
        total = 0; complete = True; rows = []
        for key in _DISKS:
            volumes = c.refs(key, vm, allowed=lambda n: storage(solution, n))
            if volumes is None: complete = False; continue
            purpose = key[5:-9]
            if purpose == 'os': c.test(bool(volumes), vm['id'] + ': OS disk is absent')
            for volume in volumes:
                c.test(linked(solution, vm['id'], volume['id'], either=True), vm['id'] + ': disk is not linked ' + volume['id'])
                prior = allocations.setdefault(volume['id'], (vm['id'], purpose))
                c.test(prior == (vm['id'], purpose), volume['id'] + ': disk is reused across distinct purposes/workloads')
                size = storage_gib(c, volume)
                if size is None: complete = False
                else: total += size
                if purpose == 'os' and size is not None and required is not None:
                    c.test(size >= required * vm['quantity'], vm['id'] + ': OS disk capacity is below the selected population default')
                if purpose == 'temp':
                    backup = c.read('temp_backup_mode', volume); replication = c.read('temp_replication_mode', volume)
                    if backup is not None: c.test(backup == 'excluded', volume['id'] + ': temporary disk must be excluded from backup')
                    if replication is not None: c.test(replication == 'excluded', volume['id'] + ': temporary disk must be excluded from replication')
                    c.test(not any(e.get('source') == volume['id'] and e.get('kind') in ('backup', 'replication') for e in solution.get('edges', [])), volume['id'] + ': temporary disk has a protection relationship')
                rows.append({'purpose': purpose, 'node': volume['id'], 'capacity_gib': size})
        allocated = record.get('disk_gib')
        if complete and allocated is not None: c.test(total >= allocated * vm['quantity'], vm['id'] + ': disk breakdown omits allocated capacity')
        c.rows.append({'node': vm['id'], 'os_default_gib_each': required, 'allocated_disk_gib_each': allocated, 'disks': rows, 'total_gib': total if complete else None})
    return c.finish('Each workload has explicitly linked disks by purpose. Empty app/data/log/temp lists mean no such disk; OS defaults are planning values, and temporary disks cannot be protected.', 'purchased disk GiB by purpose; OS minimum × actual VM count; total >= source allocated disks')


field('snapshot_volume_node_ids', 'Volumes protected by snapshots', 'string_list', scoped=False)
field('snapshot_reserve_node_id', 'Snapshot reserve storage component', 'text')
field('snapshot_max_age_hours', 'Maximum retained snapshot age hours')


@adapter('STO-008', facts=('snapshot_volume_node_ids',), parameters=(parameter('snapshot_reserve_pct', 'Snapshot reserve', 10, '%', 0, 1000), parameter('snapshot_max_hours', 'Maximum snapshot age', 72, 'hours', 1, 87600)))
def snapshots(rule, solution, parameters):
    c = Check(solution); volumes = c.refs('snapshot_volume_node_ids', allowed=lambda n: storage(solution, n)); used = set()
    if volumes == []: c.missing.append('snapshot_volume_node_ids')
    for volume in volumes or []:
        reserves = c.refs('snapshot_reserve_node_id', volume, allowed=lambda n: storage(solution, n))
        age = c.read('snapshot_max_age_hours', volume); base = storage_gib(c, volume)
        if age is not None: c.test(age <= parameters.get('snapshot_max_hours', 72), volume['id'] + ': snapshot age exceeds the policy')
        for reserve in reserves or []:
            c.test(reserve['id'] != volume['id'] and reserve['id'] not in used, 'Snapshot capacity must be additional and cannot be counted twice')
            used.add(reserve['id']); capacity = storage_gib(c, reserve)
            c.test(linked(solution, volume['id'], reserve['id'], either=True), volume['id'] + ': reserve is not linked')
            need = base * parameters.get('snapshot_reserve_pct', 10) / 100 if base is not None else None
            if need is not None and capacity is not None: c.test(capacity >= need, volume['id'] + ': snapshot reserve is undersized')
            c.rows.append({'node': volume['id'], 'reserve_node': reserve['id'], 'required_gib': need, 'purchased_gib': capacity, 'maximum_age_hours': age})
    return c.finish('Snapshots consume additional linked storage. This calculation does not satisfy backup coverage or restore policy.', 'protected GiB × reserve %; configured age <= policy maximum')


field('multiwriter_volume_node_ids', 'Shared multiwriter disk components', 'string_list', scoped=False)
field('storage_class_name', 'Target storage class', 'text')
field('storage_access_mode', 'Target access mode', 'text', values=['RWO', 'RWX', 'ROX'])
field('storage_encryption_mode', 'Storage encryption mode', 'text', values=['encrypted', 'unencrypted'])
field('encrypted_storage_node_ids', 'Storage requiring encryption', 'string_list', scoped=False)
field('storage_key_provider_node_id', 'Key provider component', 'text')


@adapter('STO-009', facts=('multiwriter_volume_node_ids',), partial='Shared storage topology is checked; clustered disk semantics need a storage-class/vendor capability review.')
def multiwriter(rule, solution, parameters):
    c = Check(solution); volumes = c.refs('multiwriter_volume_node_ids', allowed=lambda n: storage(solution, n))
    if volumes == []: c.missing.append('multiwriter_volume_node_ids')
    for volume in volumes or []:
        storage_class = c.read('storage_class_name', volume); mode = c.read('storage_access_mode', volume)
        users = [vm for vm in guests(solution) if linked(solution, vm['id'], volume['id'], either=True)]
        c.test(quantity(users) >= 2, volume['id'] + ': shared disk is not linked to at least two guest instances')
        if mode is not None: c.test(mode == 'RWX', volume['id'] + ': multiwriter disks require declared RWX access')
        c.external('clustered_multiwriter_storage_semantics', volume)
        c.rows.append({'node': volume['id'], 'storage_class': storage_class, 'access_mode': mode, 'guest_nodes': [n['id'] for n in users]})
    return c.finish('Every multiwriter disk has a named storage class, RWX access and multiple linked guests. RWX alone is not proof of Windows/Oracle clustered-disk semantics.')


def keys(solution): return select(solution, roles=('kms', 'hsm'), codes=('NTT-SEC-KMS', 'NTT-SEC-HSM'))


@adapter('STO-010', facts=('encrypted_storage_node_ids',), partial='Encryption and key-provider graph dependencies are checked; selected storage-class encryption requires vendor capability evidence.')
def encrypted_storage(rule, solution, parameters):
    c = Check(solution); volumes = c.refs('encrypted_storage_node_ids', allowed=lambda n: storage(solution, n))
    if volumes == []: c.missing.append('encrypted_storage_node_ids')
    selected = {n['id'] for n in keys(solution)}
    for volume in volumes or []:
        mode = c.read('storage_encryption_mode', volume); name = c.read('storage_class_name', volume)
        providers = c.refs('storage_key_provider_node_id', volume, allowed=lambda n: n['id'] in selected)
        if mode is not None: c.test(mode == 'encrypted', volume['id'] + ': storage is unencrypted')
        for provider in providers or []:
            c.test(provider['zone'] == volume['zone'], volume['id'] + ': key provider is outside its site')
            c.test(linked(solution, volume['id'], provider['id'], either=True), volume['id'] + ': key dependency is missing')
        c.external('storage_class_encryption_capability', volume)
        c.rows.append({'node': volume['id'], 'storage_class': name, 'mode': mode, 'key_provider_nodes': [n['id'] for n in providers or []]})
    return c.finish('Encrypted storage classes require an actual same-site linked key provider. A selected encryption label does not create a KMS entitlement.')


field('object_current_gib', 'Current object data GiB')
field('object_monthly_growth_gib', 'Monthly object growth GiB')
field('object_review_months', 'Months until next storage review', minimum=.01, maximum=120)
field('object_access_pattern', 'Object access pattern', 'text', values=['unknown', 'hot', 'mixed', 'cold'])
field('object_archive_after_days', 'Archive objects after days', minimum=1, maximum=36500)
field('object_cold_fraction_pct', 'Share eligible for archive percent', maximum=100)
field('object_archive_node_id', 'Linked archive storage component', 'text')


@adapter('STO-011', partial='Object forecast and priced archive split are calculated; access-frequency policy is an explicit customer input.')
def object_lifecycle(rule, solution, parameters):
    c = Check(solution); objects = select(solution, codes=('NTT-OBJ-STD',), ids=('object',))
    if not objects: c.missing.append('standard_object_storage_graph')
    book = {n['id']: item(solution, n) for n in solution.get('nodes', [])}
    for node in objects:
        current = c.read('object_current_gib', node); growth = c.read('object_monthly_growth_gib', node); months = c.read('object_review_months', node); pattern = c.read('object_access_pattern', node)
        need = current + growth * months if None not in (current, growth, months) else None
        available = storage_gib(c, node); archive_need = 0; delta = None
        if pattern in ('mixed', 'cold'):
            after = c.read('object_archive_after_days', node); fraction = c.read('object_cold_fraction_pct', node)
            archives = c.refs('object_archive_node_id', node, allowed=lambda n: item(solution, n).get('sku', '').startswith('NTT-OBJ-ARCH'))
            if need is not None and fraction is not None: archive_need = need * fraction / 100
            for archive in archives or []:
                c.test(linked(solution, node['id'], archive['id'], either=True) and node['zone'] == archive['zone'], node['id'] + ': archive scope is not linked in the same site')
                actual = storage_gib(c, archive)
                if actual is not None and need is not None: c.test(actual >= archive_need, archive['id'] + ': archive capacity is undersized')
                a, b = book[node['id']], book[archive['id']]
                # Compare the same forecasted GiB using actual unit conversions, not price memory.
                unit_a = available / node['quantity'] if available is not None and node['quantity'] else None
                unit_b = actual / archive['quantity'] if actual is not None and archive['quantity'] else None
                if None not in (a.get('price'), b.get('price'), unit_a, unit_b) and unit_a > 0 and unit_b > 0 and a.get('currency') == b.get('currency'):
                    delta = str(Decimal(str(archive_need * (b['price'] / unit_b - a['price'] / unit_a))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
                else: c.missing.append('catalog_archive_cost_delta:' + node['id'])
        if need is not None and available is not None: c.test(available >= need - archive_need, node['id'] + ': standard object capacity is below the hot forecast')
        c.rows.append({'node': node['id'], 'forecast_gib': need, 'hot_purchased_gib': available, 'archive_required_gib': archive_need,
                       'monthly_archive_delta': delta, 'currency': book[node['id']].get('currency'), 'access_pattern': pattern})
    return c.finish('Object capacity uses this component’s growth and review horizon. Known cold data needs a linked, priced archive option; unknown access frequency never invents archive savings.', 'current GiB + monthly growth × review months; archive delta uses pinned unit prices')


field('private_link_node_ids', 'Private connection components', 'string_list', scoped=False)
field('customer_router_reference', 'Customer-side router dependency', 'text')
field('carrier_name', 'Circuit carrier', 'text')
field('circuit_path_reference', 'Circuit physical path reference', 'text')
field('circuit_entry_point', 'Circuit building entry point', 'text')
field('bgp_local_asn', 'Local BGP ASN', minimum=1, maximum=4294967295)
field('bgp_peer_asn', 'Peer BGP ASN', minimum=1, maximum=4294967295)
field('bgp_peer_address', 'BGP peer IP address', 'text')


def connections(solution): return select(solution, codes=('NTT-NET-XCONN', 'NTT-NET-MPLS', 'NTT-NET-PRIVATE'), ids=('private-link',))


@adapter('NET-005', facts=('private_link_node_ids',), partial='Purchased private links and BGP configuration are checked; customer-side dependencies and T1 physical diversity require scoped review.')
def private_links(rule, solution, parameters):
    c = Check(solution); candidates = {n['id'] for n in connections(solution)}
    links = c.refs('private_link_node_ids', allowed=lambda n: n['id'] in candidates)
    tier = solution.get('facts', {}).get('criticality_tier')
    if tier not in ('T1', 'T2', 'T3', 'T4'): c.missing.append('criticality_tier')
    if links == []: c.missing.append('private_link_node_ids')
    for node in links or []:
        carrier = c.read('carrier_name', node); router = c.read('customer_router_reference', node)
        local = c.read('bgp_local_asn', node); peer = c.read('bgp_peer_asn', node); address = c.read('bgp_peer_address', node)
        for value in (local, peer):
            if value is not None and value % 1: raise ValueError('BGP ASNs must be whole numbers.')
        if address:
            try: ipaddress.ip_address(address)
            except ValueError: raise ValueError('BGP peer must be an IPv4/IPv6 address.')
        c.external('customer_router_carrier_exclusion_owner_due_date', node)
        c.rows.append({'node': node['id'], 'purchased_ports': node['quantity'], 'carrier': carrier, 'customer_router': router, 'local_asn': local, 'peer_asn': peer, 'peer_ip': address})
    if tier == 'T1':
        c.test(len(links or []) >= 2, 'T1 needs two individually identified circuits, not quantity two on one undifferentiated link')
        names = [c.read('carrier_name', n) for n in links or []]
        if all(names): c.test(len(set(names)) >= 2, 'T1 private links must use diverse carriers')
        c.external('carrier_path_and_entry_diversity')
    return c.finish('Each private connection is an actual purchased port with BGP and a named customer router/carrier dependency. T1 diversity is not inferred from quantity.')


field('resilient_link_node_ids', 'Links claimed for resilience', 'string_list', scoped=False)


@adapter('NET-013', facts=('resilient_link_node_ids',), partial='Distinct circuit/path/entry declarations are checked; independent paths require carrier confirmation.')
def diverse_links(rule, solution, parameters):
    c = Check(solution); links = c.refs('resilient_link_node_ids', allowed=lambda n: item(solution, n).get('category') == 'Network')
    if links is not None: c.test(len(links) >= 2, 'Resilience needs at least two identifiable network components')
    paths, entries = [], []
    for node in links or []:
        paths.append(c.read('circuit_path_reference', node)); entries.append(c.read('circuit_entry_point', node)); c.read('carrier_name', node)
        c.rows.append({'node': node['id'], 'quantity': node['quantity'], 'path': paths[-1], 'entry': entries[-1]})
    if paths and all(paths): c.test(len(set(paths)) == len(paths), 'Resilient links share a declared physical path')
    if entries and all(entries): c.test(len(set(entries)) == len(entries), 'Resilient links share an entry point')
    c.external('carrier_path_and_entry_diversity')
    return c.finish('Two purchased links are checked as separate physical circuits and entry points; carrier evidence remains mandatory.')


field('vpn_gateway_node_ids', 'Site VPN gateway/firewall components', 'string_list', scoped=False)
field('vpn_required_mbps', 'Required IPsec throughput Mbps')
field('vpn_ipsec_mbps_each', 'IPsec throughput per chosen appliance Mbps')
field('vpn_customer_endpoint_ip', 'Customer VPN endpoint IP', 'text')
field('vpn_customer_device', 'Customer VPN endpoint device', 'text')
field('security_failure_units', 'Unavailable appliances under the agreed failure condition', maximum=100)
field('firewall_required_mbps', 'Required inspected traffic Mbps')
field('firewall_threat_mbps_each', 'All-features threat-prevention Mbps per appliance')
field('security_load_sharing', 'Security appliance forwarding mode', 'text', values=['active_passive', 'active_active'])


def firewalls(solution): return select(solution, roles=('firewall',), codes=('NTT-SEC-FW-VIRT-', 'NTT-SEC-FW-PHY-', 'NTT-SEC-FW-SHARED'), ids=('firewall', 'dpc-palo'))


def appliance_count(c, node):
    unit = item(c.solution, node).get('unit', '').lower().replace(' / month', '').strip()
    if unit == 'ha pair': return node['quantity'] * 2
    if unit in ('appliance', 'virtual appliance', 'physical appliance', 'firewall', 'device'): return node['quantity']
    c.missing.append('underlying_appliance_unit_mapping:' + node['id'])
    return None


def security_capacity(c, node, demand_key, throughput_key, headroom):
    demand = c.read(demand_key, node); throughput = c.read(throughput_key, node)
    failed = c.read('security_failure_units', node); mode = c.read('security_load_sharing', node)
    if failed is not None and failed % 1: raise ValueError('Failed appliance count must be whole.')
    appliances = appliance_count(c, node)
    surviving = max(0, appliances - failed) if failed is not None and appliances is not None else None
    units = min(1, surviving) if mode == 'active_passive' and surviving is not None else surviving if mode == 'active_active' else None
    capacity = throughput * units if throughput is not None and units is not None else None
    required = demand * (1 + headroom / 100) if demand is not None else None
    if required is not None and capacity is not None: c.test(capacity >= required and units > 0, node['id'] + ': surviving appliances do not meet throughput with headroom')
    c.rows.append({'node': node['id'], 'purchased_catalog_units': node['quantity'], 'purchased_appliances': appliances, 'failed_appliances': failed, 'surviving_forwarding_units': units,
                   'required_mbps': required, 'available_mbps': capacity, 'headroom_percent': headroom, 'forwarding_mode': mode})


@adapter('NET-006', facts=('vpn_gateway_node_ids',), partial='IPsec demand is checked against actual surviving appliance quantities; model-specific IPsec performance requires a vendor reference.')
def vpn_capacity(rule, solution, parameters):
    c = Check(solution); allowed = {n['id'] for n in firewalls(solution) + select(solution, roles=('vpn',), codes=('NTT-NET-VPN',))}
    gateways = c.refs('vpn_gateway_node_ids', allowed=lambda n: n['id'] in allowed)
    if gateways == []: c.missing.append('vpn_gateway_node_ids')
    for node in gateways or []:
        address = c.read('vpn_customer_endpoint_ip', node); c.read('vpn_customer_device', node)
        if address:
            try: ipaddress.ip_address(address)
            except ValueError: raise ValueError('Customer VPN endpoint must be an IPv4/IPv6 address.')
        security_capacity(c, node, 'vpn_required_mbps', 'vpn_ipsec_mbps_each', 0)
        c.external('vpn_model_ipsec_performance', node)
    return c.finish('IPsec throughput is separate from raw firewall/threat-prevention throughput. Actual appliance quantities and the declared failure condition bound the calculation.')


@adapter('SEC-003', parameters=(parameter('firewall_throughput_headroom_pct', 'Inspected throughput headroom', 30, '%', 0, 1000),), partial='All-features throughput is checked with surviving appliance quantities; vendor benchmark applicability and IPsec performance require separate references.')
def firewall_capacity(rule, solution, parameters):
    c = Check(solution); selected = firewalls(solution)
    if not selected: c.missing.append('firewall_graph')
    for node in selected:
        security_capacity(c, node, 'firewall_required_mbps', 'firewall_threat_mbps_each', parameters.get('firewall_throughput_headroom_pct', 30))
        c.external('firewall_all_features_throughput_reference', node)
        vpn = solution.get('facts', {}).get('site_vpn_required')
        if vpn is None: c.missing.append('site_vpn_required')
        elif vpn is True:
            security_capacity(c, node, 'vpn_required_mbps', 'vpn_ipsec_mbps_each', 0)
            c.external('vpn_model_ipsec_performance', node)
    return c.finish('Threat-prevention throughput includes all enabled features and explicit headroom. Active/passive pairs provide one forwarding unit, not double capacity.', 'required inspected Mbps × (1+headroom); surviving units from graph quantity and forwarding mode')


field('firewall_vendor_requirement', 'Required firewall vendor, or any', 'text', scoped=False)
field('firewall_policy_control', 'Who controls firewall policy', 'text', values=['ntt', 'customer'], scoped=False)
field('firewall_regulatory_dedicated', 'Regulator requires dedicated firewall', 'boolean', scoped=False)
field('shared_firewall_tier_mbps', 'Shared firewall tier capacity Mbps')


@adapter('SEC-002', facts=('firewall_vendor_requirement', 'firewall_policy_control', 'firewall_regulatory_dedicated'), partial='Dedicated-selection triggers are checked against actual firewall tenancy; shared-tier capability requires catalog evidence.')
def firewall_tenancy(rule, solution, parameters):
    c = Check(solution); vendor = c.read('firewall_vendor_requirement'); owner = c.read('firewall_policy_control'); regulator = c.read('firewall_regulatory_dedicated')
    selected = firewalls(solution)
    if not selected: c.missing.append('firewall_graph')
    for node in selected:
        tier = c.read('shared_firewall_tier_mbps', node); demand = c.read('firewall_required_mbps', node)
        dedicated = bool(vendor and vendor.lower() != 'any' or owner == 'customer' or regulator is True or tier is not None and demand is not None and demand > tier)
        chosen = node.get('placement', solution.get('mode'))
        if dedicated: c.test(chosen == 'dedicated', node['id'] + ': a dedicated-selection trigger is present')
        actual_vendor = 'Palo Alto' if node['sku'] == 'dpc-palo' else item(solution, node).get('attributes', {}).get('vendor')
        if vendor and vendor.lower() != 'any':
            if not actual_vendor: c.missing.append('catalog_firewall_vendor:' + node['id'])
            else: c.test(vendor.casefold().strip() == str(actual_vendor).casefold().strip(), node['id'] + ': selected firewall vendor differs from the mandate')
        c.external('shared_firewall_catalog_tier', node)
        c.rows.append({'node': node['id'], 'required_vendor': vendor, 'catalog_vendor': actual_vendor, 'dedicated_required': dedicated, 'selected_tenancy': chosen, 'shared_tier_mbps': tier})
    return c.finish('Vendor mandate, customer policy control, regulation or excess traffic require dedicated firewall placement; shared-tier limits must come from the catalog.')


field('guaranteed_link_node_ids', 'Links whose committed capacity is checked', 'string_list', scoped=False)
field('link_committed_mbps_each', 'Contracted Mbps per circuit')
field('link_required_mbps', 'Required sustained traffic Mbps')
field('link_failed_units', 'Unavailable circuits under the agreed failure condition', maximum=100)


@adapter('NET-011', facts=('guaranteed_link_node_ids',), partial='Surviving committed capacity uses graph quantities; the contracted bandwidth guarantee requires a scoped commercial reference.')
def committed_bandwidth(rule, solution, parameters):
    c = Check(solution); nodes = c.refs('guaranteed_link_node_ids', allowed=lambda n: item(solution, n).get('category') == 'Network')
    if nodes == []: c.missing.append('guaranteed_link_node_ids')
    for node in nodes or []:
        rate = c.read('link_committed_mbps_each', node); need = c.read('link_required_mbps', node); failed = c.read('link_failed_units', node)
        if failed is not None and failed % 1: raise ValueError('Unavailable circuits must be whole numbers.')
        unit = item(solution, node).get('unit', '').lower().replace(' / month', '').strip()
        circuits = node['quantity'] if unit in ('port', 'circuit', 'link') else None
        if circuits is None: c.missing.append('physical_circuit_unit_mapping:' + node['id'])
        available = rate * max(0, circuits - failed) if None not in (rate, failed, circuits) else None
        if available is not None and need is not None: c.test(available >= need, node['id'] + ': committed capacity after failure is insufficient')
        c.external('contracted_bandwidth_guarantee', node)
        c.rows.append({'node': node['id'], 'purchased_catalog_units': node['quantity'], 'purchased_circuits': circuits, 'failed_units': failed, 'required_mbps': need, 'surviving_committed_mbps': available})
    return c.finish('Committed bandwidth is multiplied only by actual surviving purchased circuits. vNIC speed and burst rates never count as a guarantee.')


field('app_database_rtt_ms', 'Measured/planned RTT for this cross-site app-to-DB relationship ms')


@adapter('NET-012', parameters=(parameter('app_db_max_rtt_ms', 'Application/database RTT threshold', 2, 'ms', .001, 100000),), partial='Cross-site graph edges are checked against the RTT threshold; latency measurement and application tolerance require scoped evidence.')
def database_latency(rule, solution, parameters):
    c = Check(solution); pairs = []
    for edge in solution.get('edges', []):
        left, right = c.nodes.get(edge.get('source')), c.nodes.get(edge.get('target'))
        if left and right and left.get('architecture_role') in ('app', 'service_host') and right.get('architecture_role') == 'database' and left['zone'] != right['zone']:
            pairs.append((left, right))
    if not pairs:
        if solution.get('facts', {}).get('cross_site_app_database') is True: c.missing.append('cross_site_app_database_edges')
        else: return {'status': 'not_applicable', 'finding': 'No cross-site application-to-database dependency is present.', 'missing': [], 'calculation': {'checks': []}, 'reviewable_missing': [], 'trace': {'inputs': {}, 'parameters': {}, 'entity_ids': [], 'formula': None}}
    for app, db in pairs:
        rtt = c.read('app_database_rtt_ms', app)
        # One app with several destinations cannot be certified by one unscoped latency figure.
        if sum(a['id'] == app['id'] for a, _ in pairs) > 1: c.missing.append('per_edge_latency_measurement:' + app['id'])
        if rtt is not None and rtt > parameters.get('app_db_max_rtt_ms', 2): c.external('application_tolerance_above_rtt_threshold', app)
        c.external('app_database_latency_measurement', app)
        c.rows.append({'node': app['id'], 'database_node': db['id'], 'rtt_ms': rtt, 'threshold_ms': parameters.get('app_db_max_rtt_ms', 2)})
    return c.finish('Cross-site application/database relationships are flagged individually. An above-threshold path requires explicit application tolerance evidence.')


field('metered_transfer_node_ids', 'Purchased metered transfer components', 'string_list', scoped=False)
field('monthly_transfer_gb', 'Forecast monthly data transfer GB')
field('transfer_source_node_ids', 'Sources charged to this transfer line', 'string_list')
field('transfer_destination_node_ids', 'Destinations charged to this transfer line', 'string_list')


@adapter('NET-014', facts=('metered_transfer_node_ids',))
def metered_transfer(rule, solution, parameters):
    c = Check(solution); nodes = c.refs('metered_transfer_node_ids', allowed=lambda n: item(solution, n).get('sku', '').startswith('NTT-NET-EGRESS'))
    if nodes == []: c.missing.append('metered_transfer_node_ids')
    for node in nodes or []:
        need = c.read('monthly_transfer_gb', node); sources = c.refs('transfer_source_node_ids', node); targets = c.refs('transfer_destination_node_ids', node)
        if sources == [] or targets == []: c.missing.append('metered_transfer_flow:' + node['id'])
        entry = item(solution, node); unit = entry.get('unit', '').lower().replace(' / month', '').strip()
        if unit not in ('gb', 'gb/month'): c.missing.append('catalog_transfer_unit:' + node['id'])
        elif need is not None: c.test(node['quantity'] >= math.ceil(need), node['id'] + ': purchased transfer allowance is below forecast GB')
        if entry.get('price') is None: c.missing.append('catalog_transfer_price:' + node['id'])
        for source in sources or []:
            c.test(linked(solution, source['id'], node['id'], either=True), source['id'] + ': transfer metering relationship is absent')
        for target in targets or []:
            c.test(linked(solution, node['id'], target['id'], either=True), target['id'] + ': transfer destination relationship is absent')
        c.rows.append({'node': node['id'], 'forecast_gb': need, 'purchased_gb': node['quantity'], 'unit': unit, 'sources': [n['id'] for n in sources or []], 'destinations': [n['id'] for n in targets or []]})
    return c.finish('Metered transfers have actual purchased, priced GB lines and identified sources/destinations. No transfer is treated as free by default.')


field('public_web_node_ids', 'Internet-facing HTTP(S) application components', 'string_list', scoped=False)
field('endpoint_waf_node_id', 'WAF component for this endpoint', 'text')
field('endpoint_certificate_node_id', 'Certificate service/line for this endpoint', 'text')
field('endpoint_ddos_node_id', 'DDoS service for this endpoint', 'text')


@adapter('SEC-004', facts=('public_web_node_ids',), partial='WAF/certificate paths are checked; service coverage and bot-protection choices require endpoint-specific security review.')
def web_firewall(rule, solution, parameters):
    c = Check(solution); apps = c.refs('public_web_node_ids', allowed=lambda n: n in guests(solution))
    if apps == []: c.missing.append('public_web_node_ids')
    for app in apps or []:
        wafs = c.refs('endpoint_waf_node_id', app, allowed=lambda n: item(solution, n).get('sku', '').startswith('NTT-SEC-WAF'))
        certs = c.refs('endpoint_certificate_node_id', app, allowed=lambda n: role(solution, n) == 'certificates' or item(solution, n).get('sku', '').startswith('NTT-SEC-CERT'))
        for waf in wafs or []:
            c.test(waf['zone'] == app['zone'] and linked(solution, waf['id'], app['id'], either=True), app['id'] + ': WAF protection relationship/site is absent')
            for cert in certs or []: c.test(linked(solution, cert['id'], waf['id'], either=True), waf['id'] + ': certificate dependency is absent')
        c.external('web_endpoint_waf_coverage_and_bot_choice', app)
        c.rows.append({'node': app['id'], 'waf_nodes': [n['id'] for n in wafs or []], 'certificate_nodes': [n['id'] for n in certs or []]})
    return c.finish('Public sensitive HTTP(S) endpoints use an actual same-site WAF and linked certificate service. A network firewall alone is insufficient.')


@adapter('SEC-005', facts=('public_web_node_ids',), partial='DDoS service dependencies are checked; actual protected IP/prefix scope requires provider evidence.')
def ddos(rule, solution, parameters):
    c = Check(solution); apps = c.refs('public_web_node_ids', allowed=lambda n: n in guests(solution))
    if apps == []: c.missing.append('public_web_node_ids')
    for app in apps or []:
        services = c.refs('endpoint_ddos_node_id', app, allowed=lambda n: item(solution, n).get('sku', '').startswith('NTT-SEC-DDOS'))
        for service in services or []: c.test(linked(solution, service['id'], app['id'], either=True), app['id'] + ': DDoS service is not linked')
        c.external('ddos_protected_prefix_and_capacity', app)
        c.rows.append({'node': app['id'], 'ddos_nodes': [n['id'] for n in services or []]})
    return c.finish('Each critical public endpoint has a linked DDoS service. A firewall, WAF or generic internet line is not substituted for it.')


field('identity_deployment', 'Directory service deployment', 'text', values=['customer_ad', 'target_domain_controllers'], scoped=False)
field('identity_customer_ad_reference', 'Customer AD service dependency', 'text', scoped=False)
field('identity_private_link_node_ids', 'Private links to customer AD', 'string_list', scoped=False)
field('identity_role', 'Guest directory role', 'text', values=['domain_controller', 'application'])
field('identity_host_node_id', 'Domain-controller target host', 'text')


@adapter('SEC-007', facts=('identity_deployment',), partial='Directory quantities/private dependencies are checked; AD extension responsibility and domain-controller fault-domain plans require scoped review.')
def identity(rule, solution, parameters):
    c = Check(solution); mode = c.read('identity_deployment')
    if mode == 'customer_ad':
        reference = c.read('identity_customer_ad_reference'); allowed = {n['id'] for n in connections(solution)}
        links = c.refs('identity_private_link_node_ids', allowed=lambda n: n['id'] in allowed)
        if links == []: c.missing.append('identity_private_link_node_ids')
        c.external('customer_ad_dependency_raci'); c.rows.append({'mode': mode, 'customer_ad': reference, 'links': [n['id'] for n in links or []]})
    elif mode == 'target_domain_controllers':
        declared = [n for n in guests(solution) if solution.get('workload_inputs', {}).get(n['id'], {}).get('identity_role') == 'domain_controller']
        imported = records(solution)
        for site in active_sites(solution):
            nodes = [n for n in declared if n['zone'] == site]; c.test(quantity(nodes) >= 2, site + ': fewer than two domain controllers')
            mapped = []
            for node in nodes:
                if node['quantity'] != 1: c.missing.append('domain_controller_individual_placement:' + node['id'])
                record = imported.get(node['id']) or imported.get(node.get('recovery_of'), {})
                if 'windows' not in str(record.get('guest_os') or '').lower(): c.missing.append('domain_controller_windows_image:' + node['id'])
                hosts = c.refs('identity_host_node_id', node, allowed=lambda n: role(solution, n) == 'worker' and n['zone'] == site)
                for host in hosts or []:
                    c.test(linked(solution, node['id'], host['id'], either=True), node['id'] + ': target host relationship absent'); mapped.append(host['id'])
            if mapped: c.test(len(set(mapped)) == len(mapped), site + ': domain controllers share a host')
            c.rows.append({'site': site, 'domain_controller_nodes': [n['id'] for n in nodes], 'instances': quantity(nodes), 'host_ids': mapped})
        if not active_sites(solution): c.missing.append('target_site_graph')
        c.external('directory_guest_licensing_and_fault_domain_plan')
    return c.finish('Customer AD requires a purchased private connection and an owned dependency; target AD requires two individually placed Windows domain controllers per active site.')


@adapter('SEC-008', partial='Key-service/HSM topology and quantities are checked; regulator/FIPS certification and key-service entitlement require product review.')
def key_management(rule, solution, parameters):
    c = Check(solution); facts = solution.get('facts', {}); hsm = facts.get('hsm_required'); customer = facts.get('customer_managed_keys')
    if type(hsm) is not bool: c.missing.append('hsm_required')
    if type(customer) is not bool: c.missing.append('customer_managed_keys')
    for site in active_sites(solution):
        candidates = [n for n in keys(solution) if n['zone'] == site]
        kms = [n for n in candidates if role(solution, n) == 'kms' or item(solution, n).get('sku', '').startswith('NTT-SEC-KMS')]
        hardware = [n for n in candidates if role(solution, n) == 'hsm' or item(solution, n).get('sku', '').startswith('NTT-SEC-HSM')]
        if customer is True: c.test(bool(kms), site + ': customer-managed keys have no KMS service')
        if hsm is True:
            c.test(quantity(hardware) >= 2, site + ': dedicated HSM requires an HA pair')
            for n in hardware: c.test(n.get('placement', solution.get('mode')) == 'dedicated', n['id'] + ': HSM must be dedicated')
            c.external('hsm_fips_level3_and_ha_capability:' + site)
        c.rows.append({'site': site, 'kms_nodes': [n['id'] for n in kms], 'hsm_nodes': [n['id'] for n in hardware], 'hsm_units': quantity(hardware)})
    if not active_sites(solution): c.missing.append('target_site_graph')
    return c.finish('Customer-managed keys have actual KMS dependencies. Mandatory HSM requires dedicated HA capacity at every active primary/recovery site; certification is never inferred.')


field('tls_endpoint_node_ids', 'All TLS endpoint components', 'string_list', scoped=False)
field('certificate_issuer', 'Certificate issuer', 'text')
field('certificate_renewal_owner', 'Certificate renewal owner', 'text')
field('certificate_coverage_node_ids', 'Endpoints covered by this certificate service', 'string_list')


@adapter('SEC-012', facts=('tls_endpoint_node_ids',), partial='TLS endpoint/certificate mapping and owner coverage are checked; certificate names, SANs and service-unit coverage require reference validation.')
def certificates(rule, solution, parameters):
    c = Check(solution); endpoints = c.refs('tls_endpoint_node_ids')
    if endpoints == []: c.missing.append('tls_endpoint_node_ids')
    standard = select(solution, roles=('ingress_load_balancer', 'api_load_balancer', 'load_balancer', 'vpn'), codes=('NTT-SEC-WAF', 'NTT-NET-VPN'))
    if endpoints is not None: c.test({n['id'] for n in standard} <= {n['id'] for n in endpoints}, 'TLS inventory omits platform LB/API/WAF/VPN endpoints')
    count = {}
    for endpoint in endpoints or []:
        services = c.refs('endpoint_certificate_node_id', endpoint, allowed=lambda n: role(solution, n) == 'certificates' or item(solution, n).get('sku', '').startswith('NTT-SEC-CERT'))
        for service in services or []:
            issuer = c.read('certificate_issuer', service); owner = c.read('certificate_renewal_owner', service)
            scope = c.refs('certificate_coverage_node_ids', service)
            if scope is not None: c.test(endpoint['id'] in {n['id'] for n in scope}, endpoint['id'] + ': absent from certificate coverage')
            c.test(linked(solution, endpoint['id'], service['id'], either=True), endpoint['id'] + ': certificate relationship is absent')
            count.setdefault(service['id'], set()).add(endpoint['id'])
            c.rows.append({'node': endpoint['id'], 'certificate_node': service['id'], 'issuer': issuer, 'renewal_owner': owner})
    for ident, ids in count.items():
        unit = item(solution, c.nodes[ident]).get('unit', '').lower()
        if 'certificate' in unit and 'site' not in unit: c.test(c.nodes[ident]['quantity'] >= len(ids), ident + ': certificate count is below endpoint count')
        c.external('certificate_san_and_service_unit_coverage', c.nodes[ident])
    return c.finish('Every TLS endpoint maps to a certificate line/service with an issuer and renewal owner. Site services are not misread as one certificate; wildcard/SAN coverage needs explicit review.')


field('residency_allowed_regions', 'Permitted exact deployment/data regions', 'string_list', scoped=False)
field('residency_remote_support_regions', 'Remote support processing/access regions', 'string_list', scoped=False)
field('residency_service_data_regions', 'Extra data/log/backup/monitoring regions for this service', 'string_list')


@adapter('SEC-013', facts=('residency_allowed_regions', 'residency_remote_support_regions'), partial='Graph locations and declared secondary data locations are checked; provider data-plane/support boundaries require scoped contractual evidence.')
def residency(rule, solution, parameters):
    c = Check(solution); allowed = c.read('residency_allowed_regions'); support = c.read('residency_remote_support_regions')
    if allowed == []: c.missing.append('residency_allowed_regions')
    if support is not None and allowed is not None: c.test(set(support) <= set(allowed), 'Remote support location is outside permitted residency')
    from .management import included
    for node in solution.get('nodes', []):
        if included(solution, node['id']): continue
        region = solution.get('recovery_region') if node['zone'] == 'Recovery' else solution.get('region')
        if not region: c.missing.append('component_region:' + node['id'])
        elif allowed is not None: c.test(region in allowed, node['id'] + ': deployment region violates residency')
        extras = c.read('residency_service_data_regions', node)
        if extras is not None and allowed is not None: c.test(set(extras) <= set(allowed), node['id'] + ': secondary service data leaves permitted regions')
        c.rows.append({'node': node['id'], 'deployment_region': region, 'additional_data_regions': extras})
    if not solution.get('nodes'): c.missing.append('target_graph')
    c.external('provider_residency_and_remote_support_boundary')
    return c.finish('Residency checks actual primary/DR locations and every billable service’s extra data locations, including support access. No location is rewritten to fit a policy.')


field('platform_operator', 'Platform operator', 'text', values=['ntt', 'customer'], scoped=False)
field('platform_minor_upgrade_interval_months', 'Planned minor platform upgrade interval months', minimum=1, maximum=120, scoped=False)


@adapter('OCP-012', facts=('platform_operator',), partial='Managed service presence and upgrade cadence are checked per cluster; service unit entitlement and the operating RACI require review.')
def platform_operations(rule, solution, parameters):
    c = Check(solution); operator = c.read('platform_operator')
    if operator == 'customer':
        c.external('customer_platform_operations_raci')
    elif operator == 'ntt':
        interval = c.read('platform_minor_upgrade_interval_months')
        if interval is not None: c.test(12 <= interval <= 18, 'Minor upgrade planning interval must be 12–18 months')
        for site in active_sites(solution):
            services = [n for n in select(solution, roles=('operations',), codes=('NTT-MS-OCP-CLUSTER',), ids=('dpc-operations',)) if n['zone'] == site]
            c.test(bool(services), site + ': managed platform service is absent')
            pools = {m.get('pool', 'Consolidated') for ident, m in solution.get('management', {}).get('nodes', {}).items()
                     if m.get('role') == 'worker' and c.nodes.get(ident, {}).get('zone') == site}
            for service in services:
                if 'cluster' in item(solution, service).get('unit', '').lower(): c.test(service['quantity'] >= len(pools), site + ': managed cluster quantity is insufficient')
                else: c.external('managed_platform_site_to_cluster_coverage', service)
            c.rows.append({'site': site, 'cluster_count': len(pools), 'service_nodes': [n['id'] for n in services], 'service_units': quantity(services), 'minor_upgrade_months': interval})
        if not active_sites(solution): c.missing.append('platform_cluster_graph')
        c.external('ntt_platform_operations_raci_and_upgrade_scope')
    return c.finish('NTT-operated clusters have actual managed-service lines and a planned upgrade cadence. Customer operation needs an explicit RACI, not an implied free managed service.')
