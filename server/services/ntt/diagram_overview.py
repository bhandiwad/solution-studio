"""Compact proposal projection with traceable membership, never a second design."""
from collections import defaultdict
from hashlib import sha256
import json

from . import diagram
from .catalog import BY_ID, is_vm

VERSION = 'ntt-architecture-overview-v1'
ENVIRONMENTS = {'production': 'Production', 'nonproduction': 'Non-production',
                'template': 'VM templates', 'unknown': 'Unclassified workloads'}
MANAGEMENT = {'control_plane', 'infra', 'management_host', 'api_load_balancer', 'dns', 'certificates',
              'bastion', 'identity', 'keys', 'monitoring', 'logging', 'image_deployment', 'registry', 'operations',
              'openshift_subscription', 'ove_subscription', 'acm_subscription', 'aap_subscription',
              'windows_entitlement', 'rhel_entitlement', 'oracle_entitlement'}
LABELS = {'internet': 'Internet', 'firewall': 'Firewall', 'load_balancer': 'Load balancer',
          'foundation': 'Compute foundation', 'management': 'Management plane', 'storage': 'Storage',
          'protection': 'Backup & recovery', 'network': 'Network boundaries', 'data': 'Data services',
          'operations': 'NTT operations', 'compute': 'Compute services', 'other': 'Other services'}
COLORS = {'management': '#e8f2ff', 'foundation': '#edf3fa', 'workloads': '#eaf7f1',
          'storage': '#f2edfa', 'protection': '#fff4df', 'firewall': '#e8f6f2'}


def _source_workload(solution, node):
    ident = node.get('recovery_of') or node['id']
    workloads = solution.get('workloads', [])
    explicit = next((workload for workload in workloads if workload.get('node_id') == ident), None)
    if explicit is not None:
        return explicit
    if ident.startswith('intake-') and ident[7:].isdigit():
        index = int(ident[7:]) - 1
        if 0 <= index < len(workloads):
            return workloads[index]
    return None


def _group(solution, node):
    metadata = solution.get('management', {}).get('nodes', {}).get(node['id'], {})
    role = metadata.get('role') or node.get('architecture_role') or ''
    item = BY_ID.get(node.get('sku'), {})
    family, category = item.get('family', ''), item.get('category', '').lower()
    source = _source_workload(solution, node)
    if role == 'worker':
        return 'foundation', ''
    if role in MANAGEMENT:
        return 'management', ''
    if source is not None or is_vm(node.get('sku')) or node.get('requirement_kind') == 'vm_capacity':
        environment = source.get('environment', 'unknown') if source is not None else ''
        environment = environment if environment in ENVIRONMENTS else 'unknown' if source is not None else ''
        return 'workloads', environment
    if role == 'internet' or node.get('sku') in ('internet', 'dpc-internet'):
        return 'internet', ''
    if role == 'firewall' or category == 'security' and role not in MANAGEMENT:
        return 'firewall', ''
    if role in ('ingress_load_balancer', 'load_balancer') or node.get('sku') == 'lb':
        return 'load_balancer', ''
    if role in ('storage', 'pure_storage', 'portworx', 'volume_allocation', 'odf') or category == 'storage':
        return 'storage', ''
    if role in ('backup', 'backup_allocation', 'replication', 'dr') or category in ('protection', 'backup', 'dr'):
        return 'protection', ''
    if role in ('network', 'account', 'app_subnet', 'data_subnet', 'management_subnet', 'egress', 'dmz') or category == 'network':
        return 'network', ''
    if role in ('database', 'messaging', 'cache', 'service_host') or category in ('database', 'messaging', 'analytics'):
        return 'data', ''
    if family == 'managed_service' or category == 'managed services':
        return 'operations', ''
    if category in ('compute', 'gpu'):
        return 'compute', ''
    if metadata.get('generated'):
        return 'management', ''
    return 'other', ''


