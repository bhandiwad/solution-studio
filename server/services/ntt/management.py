"""Materialize platform infrastructure as stable, inspectable solution graph nodes."""
from copy import deepcopy
import hashlib
import json
import math
import re
from .hosts import host_profile
from .placement import required_hosts

TARGETS = ('openshift_virtualization', 'aws', 'azure', 'gcp')
VERSION = 4
PREFIX = 'platform-v4-'
MANAGEMENT_ROLES = {'control_plane', 'infra', 'api_load_balancer', 'dns', 'certificates',
                    'bastion', 'monitoring', 'logging', 'identity', 'keys', 'management_subnet'}
FORBIDDEN = re.compile(r'vmware|vcenter|vsphere|\bnsx\b|\bvsan\b|ntt-vmw|^hypervisor$', re.I)
OCP_REQUIRED = {'control_plane', 'worker', 'api_load_balancer', 'ingress_load_balancer',
                'dns', 'certificates', 'bastion', 'monitoring', 'logging', 'backup'}
CLOUD_REQUIRED = {'account', 'network', 'app_subnet', 'data_subnet', 'management_subnet',
                  'egress', 'ingress_load_balancer', 'identity', 'logging', 'backup', 'keys', 'bastion'}
ATTESTATION_FIELDS = {
    'entitlement': ('edition', 'contract_reference'),
    'owner': ('service_owner', 'source'),
    'recovery_objectives': ('rpo_minutes', 'rto_minutes', 'source'),
    'guest_support': ('certified_guest_source',),
    'backup_support': ('platform_version', 'backup_support_source'),
}
ATTESTATION_ROLES = {
    'entitlement': ('product', 'architect'), 'owner': ('architect',),
    'recovery_objectives': ('architect',), 'guest_support': ('architect', 'delivery'),
    'backup_support': ('architect', 'delivery'),
}


def _attestation_fields(kind, fields):
    if kind not in ATTESTATION_FIELDS or not isinstance(fields, dict) or set(fields) != set(ATTESTATION_FIELDS[kind]):
        raise ValueError('Provide exactly the required fields for this platform review.')
    clean = {}
    for key, value in fields.items():
        if key in ('rpo_minutes', 'rto_minutes'):
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1e9 or key == 'rto_minutes' and value == 0:
                raise ValueError('RPO must be nonnegative and RTO positive, in finite minutes.')
            clean[key] = value
            continue
        minimum = 3 if key in ('service_owner', 'edition', 'platform_version') else 10
        maximum = 160 if key in ('service_owner', 'edition', 'platform_version') else 1000
        if (not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum
                or any(ord(char) < 32 for char in value)):
            raise ValueError(key.replace('_', ' ').capitalize() + f' must contain {minimum}–{maximum} characters without control characters.')
        clean[key] = value.strip()
    return clean


