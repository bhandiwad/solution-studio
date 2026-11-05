"""Deterministic NTT dedicated private-cloud planning profile and commercial inputs."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import math
import re

from .hosts import dpc_host_profile
from . import licensing, placement

PROFILE = 'ntt_dpc'
PRICEBOOK = 'NTT-DPC-PLANNING-2026-10-15'
VERSION = 1
PREFIX = 'dpc-v1-'
LOGICAL_ROLES = {'control_plane', 'infra', 'guest_allocation', 'volume_allocation',
                 'backup_allocation', 'kubernetes_cluster', 'kubernetes_guest', 'identity', 'kms'}
REQUIRED = {'management_host', 'worker', 'control_plane', 'infra', 'internet', 'firewall',
            'ingress_load_balancer', 'api_load_balancer', 'dns', 'certificates', 'bastion',
            'monitoring', 'logging', 'backup', 'pure_storage', 'portworx', 'image_deployment',
            'internet_circuit', 'registry', 'public_ip', 'threat_prevention'}
FIXED_ROLES = REQUIRED | {'openshift_subscription', 'acm_subscription', 'aap_subscription', 'operations'}
_ORIGIN_RULES = {
    'worker': ('CMP-006', 'CMP-007'), 'management_host': ('CMP-016',),
    'control_plane': ('OCP-002',), 'infra': ('OCP-004',), 'internet': ('NET-002',),
    'firewall': ('SEC-001',), 'ingress_load_balancer': ('NET-008',),
    'api_load_balancer': ('OCP-009',), 'dns': ('NET-009',), 'certificates': ('SEC-012',),
    'bastion': ('SEC-006',), 'monitoring': ('MS-002',), 'logging': ('SEC-009',),
    'backup': ('BKP-001',), 'pure_storage': ('STO-004',), 'portworx': ('OCV-002',),
    'image_deployment': ('CMP-015',), 'operations': ('MS-002',),
    'internet_circuit': ('NET-011',), 'registry': ('OCP-010',),
    'public_ip': ('NET-003', 'SEC-001'), 'threat_prevention': ('SEC-001',),
    'openshift_subscription': ('OCP-005',), 'acm_subscription': ('OCP-014',),
    'aap_subscription': ('MS-002',), 'rhel_entitlement': ('LIC-005',),
    'sles_entitlement': ('CMP-015',), 'ubuntu_entitlement': ('CMP-015',),
    'windows_entitlement': ('LIC-001',), 'oracle_entitlement': ('ORA-002',),
    'identity': ('SEC-006',), 'kms': ('BKP-001',),
}


def origin_context(node, role, pricebook):
    """Bind a compiler origin to the actual commercial identity, not canvas position."""
    return hashlib.sha256(json.dumps({key: node.get(key) for key in ('id', 'sku', 'quantity', 'zone', 'placement')}
                         | {'role': role, 'pricebook': pricebook}, sort_keys=True).encode()).hexdigest()


def _origin(node, role, *, requirement_ids=(), basis='fixed platform dependency', inputs=None):
    return {'generator': 'dpc.materialize', 'version': VERSION,
            'rule_ids': list(_ORIGIN_RULES.get(role, ())), 'requirement_ids': list(requirement_ids),
            'context': origin_context(node, role, PRICEBOOK),
            'quantity': {'required': node['quantity'], 'purchased': node['quantity'], 'leftover': 0,
                         'basis': basis, 'inputs': deepcopy(inputs or {})}}


def covers_firewall_request(solution, name, quantity=1, kind='firewall', reason=''):
    """Recognize a repeated request for the existing pair, never an extra appliance scope."""
    if solution.get('management', {}).get('profile') != PROFILE or kind != 'firewall' or quantity not in (1, 2):
        return False
    text = name + ' ' + reason
    if not re.search(r'\bpalo\s+alto\b', name, re.I):
        return False
    if re.search(r'\b(?:physical|hardware|additional|extra|another|new|replace|replacement)\b|\bPA-\d', text, re.I):
        return False
    meta = solution['management'].get('nodes', {})
    return any(node['sku'] == 'dpc-palo' and node['zone'] == 'Primary' and node['quantity'] == 2
               and meta.get(node['id'], {}).get('role') == 'firewall' for node in solution['nodes'])


def catalog_items():
    """USD planning rates are separate from supplied unpriced and legacy INR books."""
    specs = [
        ('dpc-host', 'NTT-DPC-HOST-2X32', 'Dedicated host · 2 × 32 physical cores', 'Compute', 'compute_dedicated', 'host / month', 950, None),
        ('dpc-ove', 'NTT-DPC-OVE', 'OpenShift Virtualization Engine', 'Licenses', 'openshift_licence', 'physical node / month', None, 2500),
        ('dpc-acm', 'NTT-DPC-ACM', 'Advanced Cluster Management for Virtualization', 'Licenses', 'openshift_licence', 'physical node / month', None, 1800),
        ('dpc-portworx', 'PX-KV-BM', 'Portworx for KubeVirt bare metal', 'Storage', 'storage_software', 'physical node / month', None, 1700),
        ('dpc-aap', 'NTT-DPC-AAP-VM', 'Ansible Automation Platform guest automation', 'Licenses', 'automation_licence', 'guest VM / month', None, 200),
        ('dpc-internet', 'NTT-DPC-INET-100M', 'Internet connectivity', 'Network', 'network', '100 Mbps / month', 180, None),
        ('dpc-internet-circuit', 'NTT-DPC-INET-PORT', 'Internet access port', 'Network', 'network', 'port / month', 75, None),
        ('dpc-public-ip', 'NTT-DPC-PUBLIC-IP', 'Public IPv4 allocation', 'Network', 'network', 'IP / month', 5, None),
        ('dpc-palo', 'NTT-DPC-PA-VM', 'Palo Alto VM-Series firewall', 'Security', 'security', 'virtual appliance / month', 600, None),
        ('dpc-palo-threat', 'NTT-DPC-PA-TP', 'Palo Alto threat-prevention subscription', 'Security', 'security_subscription', 'virtual appliance / month', 100, None),
        ('dpc-f5', 'NTT-DPC-F5-VE', 'F5 BIG-IP virtual edition', 'Network', 'network', 'virtual appliance / month', 400, None),
        ('dpc-pure', 'NTT-DPC-PURE', 'Dedicated Pure Storage array', 'Storage', 'storage_array', 'array / month', 3500, None),
        ('dpc-rubrik', 'NTT-DPC-RUBRIK', 'Dedicated Rubrik protection service', 'Protection', 'backup', 'site / month', 2000, None),
        ('dpc-dns', 'NTT-DPC-DNS', 'Managed DNS', 'Network', 'network', 'site / month', 50, None),
        ('dpc-certs', 'NTT-DPC-CERTS', 'Certificate lifecycle service', 'Security', 'security', 'site / month', 25, None),
        ('dpc-bastion', 'NTT-DPC-BASTION', 'Administration bastion service', 'Security', 'security', 'site / month', 100, None),
        ('dpc-monitoring', 'NTT-DPC-MONITOR', 'Platform monitoring service', 'Managed Services', 'managed_service', 'site / month', 100, None),
        ('dpc-logging', 'NTT-DPC-LOGGING', 'Platform logging service', 'Managed Services', 'managed_service', 'site / month', 150, None),
        ('dpc-images', 'NTT-DPC-IMAGES', 'Image deployment and lifecycle service', 'Managed Services', 'managed_service', 'site / month', 75, None),
        ('dpc-registry', 'NTT-DPC-REGISTRY', 'Managed internal image registry', 'Managed Services', 'managed_service', 'instance / month', 100, None),
        ('dpc-operations', 'NTT-DPC-OPERATIONS', 'NTT managed platform operations', 'Managed Services', 'managed_service', 'site / month', 500, None),
        ('managed-24', 'NTT-MS-OS', 'NTT managed guest OS operations', 'Managed Services', 'managed_service', 'guest VM / month', 25, None),
        ('linux', 'NTT-LIC-RHEL-VM', 'RHEL guest subscription', 'Licenses', 'os_licence', 'guest VM / month', 15, None),
        ('dpc-sles', 'NTT-DPC-SLES-VM', 'SUSE guest support subscription', 'Licenses', 'os_licence', 'guest VM / month', 20, None),
        ('dpc-ubuntu', 'NTT-DPC-UBUNTU-VM', 'Ubuntu guest support subscription', 'Licenses', 'os_licence', 'guest VM / month', 10, None),
        ('NTT-LIC-WIN-DC-CORE', 'NTT-LIC-WIN-DC-CORE', 'Windows Server Datacenter core coverage', 'Licenses', 'os_licence', 'physical core / month', 7, None),
        ('NTT-MIG-VM-S', 'NTT-MIG-VM-S', 'Standard VM migration service', 'Professional Services', 'migration', 'VM', 150, None),
        ('NTT-PS-ONBOARD', 'NTT-PS-ONBOARD', 'Platform onboarding service', 'Professional Services', 'professional_service', 'environment', 1500, None),
    ]
    result = []
    for ident, code, name, category, family, unit, monthly, annual in specs:
        supplied = annual is not None
        price = float(Decimal(annual) / 12) if supplied else monthly
        result.append({'id': ident, 'sku': code, 'name': name, 'category': category,
                       'family': family, 'tenancy': 'dedicated', 'price': price,
                       'floor': price if supplied else round(price * .85, 2),
                       'unit': unit, 'source_unit': ('guest VM / year' if ident == 'dpc-aap' else 'physical node / year') if supplied else unit,
                       'annual_price': annual, 'annual_floor': annual, 'currency': 'USD', 'one_time': ident in ('NTT-MIG-VM-S', 'NTT-PS-ONBOARD'),
                       'pricebook': PRICEBOOK, 'provenance': 'user_supplied_planning' if supplied else 'planning_estimate',
                       'status': 'estimated', 'price_status': 'estimated', 'requires_approval': True, 'requires': [], 'includes': [],
                       'reservation_rates': {}, 'reservation_basis': 'No commitment discount approved',
                       'price_basis': ('Illustrative one-time service estimate; scope, effort and price require Delivery, Product and Finance review.' if ident in ('NTT-MIG-VM-S', 'NTT-PS-ONBOARD') else 'User-supplied annual planning rate; contract and hosted-service entitlement require approval.' if supplied
                                       else 'Indicative monthly planning estimate, not an NTT offer or vendor quotation; Product and Finance approval required.'),
                       'spec': name, 'regions': [], 'cpu': 64 if ident == 'dpc-host' else 0,
                       'memory': 1024 if ident == 'dpc-host' else 0,
                       'floor_basis': 'Supplied rate; any discount requires Finance review' if supplied else 'Planning floor at 85% of estimate; Finance must approve'})
    return result


def activate(solution, *, management_host_count=None, production=True, consolidate_clusters=None):
    result = deepcopy(solution)
    result['platform'] = 'openshift_virtualization'
    result['mode'] = 'dedicated'
    result.setdefault('management', {})['profile'] = PROFILE
    return materialize(result, production=production, management_host_count=management_host_count,
                       consolidate_clusters=consolidate_clusters)


def materialize(solution, *, production=True, management_host_count=None,
                infra_waiver=None, live_migration=False, rwx=False, consolidate_clusters=None):
    """Preserve workload identities; generate infrastructure and prices on the server."""
    from . import management
    from .catalog import is_vm, items_for
    from .topology import is_template_workload
    result = deepcopy(solution)
    result['platform'] = 'openshift_virtualization'
    from .defaults import compilation_defaults
    result = compilation_defaults(result)
    previous = deepcopy(result.get('management', {}))
    prior_options = previous.get('dpc_options', {})
    count = management_host_count if management_host_count is not None else prior_options.get('management_host_count', 3)
    consolidate = consolidate_clusters if consolidate_clusters is not None else prior_options.get('consolidate_clusters', True)
    if type(consolidate) is not bool:
        raise ValueError('Choose whether source cluster workloads may share a DPC worker pool.')
    if type(count) is not int or not 2 <= count <= 32:
        raise ValueError('DPC management host count must be a whole number between 2 and 32.')
    if type(production) is not bool or type(live_migration) is not bool or type(rwx) is not bool:
        raise ValueError('DPC architecture options must be booleans.')
    result.update(platform='openshift_virtualization', mode='dedicated', pricebook=PRICEBOOK)
    result.setdefault('facts', {})['ha_required'] = True
    result.setdefault('answers', {})['platform'] = 'OpenShift Virtualization Engine; Kubernetes clusters run inside guest VMs.'
    old_nodes = {node['id']: deepcopy(node) for node in result.get('nodes', [])}
    old_generated = {ident for ident, entry in previous.get('nodes', {}).items() if entry.get('generated')}
    result['nodes'] = [node for node in result.get('nodes', []) if node['id'] not in old_generated]
    manual_edges = [edge for edge in result.get('edges', []) if not edge['id'].startswith((PREFIX, management.PREFIX))]
    meta = {'version': management.VERSION, 'profile': PROFILE, 'profile_version': VERSION,
            'target': 'openshift_virtualization', 'production': production,
            'infra_waiver': None, 'live_migration': live_migration, 'rwx': rwx,
            'dpc_options': {'management_host_count': count, 'consolidate_clusters': consolidate}, 'nodes': {}, 'placement': {},
            'management_placement': {}, 'licensing': {}, 'assumptions': [],
            'commercial_policy': {'currency': 'USD', 'source': 'user_supplied_planning',
                                  'host_scope': 'all worker and physical management hosts, including DR',
                                  'aap_scope': 'guest VMs only', 'approval_required': True}}
    result['management'] = meta
    profile = dpc_host_profile()
    edges = []
    catalog = items_for(PRICEBOOK)

    def add(zone, role, label, *, ordinal=1, sku='custom', quantity=1, logical=False, existing=None, quantity_basis=None, quantity_inputs=None):
        ident = existing['id'] if existing else PREFIX + zone.lower() + '-' + role.replace('_', '-') + '-' + str(ordinal)
        node = existing or {'id': ident, 'position': {'x': 1500 + len(meta['nodes']) % 4 * 280,
                                                     'y': len(meta['nodes']) // 4 * 180}, 'note': ''}
        if not existing and ident in old_nodes and ident not in old_generated:
            raise ValueError('A workload uses a reserved DPC platform identifier.')
        arch_role = {'internet': 'internet', 'firewall': 'firewall', 'ingress_load_balancer': 'load_balancer',
                     'dns': 'dns', 'logging': 'logging', 'backup': 'backup', 'pure_storage': 'storage',
                     'portworx': 'storage', 'kubernetes_guest': 'app'}.get(role, 'other')
        node.update(sku=sku, label=label[:120], quantity=quantity, zone=zone,
                    placement='dedicated', platform='openshift_virtualization', architecture_role=arch_role)
        default_segment = {'internet': 'internet', 'internet_circuit': 'internet', 'public_ip': 'internet',
                           'firewall': 'perimeter', 'threat_prevention': 'perimeter',
                           'ingress_load_balancer': 'partner_dmz', 'backup': 'backup',
                           'control_plane': 'management', 'infra': 'management', 'management_host': 'management',
                           'api_load_balancer': 'management', 'dns': 'management', 'certificates': 'management',
                           'bastion': 'management', 'monitoring': 'management', 'logging': 'management',
                           'image_deployment': 'management', 'registry': 'management'}.get(role, 'shared_services')
        # Platform role boundaries are part of the compiled target, including
        # when an older design put every service in shared_services.
        if role in ('internet', 'internet_circuit', 'public_ip', 'firewall', 'threat_prevention',
                    'ingress_load_balancer', 'backup', 'control_plane', 'infra', 'management_host',
                    'api_load_balancer', 'dns', 'certificates', 'bastion', 'monitoring', 'logging',
                    'image_deployment', 'registry'):
            node['security_zone'] = default_segment
        else:
            node.setdefault('security_zone', default_segment)
        node.pop('template_sku', None)
        node.pop('commitment_months', None)
        node['note'] = ('Logical allocation covered by the explicit DPC physical/service pool.' if logical
                        else catalog.get(sku, {}).get('price_basis', 'DPC service scope requires Product review.'))
        if role in ('worker', 'management_host'):
            node['note'] = profile['assumption']
        pos = old_nodes.get(ident, {}).get('position')
        if isinstance(pos, dict) and set(pos) == {'x', 'y'} and all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 20000 for v in pos.values()):
            node['position'] = deepcopy(pos)
        if not existing:
            result['nodes'].append(node)
        entry = {'role': role, 'generated': not bool(existing), 'cost_treatment': 'included' if logical else 'catalog'}
        entry['origin'] = _origin(node, role, requirement_ids=['node:' + node['id']] if existing else (),
                                  basis=quantity_basis or 'fixed platform dependency per active site', inputs=quantity_inputs)
        if role in ('worker', 'management_host'):
            entry['host_profile'] = deepcopy(profile)
        meta['nodes'][ident] = entry
        mapping = management._preserved_mapping(previous, result, node, role)
        if mapping and not logical and mapping['sku'] == sku and mapping['quantity'] == quantity:
            node['note'] = mapping['note']
            entry['product_mapping'] = mapping
        return node

    def link(source, target, label, kind='dependency'):
        if source['id'] == target['id']:
            return
        ident = PREFIX + hashlib.sha256((source['id'] + '|' + target['id'] + '|' + label).encode()).hexdigest()[:20]
        edges.append({'id': ident, 'source': source['id'], 'target': target['id'], 'label': label, 'kind': kind})

    zones = ['Primary'] + (['Recovery'] if result.get('recovery_region') or any(n['zone'] == 'Recovery' for n in result['nodes']) else [])
    for zone in zones:
        applications = [node for node in result['nodes'] if node['zone'] == zone]
        for node in applications:
            node['placement'] = 'dedicated'
        for index, cluster in enumerate(result.get('guest_clusters', [])):
            members = [node for node in applications if node['id'] in cluster.get('control_plane_ids', []) + cluster.get('worker_ids', [])]
            if not members:
                continue
            logical = add(zone, 'kubernetes_cluster', cluster.get('name', 'Kubernetes cluster') + ' · guest VMs',
                          ordinal=index + 1, logical=True)
            for member in members:
                link(logical, member, 'Kubernetes guest control plane' if member['id'] in cluster.get('control_plane_ids', []) else 'Kubernetes guest worker')
        # A container cluster consumes guest VMs inside OVE. Its customer-facing identity survives.
        clusters = [node for node in applications if not is_vm(node['sku']) and
                    re.search(r'\b(?:kubernetes|k8s)\b.*\bcluster\b', node['label'], re.I)]
        for cluster in clusters:
            cluster['label'] = 'Kubernetes cluster inside OVE guest VMs'
            meta['nodes'][cluster['id']] = {'role': 'kubernetes_cluster', 'generated': False, 'cost_treatment': 'included'}
            for tier, size in (('control', 'vm-m'), ('worker', 'vm-l')):
                existing_pool = next((n for n in applications if tier == 'worker' and 'kubernetes worker' in n['label'].lower()), None)
                guests = add(zone, 'kubernetes_guest', 'Kubernetes ' + tier + ' guest VMs',
                             ordinal=1 if tier == 'control' else 2, sku=size,
                             quantity=existing_pool['quantity'] if existing_pool else 3,
                             logical=True, existing=existing_pool)
                guests['note'] += ' Planning VM sizes and cluster distribution require confirmation; no native application containers on OVE.'
                link(cluster, guests, 'Runs inside guest VMs')
        workloads = management._workloads(result, zone)
        imported_records = {f'intake-{index + 1}': record for index, record in enumerate(result.get('workloads', []))}
        workload_nodes = {node['id']: node for node in result['nodes']}
        pools = {}
        for workload in workloads:
            node = workload_nodes[workload['id']]
            record = imported_records.get(node['id']) or imported_records.get(node.get('recovery_of'), {})
            pool = 'Consolidated' if consolidate else str(record.get('cluster_label') or 'Unassigned')
            pools.setdefault(pool, []).append(workload)
        if not pools:
            pools['Consolidated' if consolidate else 'Unassigned'] = []
        guest_nodes = [node for node in result['nodes'] if node['zone'] == zone and
                       (is_vm(node['sku']) or node.get('requirement_kind') == 'vm_capacity')]
        for node in guest_nodes:
            meta['nodes'].setdefault(node['id'], {'role': 'guest_allocation', 'generated': False, 'cost_treatment': 'included'})
        pool_plans = {label: placement.required_hosts(records, minimum=3 if production else 1, maximum=32,
                                                      failed_hosts=1 if production else 0, production=production, profile=profile)
                      for label, records in sorted(pools.items())}
        capacity = deepcopy(next(iter(pool_plans.values())))
        if len(pool_plans) > 1:
            capacity.update(host_count=sum(p['host_count'] for p in pool_plans.values()),
                            surviving_hosts=sum(p['surviving_hosts'] for p in pool_plans.values()),
                            failed_hosts=sum(p['failed_hosts'] for p in pool_plans.values()),
                            status='unknown' if any(p['status'] == 'unknown' for p in pool_plans.values()) else
                                   'violated' if any(p['status'] == 'violated' for p in pool_plans.values()) else 'satisfied',
                            placements=[dict(item, pool=label) for label, p in pool_plans.items() for item in p['placements']],
                            unplaced=[item for p in pool_plans.values() for item in p['unplaced']],
                            missing_sizing=[item for p in pool_plans.values() for item in p['missing_sizing']])
        capacity['pools'] = pool_plans
        capacity['consolidated'] = consolidate
        supplied_hosts = [node for node in applications if catalog.get(node['sku'], {}).get('family') == 'compute_dedicated']
        workers = []
        if supplied_hosts:
            for host in supplied_hosts:
                workers.append(add(zone, 'worker', host['label'], sku='dpc-host', quantity=host['quantity'], existing=host))
            capacity = placement.assess(workloads, sum(n['quantity'] for n in workers),
                                        failed_hosts=1 if production else 0, production=production, profile=profile)
            capacity['consolidated'] = consolidate
            if not consolidate and len(pools) > 1:
                capacity.update(status='unknown', note='Assign the existing physical hosts to source-labelled pools before isolated placement can be verified.')
        else:
            for label, pool_plan in pool_plans.items():
                suffix = '' if consolidate else ' · ' + label
                pool_id = hashlib.sha256(label.encode()).hexdigest()[:10]
                for index in range(1, pool_plan['host_count'] + 1):
                    worker = add(zone, 'worker', f'Dedicated worker {index}' + suffix,
                                 ordinal=index if consolidate else pool_id + '-' + str(index), sku='dpc-host',
                                 quantity_basis='one physical host in placement.required_hosts result',
                                 quantity_inputs={'pool': label, 'pool_host_count': pool_plan['host_count'],
                                                  'workload_ids': [record['id'] for record in pools[label]],
                                                  'failed_hosts': pool_plan['failed_hosts']})
                    meta['nodes'][worker['id']]['pool'] = label
                    workers.append(worker)
        meta['placement'][zone] = capacity
        managers = [add(zone, 'management_host', f'Dedicated management host {i}', ordinal=i, sku='dpc-host',
                        quantity_basis='one host in the configured dedicated management pool',
                        quantity_inputs={'management_host_count': count}) for i in range(1, count + 1)]
        control = [add(zone, 'control_plane', f'OVE control plane {i}', ordinal=i, sku='NTT-OCP-NODE-CP', logical=True) for i in range(1, 4)]
        infra = [add(zone, 'infra', f'OVE infrastructure {i}', ordinal=i, sku='NTT-OCP-NODE-INFRA', logical=True) for i in range(1, 4)]
        meta['management_placement'][zone] = {'status': 'satisfied' if count >= 3 else 'violated', 'host_count': count,
                                              'logical_control_planes': 3, 'logical_infra_nodes': 3,
                                              'finding': ('Two management hosts cannot guarantee control-plane quorum after either host fails. Confirm supported placement and failure domains.' if count == 2 else
                                                          'Three control-plane VMs are assigned to distinct management hosts; two remain after one host failure. Physical deployment is validated at acceptance.')}
        for i, node in enumerate(control + infra):
            link(node, managers[i % count], 'Proposed management placement')
        for cp in control:
            for worker in workers:
                link(cp, worker, 'Schedules guest VMs')

        def service(role, label, sku, quantity=1, match=None):
            existing = next((n for n in applications if match and match(n)), None)
            return add(zone, role, label, sku=sku, quantity=quantity, existing=existing)

        def is_internet(node):
            return node['sku'] in ('internet', 'dpc-internet') or (node['sku'] == 'custom' and node.get('architecture_role') == 'internet')

        internet_quantity = next((n['quantity'] for n in applications if is_internet(n)), 1)
        internet = service('internet', 'Internet connectivity', 'dpc-internet', internet_quantity, match=is_internet)
        circuit = service('internet_circuit', 'Internet access port', 'dpc-internet-circuit',
                          match=lambda n:n['sku'] == 'dpc-internet-circuit')
        firewall = service('firewall', 'Palo Alto virtual firewalls · HA pair', 'dpc-palo', 2,
                           match=lambda n:n.get('architecture_role') == 'firewall' or n['sku'] in ('firewall', 'dpc-palo'))
        ip_fact = 'dr_public_ips' if zone == 'Recovery' else 'allocated_public_ips'
        allocated_ips = result.get('facts', {}).get(ip_fact, 3)
        if type(allocated_ips) not in (int, float) or allocated_ips < 1 or allocated_ips > 10000 or int(allocated_ips) != allocated_ips:
            raise ValueError('DPC internet requires a positive whole-number public IP allocation.')
        public_ips = add(zone, 'public_ip', 'Public IPv4 allocation', sku='dpc-public-ip', quantity=int(allocated_ips),
                         quantity_basis='explicit public IP allocation or planning default: one NAT address and two spare addresses',
                         quantity_inputs={'input': ip_fact, 'allocated_public_ips': int(allocated_ips),
                            'planning_default': ip_fact not in result.get('facts', {}) or any(a.get('id')=='default:'+ip_fact and a.get('value')==allocated_ips for a in result.get('assumptions',[]))})
        threat = add(zone, 'threat_prevention', 'Palo Alto threat-prevention subscriptions', sku='dpc-palo-threat', quantity=firewall['quantity'],
                     quantity_basis='one threat-prevention subscription per virtual appliance',
                     quantity_inputs={'firewall_node_id': firewall['id'], 'appliance_count': firewall['quantity']})
        ingress = service('ingress_load_balancer', 'F5 virtual load balancers · HA pair', 'dpc-f5', 2,
                          match=lambda n:n.get('architecture_role') == 'load_balancer' or n['sku'] in ('lb', 'dpc-f5'))
        api = add(zone, 'api_load_balancer', 'OVE API virtual service on F5 HA pair', sku='dpc-f5')
        meta['nodes'][api['id']]['cost_treatment'] = 'included'
        meta['nodes'][api['id']]['covered_by'] = ingress['id']
        pure = service('pure_storage', 'Dedicated Pure Storage array', 'dpc-pure', match=lambda n:n['sku'] == 'dpc-pure')
        rubrik = service('backup', 'Dedicated Rubrik backup and recovery', 'dpc-rubrik',
                         match=lambda n:n['sku'] in ('backup', 'dpc-rubrik') or
                         (n['sku'] == 'custom' and n.get('architecture_role') == 'backup'))
        dns = service('dns', 'Management DNS', 'dpc-dns', match=lambda n:n['sku'] in ('NTT-NET-DNS', 'dpc-dns'))
        certs = add(zone, 'certificates', 'Certificate lifecycle', sku='dpc-certs')
        bastion = add(zone, 'bastion', 'Management bastion', sku='dpc-bastion')
        monitor = add(zone, 'monitoring', 'Management monitoring', sku='dpc-monitoring')
        logging = add(zone, 'logging', 'Management logging', sku='dpc-logging')
        images = add(zone, 'image_deployment', 'Image deployment service', sku='dpc-images')
        registry = add(zone, 'registry', 'Internal image registry', sku='dpc-registry')
        identity = add(zone, 'identity', 'Platform authentication and RBAC', logical=True)
        keys = add(zone, 'kms', 'Platform credentials and secrets recovery', logical=True)
        for component in (identity, keys):
            component['security_zone'] = 'management'
            component['note'] = 'Included platform configuration; external identity providers, HSM and customer-managed KMS require separate scope.'
            meta['nodes'][component['id']]['covered_by'] = control[0]['id']
            link(component, control[0], 'Platform configuration')
        registry_storage = add(zone, 'volume_allocation', 'Registry RWX storage · 1 TB allocation',
                               sku='file', logical=True)
        meta['nodes'][registry_storage['id']]['covered_by'] = pure['id']
        operations = service('operations', 'NTT-managed DPC operations', 'dpc-operations',
                             match=lambda n:n['sku'] in ('managed-platform', 'dpc-operations'))
        link(internet, firewall, 'Internet ingress', 'traffic')
        link(circuit, internet, 'Physical access and bandwidth allocation')
        link(firewall, public_ips, 'NAT and reserved public address allocation')
        link(firewall, threat, 'Threat-prevention entitlement')
        link(firewall, logging, 'Firewall security events', 'logging')
        link(firewall, operations, 'Managed security policy operations')
        link(registry, registry_storage, 'Registry persistent RWX storage')
        link(registry_storage, pure, 'Allocated Pure-backed volumes')
        link(images, registry, 'Approved deployment images')
        link(firewall, ingress, 'Permitted application traffic', 'traffic')
        link(api, ingress, 'Virtual service on HA pair')
        link(bastion, api, 'Administration', 'traffic')
        link(dns, api, 'API name resolution')
        link(dns, ingress, 'Application name resolution')
        link(certs, api, 'TLS certificates')
        link(certs, ingress, 'TLS certificates')
        for cp in control:
            link(api, cp, 'Control-plane API', 'traffic')
        guest_count = sum(node['quantity'] for node in guest_nodes)
        plans = licensing.dpc(sum(n['quantity'] for n in workers), count, guest_count)
        meta['licensing'][zone] = plans
        subscription_nodes = {}
        for key, plan in plans.items():
            if not plan['quantity']:
                continue
            subscription_nodes[key] = add(zone, 'portworx' if key == 'portworx' else key + '_subscription',
                                          catalog[plan['sku']]['name'], sku=plan['sku'], quantity=plan['quantity'],
                                          quantity_basis='licensing.dpc physical host or guest population',
                                          quantity_inputs={'physical_workers': sum(n['quantity'] for n in workers),
                                                           'physical_management_hosts': count, 'guest_vms': guest_count,
                                                           'metric': plan['unit']})
        imported = {f'intake-{index + 1}': record for index, record in enumerate(result.get('workloads', []))}
        guest_os_counts = {'windows': 0, 'rhel': 0, 'sles': 0, 'ubuntu': 0}
        for node in guest_nodes:
            record = imported.get(node['id']) or imported.get(node.get('recovery_of'), {})
            os_name = str(record.get('guest_os') or '').lower()
            if 'windows' in os_name:
                guest_os_counts['windows'] += node['quantity']
            if re.search(r'\brhel\b|red\s*hat', os_name):
                guest_os_counts['rhel'] += node['quantity']
            if 'suse' in os_name or 'sles' in os_name:
                guest_os_counts['sles'] += node['quantity']
            if 'ubuntu' in os_name:
                guest_os_counts['ubuntu'] += node['quantity']
        for family in ('sles', 'ubuntu'):
            if guest_os_counts[family]:
                support = add(zone, family+'_entitlement', catalog['dpc-'+family]['name'],
                              sku='dpc-'+family, quantity=guest_os_counts[family],
                              quantity_basis='imported guest OS family population',
                              quantity_inputs={'guest_count': guest_os_counts[family]})
                for node in guest_nodes:
                    record = imported.get(node['id']) or imported.get(node.get('recovery_of'), {})
                    if re.search('suse|sles' if family=='sles' else 'ubuntu', str(record.get('guest_os','')), re.I):
                        link(node, support, 'Guest support subscription')
        for key in ('windows', 'rhel'):
            if not guest_os_counts[key]:
                continue
            plan = (licensing.windows(sum(n['quantity'] for n in workers), profile=profile, guest_count=guest_os_counts[key])
                    if key == 'windows' else licensing.rhel(guest_os_counts[key]))
            plans[key] = plan
            entitlement = add(zone, key + '_entitlement', 'Windows Datacenter · planning coverage' if key == 'windows' else 'RHEL guest subscriptions',
                              sku=plan['sku'] if key == 'windows' else 'linux', quantity=plan['quantity'],
                              quantity_basis='licensing.' + key + ' guest OS population',
                              quantity_inputs={'guest_count': guest_os_counts[key], 'physical_workers': sum(n['quantity'] for n in workers),
                                               'metric': plan['unit']})
            entitlement['note'] = plan['finding'] + ' Guest OS entitlements are separate from OVE.'
            for node in workers if key == 'windows' else guest_nodes:
                link(node, entitlement, 'Guest operating-system entitlement')
        oracle_nodes = [node for node in applications if node.get('architecture_role') in ('database', 'service_host')
                        and re.search(r'\boracle\b', node.get('label', '') + ' ' + node.get('software', ''), re.I)]
        if oracle_nodes:
            plans['oracle'] = licensing.oracle(sum(n['quantity'] for n in workers), profile=profile)
            entitlement = add(zone, 'oracle_entitlement', 'Oracle entitlement · contract and core factor pending')
            entitlement['note'] = plans['oracle']['finding']
            for node in oracle_nodes:
                link(node, entitlement, 'Eligible worker migration-domain licensing')
        for host in workers + managers:
            for key in ('openshift', 'acm', 'portworx'):
                link(host, subscription_nodes[key], 'Planning subscription coverage')
            link(host, monitor, 'Metrics')
            link(host, logging, 'Audit logs', 'logging')
            link(host, rubrik, 'Protect host configuration', 'backup')
            link(host, operations, 'Managed operations')
        for service_node in (dns, certs, bastion, monitor, logging, images, registry):
            for host in managers:
                link(service_node, host, 'Dedicated management pool')
        for appliance in (firewall, ingress):
            for host in managers:
                link(appliance, host, 'Virtual appliance placement · confirm sizing')
        link(subscription_nodes['portworx'], pure, 'Persistent volume storage')
        link(pure, rubrik, 'Protection workflow · support evidence required', 'backup')
        for node in applications:
            if node['id'] in meta['nodes']:
                continue
            if node['sku'] in ('block', 'file') or catalog.get(node['sku'], {}).get('family') in ('storage_block', 'storage_file'):
                meta['nodes'][node['id']] = {'role': 'volume_allocation', 'generated': False,
                                           'cost_treatment': 'included', 'covered_by': pure['id']}
                link(node, pure, 'Allocated volumes · capacity and IOPS to confirm')
            elif node['sku'] in ('backup-repo', 'immutable'):
                meta['nodes'][node['id']] = {'role': 'backup_allocation', 'generated': False,
                                           'cost_treatment': 'included', 'covered_by': rubrik['id']}
                link(rubrik, node, 'Protected backup repository', 'backup')
        for node in guest_nodes:
            record = imported_records.get(node['id']) or imported_records.get(node.get('recovery_of'), {})
            pool = 'Consolidated' if consolidate else str(record.get('cluster_label') or 'Unassigned')
            for host in workers:
                if meta['nodes'][host['id']].get('pool', pool) != pool:
                    continue
                link(node, host, 'OVE placement pool')
            if not is_template_workload(result, node):
                link(ingress, node, 'Application ingress', 'traffic')
            link(node, subscription_nodes['portworx'], 'Persistent guest volumes')
            link(node, rubrik, 'Guest backup protection', 'backup')
            link(images, node, 'Deploy approved image')
            if 'aap' in subscription_nodes:
                link(node, subscription_nodes['aap'], 'Guest automation entitlement')
        # Capture requested allocations while compiling them, not while evaluating a saved BoM.
        for node in applications:
            entry = meta['nodes'].setdefault(node['id'], {'role': node.get('architecture_role', 'other'),
                                                         'generated': False, 'cost_treatment': 'catalog'})
            if 'origin' not in entry:
                record = imported_records.get(node['id']) or imported_records.get(node.get('recovery_of'), {})
                requirement = 'workload:' + record['id'] if record.get('id') else 'node:' + node['id']
                entry['origin'] = _origin(node, entry['role'], requirement_ids=[requirement],
                                          basis='requested catalog units from input allocation',
                                          inputs={'source_workload_id': record.get('id'), 'request_node_id': node['id']})
        meta['assumptions'].extend([
            {'id': 'dpc-host-' + zone.lower(), 'zone': zone, 'status': 'assumed', 'text': profile['assumption']},
            {'id': 'dpc-management-' + zone.lower(), 'zone': zone, 'status': 'assumed', 'text': meta['management_placement'][zone]['finding']},
            {'id': 'dpc-commercial-' + zone.lower(), 'zone': zone, 'status': 'assumed',
             'text': 'USD planning rates and floors require Product and Finance review. Pure/Rubrik capacity, appliance throughput, supported versions and CSP/CCSP hosted-service rights are unconfirmed.'},
        ])
    known = {node['id'] for node in result['nodes']}
    for graph_role in ('internet', 'firewall', 'ingress_load_balancer'):
        primary = next((n for n in result['nodes'] if n['zone']=='Primary' and meta['nodes'].get(n['id'],{}).get('role')==graph_role), None)
        recovery = next((n for n in result['nodes'] if n['zone']=='Recovery' and meta['nodes'].get(n['id'],{}).get('role')==graph_role), None)
        if primary and recovery and primary['id'] in result.get('recovery_plan', {}):
            recovery['recovery_of'] = primary['id']
            link(primary, recovery, 'Recovery configuration', 'replication')
    if 'workload_inputs' in result:
        result['workload_inputs'] = {key: value for key, value in result['workload_inputs'].items()
                                     if key in known or key not in old_generated}
    for graph_role, label, kind in (
        ('pure_storage', 'Planned storage replication · confirm method and RPO', 'replication'),
        ('backup', 'Backup copy policy · confirm retention', 'backup'),
        ('image_deployment', 'Approved image replication', 'replication'),
    ):
        primary = next((n for n in result['nodes'] if n['zone'] == 'Primary' and meta['nodes'].get(n['id'], {}).get('role') == graph_role), None)
        recovery = next((n for n in result['nodes'] if n['zone'] == 'Recovery' and meta['nodes'].get(n['id'], {}).get('role') == graph_role), None)
        if primary and recovery:
            link(primary, recovery, label, kind)
    manual_edges = [edge for edge in manual_edges if edge['source'] in known and edge['target'] in known]
    generated_pairs = {(edge['source'], edge['target']) for edge in edges}
    manual_edges = [edge for edge in manual_edges if not edge['id'].startswith('flow-')
                    or (edge['source'], edge['target']) not in generated_pairs]
    identities = {(edge['source'], edge['target'], edge['label']) for edge in manual_edges}
    result['edges'] = manual_edges + [edge for edge in edges if (edge['source'], edge['target'], edge['label']) not in identities]
    return management._refresh_attestations(result, previous)


def findings(solution):
    issues = []
    meta = solution.get('management', {})
    for zone, capacity in meta.get('management_placement', {}).items():
        if capacity['status'] != 'satisfied':
            issues.append({'key': 'management-placement-dpc-' + zone, 'message': zone + ': ' + capacity['finding'], 'level': 'blocking'})
    issues.append({'key': 'management-attestation-dpc-commercial', 'level': 'warning',
                   'message': 'Product/Finance: validate estimated prices, licence populations, supported vendor versions and NTT hosted-service entitlement before a binding offer.'})
    return issues