def project(solution):
    """Partition every saved node once and account for every saved edge once."""
    diagram._require_valid(solution)
    groups, membership = {}, {}
    nodes = {node['id']: node for node in solution['nodes']}
    for node in sorted(solution['nodes'], key=lambda row: row['id']):
        role, environment = _group(solution, node)
        site = node.get('zone', 'Primary')
        key = (site, role, environment)
        ident = 'g_' + sha256(json.dumps(key).encode()).hexdigest()[:20]
        if ident not in groups:
            groups[ident] = {'id': ident, 'site': site, 'role': role, 'environment': environment,
                            'label': ENVIRONMENTS.get(environment, 'Application workloads') if role == 'workloads' else LABELS[role],
                            'member_ids': [], 'internal_edge_ids': []}
        groups[ident]['member_ids'].append(node['id'])
        membership[node['id']] = ident
    relationships = {}
    for edge in sorted(solution['edges'], key=lambda row: row['id']):
        source, target = membership[edge['source']], membership[edge['target']]
        if source == target:
            groups[source]['internal_edge_ids'].append(edge['id'])
            continue
        key = (source, target)
        if key not in relationships:
            relationships[key] = {'id': 'r_' + sha256(json.dumps(key).encode()).hexdigest()[:20],
                                  'source': source, 'target': target, 'edge_ids': [], 'kinds': []}
        relationship = relationships[key]
        relationship['edge_ids'].append(edge['id'])
        kind = edge.get('kind', 'dependency')
        if kind not in relationship['kinds']:
            relationship['kinds'].append(kind)
    for group in groups.values():
        members = [nodes[ident] for ident in group['member_ids']]
        group['component_count'] = len(members)
        group['workload_count'] = sum(node['quantity'] for node in members) if group['role'] == 'workloads' else None
        group['host_count'] = sum(node['quantity'] for node in members) if group['role'] == 'foundation' else None
        group['components'] = [{'id': node['id'], 'label': node['label'], 'quantity': node['quantity']} for node in members]
        group['details'] = _details(solution, group, members)
    for link in relationships.values():
        source, target = groups[link['source']]['role'], groups[link['target']]['role']
        link['displayed'] = bool(set(link['kinds']) & {'traffic', 'replication'} or
                                 source == 'workloads' and target in {'foundation', 'storage', 'protection', 'operations'} or
                                 (source, target) in {('management', 'foundation'), ('storage', 'protection')})
    connected = {ident for link in relationships.values() if link['displayed'] for ident in (link['source'], link['target'])}
    # An existing peripheral service remains connected when the original graph has a link.
    # Keep the full, directed relation set in metadata and the proposal appendix.
    for ident in sorted(groups):
        if ident not in connected:
            options = sorted((link for link in relationships.values() if ident in (link['source'], link['target'])), key=lambda link: link['id'])
            if options:
                options[0]['displayed'] = True
                connected.update((options[0]['source'], options[0]['target']))
    coverage = {'nodes': len(nodes), 'edges': len(solution['edges']), 'groups': len(groups),
                'relationships': len(relationships),
                'internal_edges': sum(len(group['internal_edge_ids']) for group in groups.values()),
                'aggregated_edges': sum(len(link['edge_ids']) for link in relationships.values()),
                'displayed_relationships': sum(link['displayed'] for link in relationships.values()),
                'displayed_edges': sum(len(link['edge_ids']) for link in relationships.values() if link['displayed']),
                'detail_edges': sum(len(link['edge_ids']) for link in relationships.values() if not link['displayed'])}
    digest = sha256(json.dumps({'nodes': sorted(solution['nodes'], key=lambda n: n['id']),
                               'edges': sorted(solution['edges'], key=lambda e: e['id']),
                               'management': solution['management'], 'workloads': solution.get('workloads', [])}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'version': VERSION, 'is_quote': False, 'released': False, 'graph_sha256': digest,
            'groups': sorted(groups.values(), key=lambda group: (group['site'], group['role'], group['environment'])),
            'relationships': sorted(relationships.values(), key=lambda link: link['id']), 'coverage': coverage}


def _details(solution, group, members):
    if group['role'] == 'workloads':
        return f"{group['workload_count']} VM instances"
    if group['role'] == 'foundation':
        return f"{group['host_count']} dedicated worker hosts"
    if group['role'] == 'management':
        roles = defaultdict(int)
        for node in members:
            roles[solution['management']['nodes'].get(node['id'], {}).get('role', '')] += node['quantity']
        counts = [f'{roles[role]} {label}' for role, label in (('control_plane', 'control'), ('infra', 'infra')) if roles[role]]
        services = [label for role, label in (('dns', 'DNS'), ('bastion', 'admin'), ('monitoring', 'metrics'), ('logging', 'logs')) if roles[role]]
        return '\n'.join(part for part in (f"{roles['management_host']} management hosts" if roles['management_host'] else '', ' · '.join(counts), ' · '.join(services)) if part)
    names = {'dpc-palo': 'Palo Alto VM-Series', 'dpc-f5': 'F5 BIG-IP VE',
             'dpc-pure': 'Pure Storage', 'dpc-rubrik': 'Rubrik', 'dpc-portworx': 'Portworx'}
    labels = list(dict.fromkeys(names.get(node.get('sku'), node['label']) for node in members))
    if group['role'] in ('firewall', 'load_balancer') and any('HA pair' in node['label'] for node in members):
        labels.append('HA pair')
    return '\n'.join(label[:72] for label in labels[:2]) + (f"\n+ {len(labels)-2} components" if len(labels) > 2 else '')


def to_d2(projection):
    """Fixed, open-source layout settings; labels cannot introduce drawing syntax."""
    lines = ['direction: down', 'vars: { d2-config: { sketch: false } }']
    multiple_sites = len({group['site'] for group in projection['groups']}) > 1
    for group in projection['groups']:
        label = group['label'] + ('\n' + group['site'] if multiple_sites else '') + ('\n' + group['details'] if group['details'] else '')
        lines.extend([group['id'] + ': ' + json.dumps(label, ensure_ascii=False) + ' {',
                      '  shape: rectangle', '  style.font-size: 24',
                      '  style.fill: "' + COLORS.get(group['role'], '#ffffff') + '"',
                      '  style.border-radius: 10', '}'])
    for relationship in projection['relationships']:
        if not relationship['displayed']:
            continue
        color = '#0082b3' if 'traffic' in relationship['kinds'] else '#99aabb'
        lines.append(f"{relationship['source']} -> {relationship['target']}: {{ style.stroke: \"{color}\" }}")
    return '\n'.join(lines) + '\n'


def export(solution, *, binary=None, layout='dagre'):
    projection = project(solution)
    source = to_d2(projection)
    return {**projection, 'renderer': 'd2-' + diagram.PINNED_D2_VERSION, 'layout': layout,
            'd2': source, 'svg': diagram.render_svg(source, binary=binary, layout=layout, compact=True)}