def attestation_fingerprint(solution):
    """Bind human evidence to target, graph, workload allocations and host sizing.

    Canvas coordinates, previous evidence/approvals and these attestations do not
    establish infrastructure scope and cannot recursively enter the fingerprint.
    """
    node_fields = ('id', 'sku', 'template_sku', 'label', 'quantity', 'zone', 'placement',
                   'platform', 'architecture_role', 'security_zone', 'software', 'database_config', 'recovery_of')
    meta = solution.get('management', {})
    payload = {key: solution.get(key) for key in ('platform', 'mode', 'region', 'recovery_region',
                                                 'pricebook', 'workloads', 'facts', 'recovery_plan')}
    payload['nodes'] = [{key: node[key] for key in node_fields if key in node}
                        for node in sorted(solution.get('nodes', []), key=lambda node: node['id'])]
    payload['edges'] = sorted(solution.get('edges', []), key=lambda edge: edge['id'])
    payload['platform_scope'] = {key: meta.get(key) for key in ('version', 'profile', 'profile_version', 'dpc_options', 'target', 'production', 'infra_waiver', 'live_migration', 'rwx', 'nodes')}
    payload['guest_clusters'] = solution.get('guest_clusters')
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _refresh_attestations(solution, previous):
    meta = solution['management']
    fingerprint = attestation_fingerprint(solution)
    meta['attestations'] = {}
    for kind, stored in previous.get('attestations', {}).items():
        if kind not in ATTESTATION_FIELDS or not isinstance(stored, dict):
            continue
        record = deepcopy(stored)
        valid = (record.get('scope_fingerprint') == fingerprint
                 and record.get('role') in ATTESTATION_ROLES[kind]
                 and isinstance(record.get('actor'), str) and bool(record['actor'].strip())
                 and type(record.get('revision')) is int and record['revision'] >= 1)
        try:
            _attestation_fields(kind, record.get('fields'))
        except ValueError:
            valid = False
        record['status'] = 'current' if valid else 'stale'
        meta['attestations'][kind] = record
    entitlement = meta['attestations'].get('entitlement', {})
    if meta.get('target') == 'openshift_virtualization':
        from .licensing import openshift, dpc
        fields = entitlement.get('fields', {})
        for zone in meta.get('licensing', {}):
            count = sum(node['quantity'] for node in solution['nodes'] if node['zone'] == zone
                        and meta['nodes'].get(node['id'], {}).get('role') == 'worker')
            if count:
                confirmed = entitlement.get('status') == 'current'
                if meta.get('profile') == 'ntt_dpc':
                    managers = sum(node['quantity'] for node in solution['nodes'] if node['zone'] == zone
                                   and meta['nodes'].get(node['id'], {}).get('role') == 'management_host')
                    guests = meta['licensing'][zone].get('aap', {}).get('quantity', 0)
                    for key, plan in dpc(count, managers, guests, contract_confirmed=confirmed).items():
                        meta['licensing'][zone][key] = plan
                else:
                    meta['licensing'][zone]['openshift'] = openshift(count, edition=fields.get('edition') if confirmed else None,
                                                                   contract_confirmed=confirmed)
    return solution


def attest_platform(solution, kind, fields, *, actor, role, revision):
    """Called after authenticated service access; preserves proof for the exact graph."""
    if kind not in ATTESTATION_ROLES or role not in ATTESTATION_ROLES[kind]:
        raise ValueError('This platform review requires its assigned Product, architect or delivery reviewer.')
    if not isinstance(actor, str) or not 1 <= len(actor.strip()) <= 200 or type(revision) is not int or revision < 1:
        raise ValueError('Platform review requires an authenticated actor and recorded revision.')
    if solution.get('management', {}).get('version') != VERSION:
        raise ValueError('Apply the current platform stencil before reviewing its evidence.')
    clean = _attestation_fields(kind, fields)
    result = deepcopy(solution)
    if (kind == 'entitlement' and result.get('management', {}).get('profile') == 'ntt_dpc'
            and clean['edition'].strip().lower() not in ('ove', 'openshift virtualization engine', 'red hat openshift virtualization engine')):
        raise ValueError('The DPC foundation is OpenShift Virtualization Engine. Confirm its OVE and hosted-service contract; application Kubernetes runs inside guest VMs.')
    if kind == 'entitlement' and result['management']['target'] != 'openshift_virtualization':
        raise ValueError('OpenShift entitlement review applies only to OpenShift Virtualization.')
    if kind == 'recovery_objectives':
        result.setdefault('facts', {}).update(rpo_minutes=clean['rpo_minutes'], rto_minutes=clean['rto_minutes'])
    result['management'].setdefault('attestations', {})[kind] = {
        'fields': clean, 'actor': actor.strip(), 'role': role, 'revision': revision,
        'scope_fingerprint': attestation_fingerprint(result), 'status': 'current',
    }
    return _refresh_attestations(result, deepcopy(result['management']))


def included(solution, node_id):
    """Only logical boundary nodes can be exempt from billable-item validation."""
    entry = solution.get('management', {}).get('nodes', {}).get(node_id, {})
    if solution.get('management', {}).get('profile') == 'ntt_dpc':
        from .dpc import LOGICAL_ROLES
        covered = entry.get('covered_by') in {node['id'] for node in solution.get('nodes', [])}
        if entry.get('cost_treatment') == 'included' and (entry.get('role') in LOGICAL_ROLES
                                                        or entry.get('role') == 'api_load_balancer' and covered):
            return True
    return entry.get('cost_treatment') == 'included' and entry.get('role') in {
        'account', 'network', 'app_subnet', 'data_subnet', 'management_subnet'}


def _mapping_context(solution, node, role):
    return {'target': solution.get('platform'), 'pricebook': solution.get('pricebook'),
            'mode': solution.get('mode'), 'zone': node['zone'], 'graph_role': role,
            'region': solution.get('region') if node['zone'] == 'Primary' else solution.get('recovery_region')}


def _physical_mapping_compatible(graph_role, sku, quantity, catalog_item):
    if graph_role not in ('worker', 'management_host'):
        return True
    # A generated worker is one physical host. Commercial mapping cannot turn it
    # into a VM or multiply the pool by interpreting a per-core purchase quantity.
    return quantity == 1 and (catalog_item.get('family') == 'compute_dedicated'
                              or sku in ('host', 'host-xl', 'NTT-OCP-NODE-BM'))


def record_product_mapping(solution, node_id, *, actor, role, revision):
    """Capture an authorized map_product action inside server-protected metadata.

    This helper does not grant authority or approve prices. The service calls it only
    after its role check, inside the same durable deal/event transaction.
    """
    entry = solution.get('management', {}).get('nodes', {}).get(node_id)
    if not entry or not entry.get('generated'):
        return solution
    if included(solution, node_id):
        raise ValueError('A logical architecture boundary cannot be mapped to a commercial offering.')
    if role not in ('product', 'architect', 'sales') or not isinstance(actor, str) or not actor.strip():
        raise ValueError('A mapping requires the authenticated commercial reviewer.')
    if type(revision) is not int or revision < 1:
        raise ValueError('A mapping requires a recorded opportunity revision.')
    node = next((item for item in solution.get('nodes', []) if item['id'] == node_id), None)
    from .catalog import items_for
    from .targets import forbidden_product
    if (not node or node['sku'] not in items_for(solution.get('pricebook')) or forbidden_product(node)
            or type(node['quantity']) is not int or not 1 <= node['quantity'] <= 10000):
        raise ValueError('Record a valid catalog mapping before saving its provenance.')
    if not _physical_mapping_compatible(entry['role'], node['sku'], node['quantity'], items_for(solution.get('pricebook'))[node['sku']]):
        raise ValueError('Each generated server represents one physical host. Map one eligible bare-metal or dedicated-host SKU; use the architecture controls to change the host pool.')
    if not isinstance(node.get('note'), str) or not 15 <= len(node['note'].strip()) <= 1000:
        raise ValueError('A mapping needs its coverage justification.')
    entry['product_mapping'] = {'source': 'server:map_product', 'actor': actor, 'role': role,
                                'revision': revision, 'node_id': node_id,
                                'context': _mapping_context(solution, node, entry['role']),
                                'sku': node['sku'], 'quantity': node['quantity'], 'note': node['note']}
    return solution


def _preserved_mapping(previous, solution, node, graph_role):
    mapping = previous.get('nodes', {}).get(node['id'], {}).get('product_mapping')
    if not isinstance(mapping, dict) or mapping.get('source') != 'server:map_product':
        return None
    if (mapping.get('context') != _mapping_context(solution, node, graph_role)
            or mapping.get('node_id') != node['id'] or mapping.get('role') not in ('product', 'architect', 'sales')
            or not isinstance(mapping.get('actor'), str) or not mapping['actor'].strip()
            or type(mapping.get('revision')) is not int or mapping['revision'] < 1):
        return None
    from .catalog import items_for
    from .targets import forbidden_product
    if (mapping.get('sku') not in items_for(solution.get('pricebook')) or forbidden_product(mapping)
            or type(mapping.get('quantity')) is not int or not 1 <= mapping['quantity'] <= 10000
            or not isinstance(mapping.get('note'), str) or not 15 <= len(mapping['note'].strip()) <= 1000):
        return None
    if not _physical_mapping_compatible(graph_role, mapping['sku'], mapping['quantity'], items_for(solution.get('pricebook'))[mapping['sku']]):
        return None
    return deepcopy(mapping)


def _ident(zone, role, ordinal=1):
    return PREFIX + zone.lower() + '-' + role.replace('_', '-') + '-' + str(ordinal)


def _owned_waiver(value):
    return (isinstance(value, dict) and value.get('approved') is True
            and all(isinstance(value.get(k), str) and value[k].strip()
                    for k in ('owner', 'reason', 'approval_id')))


def _workloads(solution, zone):
    from .catalog import items_for, is_vm
    catalog = items_for(solution.get('pricebook'))
    result = []
    imported = {f'intake-{index + 1}': record for index, record in enumerate(solution.get('workloads', []))}
    for node in solution.get('nodes', []):
        if node.get('zone') != zone:
            continue
        if node['id'] in imported:
            record = imported[node['id']]
            result.append({'id': node['id'], 'quantity': node['quantity'],
                           'vcpu': record.get('vcpu'), 'memory_gib': record.get('ram_gib')})
            continue
        if not is_vm(node.get('sku', '')):
            if (node.get('requirement_kind') == 'vm_capacity'
                    or node.get('sku') == 'custom' and node.get('architecture_role') in ('app', 'service_host')):
                result.append({'id': node['id'], 'quantity': node['quantity'], 'vcpu': None, 'memory_gib': None})
            continue
        item = catalog.get(node['sku'], {})
        result.append({'id': node['id'], 'quantity': node['quantity'],
                       'vcpu': item.get('cpu') or None, 'memory_gib': item.get('memory') or None})
    return result


def materialize(solution, *, production=True, infra_waiver=None, live_migration=False, rwx=False,
                profile=None, management_host_count=None, consolidate_clusters=None):
    """Called by the application on explicit design/apply; never by an LLM tool.

    Generated IDs are stable. Existing workload nodes and manual relationships survive.
    Roles and cost treatment are server-owned metadata, not client claims of entitlement.
    """
    from .topology import is_template_workload
    chosen_profile = profile or solution.get('management', {}).get('profile')
    if chosen_profile == 'ntt_dpc' and solution.get('platform', 'openshift_virtualization') in ('openshift_virtualization', 'openshift_containers'):
        from .dpc import materialize as materialize_dpc
        return materialize_dpc(solution, production=production, management_host_count=management_host_count,
                               infra_waiver=infra_waiver, live_migration=live_migration, rwx=rwx,
                               consolidate_clusters=consolidate_clusters)
    if profile not in (None, 'ntt_dpc'):
        raise ValueError('Unknown architecture profile.')
    result = deepcopy(solution)
    target = result.get('platform', 'openshift_virtualization')
    if target == 'openshift_containers':
        target = 'openshift_virtualization'
    if target not in TARGETS:
        raise ValueError('Choose OpenShift Virtualization, AWS, Azure or GCP before applying the platform stencil.')
    if type(production) is not bool or type(live_migration) is not bool or type(rwx) is not bool:
        raise ValueError('Platform stencil options must be booleans.')
    if infra_waiver is not None and not _owned_waiver(infra_waiver):
        raise ValueError('An infra waiver requires an owner, reason and server-recorded approval id.')
    if target == 'openshift_virtualization':
        from .defaults import compilation_defaults
        result['platform'] = target
        result = compilation_defaults(result)
    previous = result.get('management', {})
    previous_nodes = {node['id']: node for node in result.get('nodes', [])}
    previous_generated = {ident for ident, entry in previous.get('nodes', {}).items() if entry.get('generated')}
    result['nodes'] = [n for n in result.get('nodes', []) if n['id'] not in previous_generated]
    kept = {n['id'] for n in result['nodes']}
    manual = [e for e in result.get('edges', []) if not e['id'].startswith(PREFIX)]
    meta = {'version': VERSION, 'target': target, 'production': production, 'nodes': {},
            'infra_waiver': deepcopy(infra_waiver), 'live_migration': live_migration,
            'rwx': rwx, 'assumptions': [], 'placement': {}, 'licensing': {}}
    result['platform'] = target
    result['management'] = meta
    if target == 'openshift_virtualization':
        result.setdefault('facts', {})['ha_required'] = True
    # Imported/user-requested backup resources retain their identity but have a
    # distinct planned security segment on an explicit design compilation.
    from .topology import role as application_role
    for node in result['nodes']:
        if application_role(node) == 'backup':
            node['security_zone'] = 'backup'
    generated_edges = []
    profile = host_profile()
    zones = ['Primary']
    if result.get('recovery_region') or any(n.get('zone') == 'Recovery' for n in result['nodes']):
        zones.append('Recovery')

    def add(zone, graph_role, label, ordinal=1, sku='custom', included=False, parent=None, quantity=1):
        ident = _ident(zone, graph_role, ordinal)
        if ident in kept:
            raise ValueError('A workload uses a reserved platform node identifier.')
        role = {'ingress_load_balancer': 'load_balancer', 'api_load_balancer': 'other',
                'logging': 'logging', 'backup': 'backup', 'dns': 'dns', 'odf': 'storage'}.get(graph_role, 'other')
        node = {'id': ident, 'sku': sku, 'label': label, 'quantity': quantity, 'zone': zone,
                'placement': 'dedicated' if target == 'openshift_virtualization' and result.get('mode') == 'dedicated' else 'shared',
                'position': {'x': 1600 + (len(meta['nodes']) % 4) * 280, 'y': (len(meta['nodes']) // 4) * 180},
                'note': ('Logical architecture boundary; does not itself establish a priced resource.' if included
                         else 'Platform requirement. Confirm capacity, approved SKU, service scope and commercial price.'),
                'architecture_role': role,
                'security_zone': ('backup' if graph_role == 'backup' else
                                  'partner_dmz' if graph_role == 'ingress_load_balancer' else
                                  'management' if graph_role in ('control_plane', 'infra', 'management_host', 'management_subnet',
                                      'api_load_balancer', 'dns', 'certificates', 'bastion', 'monitoring', 'logging', 'registry',
                                      'image_deployment', 'identity', 'keys') else 'shared_services'),
                'platform': target}
        if graph_role == 'worker':
            node['note'] = profile['assumption']
        old_position = previous_nodes.get(ident, {}).get('position')
        if (isinstance(old_position, dict) and set(old_position) == {'x', 'y'}
                and all(type(value) in (int, float) and math.isfinite(value) and abs(value) <= 20000 for value in old_position.values())):
            node['position'] = deepcopy(old_position)
        result['nodes'].append(node)
        meta['nodes'][ident] = {'role': graph_role, 'cost_treatment': 'included' if included else 'catalog',
                                'generated': True, **({'parent': parent} if parent else {})}
        if graph_role == 'worker':
            meta['nodes'][ident]['host_profile'] = deepcopy(profile)
        mapping = _preserved_mapping(previous, result, node, graph_role)
        if mapping and not included:
            node.update(sku=mapping['sku'], quantity=mapping['quantity'], note=mapping['note'])
            meta['nodes'][ident]['product_mapping'] = mapping
        return node

    def link(source, target_node, label, kind='dependency'):
        source_id = source['id'] if isinstance(source, dict) else source
        target_id = target_node['id'] if isinstance(target_node, dict) else target_node
        if source_id == target_id:
            return
        ident = PREFIX + hashlib.sha256((source_id + '|' + target_id + '|' + label).encode()).hexdigest()[:20]
        generated_edges.append({'id': ident, 'source': source_id, 'target': target_id, 'label': label, 'kind': kind})

    for zone in zones:
        applications = [n for n in result['nodes'] if n['zone'] == zone and n['id'] not in meta['nodes']]
        if target == 'openshift_virtualization':
            control = [add(zone, 'control_plane', f'OpenShift control plane {i}', i, 'NTT-OCP-NODE-CP') for i in range(1, 4 if production else 2)]
            infra = [] if production and _owned_waiver(infra_waiver) else [add(zone, 'infra', f'OpenShift infra {i}', i, 'NTT-OCP-NODE-INFRA') for i in range(1, 4 if production else 2)]
            capacity = required_hosts(_workloads(result, zone), minimum=3 if production else 1, maximum=32,
                                      failed_hosts=1 if production else 0, production=production)
            meta['placement'][zone] = capacity
            existing_hosts = [n for n in applications if n['sku'] in ('host', 'host-xl')]
            workers = []
            if existing_hosts:
                from .placement import assess
                meta['placement'][zone] = assess(_workloads(result, zone), sum(n['quantity'] for n in existing_hosts),
                                                failed_hosts=1 if production else 0, production=production)
                for node in existing_hosts:
                    meta['nodes'][node['id']] = {'role': 'worker', 'cost_treatment': 'catalog', 'generated': False, 'host_profile': deepcopy(profile)}
                    workers.append(node)
            else:
                worker_sku = 'host' if result.get('mode') == 'dedicated' else 'custom'
                workers = [add(zone, 'worker', f'Dedicated worker {i} · assumed build', i, worker_sku)
                           for i in range(1, capacity['host_count'] + 1)]
                if worker_sku == 'custom':
                    for worker in workers:
                        worker['note'] += ' Provider pool: Product must map the shared capacity allocation; this is not a dedicated-host charge.'
            from . import licensing
            worker_count = sum(n['quantity'] for n in workers)
            meta['licensing'][zone] = {'openshift': licensing.openshift(worker_count)}
            subscription = add(zone, 'openshift_subscription', 'OpenShift bare-metal subscription · socket-pairs',
                               sku='NTT-OCP-SUB-BM-SOCKETPAIR', quantity=worker_count)
            subscription['note'] = (f'{worker_count} worker hosts require {worker_count} socket-pairs across '
                                    f'{worker_count * profile["physical_cores"]} physical cores. Threads do not multiply '
                                    'subscriptions. Confirm the OpenShift edition, commercial terms and price.')
            for worker in workers:
                link(worker, subscription, 'OpenShift entitlement')
            imported = {f'intake-{index + 1}': record for index, record in enumerate(result.get('workloads', []))}
            guest_counts = {'windows': 0, 'rhel': 0}
            for node in applications:
                record = imported.get(node['id']) or imported.get(node.get('recovery_of'))
                if not record:
                    continue
                guest = str(record.get('guest_os') or '').lower()
                if 'windows' in guest:
                    guest_counts['windows'] += node['quantity']
                if re.search(r'\brhel\b|red\s*hat', guest):
                    guest_counts['rhel'] += node['quantity']
            if guest_counts['windows']:
                plan = licensing.windows(worker_count, guest_count=guest_counts['windows'])
                plan['assumption'] = 'Windows Server Datacenter core-coverage scenario only. Product must confirm the guest edition, licensing program and rights.'
                meta['licensing'][zone]['windows'] = plan
                entitlement = add(zone, 'windows_entitlement', 'Windows Datacenter core coverage · planning scenario',
                                  sku=plan['sku'], quantity=plan['quantity'])
                entitlement['note'] = plan['assumption'] + f' {plan["quantity"]} physical cores in the worker pool; no thread-based multiplication. No approved price supplied.'
                for worker in workers:
                    link(worker, entitlement, 'Windows guest entitlement')
            if guest_counts['rhel']:
                plan = licensing.rhel(guest_counts['rhel'])
                meta['licensing'][zone]['rhel'] = plan
                entitlement = add(zone, 'rhel_entitlement', 'RHEL guest subscriptions · planning quantity',
                                  sku='linux', quantity=plan['quantity'])
                entitlement['note'] = plan['finding']
                for node in applications:
                    record = imported.get(node['id']) or imported.get(node.get('recovery_of'))
                    if record and re.search(r'\brhel\b|red\s*hat', str(record.get('guest_os') or '').lower()):
                        link(node, entitlement, 'RHEL guest entitlement')
            oracle_nodes = [node for node in applications if
                            (node.get('architecture_role') in ('database', 'service_host')
                             and re.search(r'\boracle\b', node.get('label', '') + ' ' + node.get('software', ''), re.I))
                            or node.get('sku') == 'NTT-DB-ORA-MGD' or node.get('template_sku') == 'NTT-DB-ORA-MGD']
            if oracle_nodes:
                plan = licensing.oracle(worker_count)
                meta['licensing'][zone]['oracle'] = plan
                entitlement = add(zone, 'oracle_entitlement', 'Oracle entitlement · core factor and metric pending')
                entitlement['note'] = (f'{plan["eligible_physical_cores"]} eligible physical cores across the '
                                       'OpenShift worker migration domain. One unresolved scope item, not one processor licence. '
                                       'Confirm Oracle edition, eligible hosts, core factor, contract, quantity and price.')
                for node in oracle_nodes:
                    link(node, entitlement, 'Eligible migration-domain licensing')
            api = add(zone, 'api_load_balancer', 'OpenShift API load balancer', sku='lb')
            ingress = add(zone, 'ingress_load_balancer', 'OpenShift ingress load balancer', sku='lb')
            dns = add(zone, 'dns', 'Platform DNS', sku='NTT-NET-DNS')
            certs = add(zone, 'certificates', 'Platform certificates')
            bastion = add(zone, 'bastion', 'Platform administration bastion')
            monitoring = add(zone, 'monitoring', 'Platform monitoring')
            logging = add(zone, 'logging', 'Platform logging', sku='NTT-SEC-SIEM-GB')
            backup = add(zone, 'backup', 'Platform backup', sku='backup')
            link(bastion, api, 'Admin API', 'traffic')
            link(dns, api, 'API resolution')
            link(dns, ingress, 'Application resolution')
            link(certs, api, 'API TLS')
            link(certs, ingress, 'Ingress TLS')
            for node in control:
                link(api, node, 'Control plane API', 'traffic')
                for worker in workers:
                    link(node, worker, 'Schedules workloads')
            for node in infra:
                link(ingress, node, 'Ingress routing', 'traffic')
                link(node, monitoring, 'Platform metrics')
                link(node, logging, 'Platform logs', 'logging')
            for worker in workers:
                link(worker, monitoring, 'Metrics')
                link(worker, logging, 'Logs', 'logging')
                link(worker, backup, 'Protect platform', 'backup')
                if not infra:
                    link(ingress, worker, 'Ingress under approved infra waiver', 'traffic')
            odf = add(zone, 'odf', 'OpenShift Data Foundation · RWX / migration') if live_migration or rwx else None
            for node in applications:
                if node['id'] in {h['id'] for h in existing_hosts}:
                    continue
                role = node.get('architecture_role', 'other')
                if role in ('app', 'database', 'messaging', 'service_host'):
                    for worker in workers:
                        link(node, worker, 'Placement pool')
                    if role == 'app' and not is_template_workload(result, node):
                        link(ingress, node, 'Application route', 'traffic')
                    link(node, backup, 'Protect workload', 'backup')
                    if odf:
                        link(node, odf, 'Persistent RWX storage')
            if odf:
                for worker in workers:
                    link(worker, odf, 'Shared storage for live migration')
            meta['assumptions'].append({'id': 'host-' + zone.lower(), 'zone': zone, 'status': 'assumed', 'text': profile['assumption']})
        else:
            account_label = {'aws': 'AWS account', 'azure': 'Azure subscription', 'gcp': 'GCP project'}[target]
            account = add(zone, 'account', account_label, included=True)
            network = add(zone, 'network', {'aws': 'VPC', 'azure': 'Virtual network', 'gcp': 'VPC network'}[target], included=True, parent=account['id'])
            app = add(zone, 'app_subnet', 'Application subnet', included=True, parent=network['id'])
            data = add(zone, 'data_subnet', 'Data subnet', included=True, parent=network['id'])
            admin = add(zone, 'management_subnet', 'Management subnet', included=True, parent=network['id'])
            egress = add(zone, 'egress', 'Controlled egress', parent=network['id'])
            ingress = add(zone, 'ingress_load_balancer', 'Application load balancer', parent=network['id'])
            identity = add(zone, 'identity', 'Cloud identity and access', parent=account['id'])
            logs = add(zone, 'logging', 'Cloud audit logging', parent=admin['id'])
            backup = add(zone, 'backup', 'Cloud backup', parent=admin['id'])
            keys = add(zone, 'keys', 'Key management', parent=admin['id'])
            bastion = add(zone, 'bastion', 'Private administration path', parent=admin['id'])
            link(account, network, 'Contains network')
            for subnet in (app, data, admin):
                link(network, subnet, 'Contains subnet')
            link(identity, bastion, 'Authenticated administration')
            link(bastion, app, 'Private admin access', 'traffic')
            link(bastion, data, 'Private admin access', 'traffic')
            link(ingress, app, 'Application ingress', 'traffic')
            link(app, data, 'Application data', 'traffic')
            link(app, egress, 'Controlled outbound traffic', 'traffic')
            link(keys, data, 'Encryption keys')
            for subnet in (app, data, admin):
                link(subnet, logs, 'Audit logging', 'logging')
            link(data, backup, 'Protected data', 'backup')
            for node in applications:
                role = node.get('architecture_role', 'other')
                subnet = data if role in ('database', 'storage') else app if role in ('app', 'messaging', 'service_host') else admin
                meta['nodes'][node['id']] = {'role': role, 'cost_treatment': 'catalog', 'generated': False, 'parent': subnet['id']}
                link(subnet, node, 'Deployment scope')
                link(node, logs, 'Audit logs', 'logging')
    ids = {n['id'] for n in result['nodes']}
    existing_pairs = {(e['source'], e['target'], e['label']) for e in manual if e['source'] in ids and e['target'] in ids}
    result['edges'] = [e for e in manual if e['source'] in ids and e['target'] in ids] + [e for e in generated_edges if (e['source'], e['target'], e['label']) not in existing_pairs]
    return _refresh_attestations(result, previous)


def findings(solution):
    issues = []
    def add(key, message):
        issues.append({'key': key, 'message': message, 'level': 'blocking'})
    metadata = solution.get('management', {})
    nodes = {n['id']: n for n in solution.get('nodes', [])}
    entries = metadata.get('nodes', {})
    if not entries or metadata.get('version') != VERSION:
        add('management-missing', 'Apply the platform stencil; the management environment is empty or outdated.')
        return issues
    if set(entries) - set(nodes):
        add('management-stale', 'Management metadata references components that no longer exist. Apply the platform stencil again.')
    required_attestations = ('owner', 'recovery_objectives', 'guest_support', 'backup_support')
    instructions = {
        'owner': 'Architect: record the named service owner and ownership evidence.',
        'recovery_objectives': 'Architect: confirm explicit RPO and RTO objectives with their source, including backup-only recovery.',
        'guest_support': 'Architect or delivery: attest that the guest operating systems are certified for the selected target and record the source.',
        'backup_support': 'Architect or delivery: record the platform version and evidence that the backup product supports that version.',
    }
    current_fingerprint = attestation_fingerprint(solution)
    for kind in required_attestations:
        record = metadata.get('attestations', {}).get(kind, {})
        if record.get('status') != 'current' or record.get('scope_fingerprint') != current_fingerprint:
            add('management-attestation-' + kind, instructions[kind])
    for zone in ('Primary', 'Recovery'):
        members = [ident for ident in entries if ident in nodes and nodes[ident]['zone'] == zone]
        if not any(n.get('zone') == zone for n in nodes.values()):
            continue
        roles = {entries[ident]['role'] for ident in members}
        if not roles & MANAGEMENT_ROLES:
            add('management-empty-' + zone, zone + ' must have an explicit management environment.')
        if metadata.get('profile') == 'ntt_dpc':
            from .dpc import REQUIRED
            required = REQUIRED
        else:
            required = OCP_REQUIRED if metadata.get('target') == 'openshift_virtualization' else CLOUD_REQUIRED
        for missing in sorted(required - roles):
            add('management-' + zone + '-' + missing, zone + ': add ' + missing.replace('_', ' ') + '.')
        if metadata.get('target') == 'openshift_virtualization':
            if metadata.get('production'):
                count = lambda role: sum(nodes[i]['quantity'] for i in members if entries[i]['role'] == role)
                if count('control_plane') != 3:
                    add('management-control-plane-' + zone, zone + ': production requires exactly three control-plane nodes.')
                if count('infra') < 3 and not _owned_waiver(metadata.get('infra_waiver')):
                    add('management-infra-' + zone, zone + ': provide three infra nodes or an owned, approved waiver.')
                if count('worker') < 3:
                    add('management-workers-' + zone, zone + ': production requires at least three workers and placement after one host failure.')
            if metadata.get('profile') != 'ntt_dpc' and (metadata.get('live_migration') or metadata.get('rwx')) and 'odf' not in roles:
                add('management-odf-' + zone, zone + ': OpenShift Data Foundation is required for the selected live-migration / RWX design.')
            placement = metadata.get('placement', {}).get(zone, {})
            if placement.get('status') != 'satisfied':
                add('management-placement-' + zone, zone + ': confirm workload sizes and fit on surviving hosts after one failure.')
            entitlement = metadata.get('licensing', {}).get(zone, {}).get('openshift', {})
            entitlement_review = metadata.get('attestations', {}).get('entitlement', {})
            if (entitlement.get('status') != 'satisfied' or entitlement_review.get('status') != 'current'
                    or entitlement_review.get('scope_fingerprint') != current_fingerprint):
                add('management-entitlement-' + zone, zone + ': confirm the OpenShift edition, socket-pair entitlement and commercial contract. Physical-core planning alone is not licence approval.')
    if metadata.get('profile') == 'ntt_dpc':
        from .dpc import findings as dpc_findings
        issues.extend(dpc_findings(solution))
    from .proposal_policy import architecture_conditions
    return architecture_conditions(issues, solution)
