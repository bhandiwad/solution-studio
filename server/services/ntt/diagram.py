"""Deterministic graph projections. Export is a design artifact, never a quote release."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from .management import FORBIDDEN, findings

PINNED_D2_VERSION = 'v0.9.0'
LAYOUTS = ('dagre', 'elk')
ASSETS = Path(__file__).with_name('data') / 'diagram_icons'
# Entries are local, reviewed assets. Node labels cannot choose a URL or file path.
ICON_MAP = {
    'openshift_virtualization': {'control_plane': 'openshift.svg', 'worker': 'server.svg', 'infra': 'server.svg',
                                'database': 'database.svg', 'storage': 'database.svg', 'odf': 'database.svg',
                                'app': 'virtual-machine.svg', 'monitoring': 'monitoring.svg',
                                'dns': 'network.svg', 'api_load_balancer': 'network.svg', 'ingress_load_balancer': 'network.svg',
                                'certificates': 'key.svg', 'management_host': 'server.svg',
                                'pure_storage': 'database.svg', 'portworx': 'database.svg',
                                'guest_allocation': 'virtual-machine.svg', 'kubernetes_guest': 'virtual-machine.svg',
                                'registry': 'server.svg'},
    'aws': {'app': 'aws-compute.svg', 'network': 'aws-network.svg', 'identity': 'aws-identity.svg',
            'keys': 'aws-keys.svg', 'logging': 'aws-logging.svg', 'backup': 'aws-backup.svg',
            'ingress_load_balancer': 'aws-load-balancer.svg'},
    'azure': {'app': 'azure-compute.svg', 'network': 'azure-network.svg', 'account': 'azure-account.svg',
              'keys': 'azure-keys.svg', 'logging': 'azure-logging.svg', 'backup': 'azure-backup.svg',
              'ingress_load_balancer': 'azure-load-balancer.svg', 'bastion': 'azure-bastion.svg'},
    'gcp': {'app': 'gcp-compute.svg', 'network': 'gcp-network.svg', 'keys': 'gcp-keys.svg',
            'identity': 'gcp-identity.svg', 'logging': 'gcp-logging.svg', 'egress': 'gcp-egress.svg',
            'ingress_load_balancer': 'gcp-load-balancer.svg'},
}
SHAPES = {'database': 'cylinder', 'storage': 'cylinder', 'odf': 'cylinder',
          'pure_storage': 'cylinder', 'portworx': 'cylinder',
          'worker': 'rectangle', 'control_plane': 'rectangle', 'infra': 'rectangle'}


class DiagramError(ValueError):
    pass


def lint(solution):
    issues = []
    def add(key, message):
        issues.append({'key': key, 'message': message, 'level': 'blocking'})
    nodes, edges = solution.get('nodes', []), solution.get('edges', [])
    if not isinstance(nodes, list) or not nodes or not isinstance(edges, list):
        add('graph-empty', 'Architecture requires explicit nodes and edges.')
        return issues
    ids = [n.get('id') for n in nodes]
    if any(not isinstance(ident, str) or not ident for ident in ids) or len(set(ids)) != len(ids):
        add('graph-node-ids', 'Every graph node must have a unique identifier.')
        return issues
    known, edge_ids = set(ids), set()
    for edge in edges:
        if edge.get('source') not in known or edge.get('target') not in known or edge.get('source') == edge.get('target'):
            add('graph-edge-' + str(edge.get('id', 'unknown')), 'Every graph edge must join two distinct existing nodes.')
        if not edge.get('id') or edge['id'] in edge_ids:
            add('graph-edge-ids', 'Every graph edge must have a unique identifier.')
        edge_ids.add(edge.get('id'))
    if FORBIDDEN.search(str(solution.get('platform', ''))):
        add('graph-forbidden-target', 'VMware is outside the supported target architecture.')
    for node in nodes:
        if any(FORBIDDEN.search(str(node.get(key, ''))) for key in ('sku', 'template_sku', 'platform', 'family')):
            add('graph-forbidden-' + node['id'], 'Remove the VMware-family component from the target graph.')
    metadata = solution.get('management', {}).get('nodes', {})
    for ident, item in metadata.items():
        if ident not in known:
            add('graph-metadata-' + ident, 'Management metadata must reference an existing graph node.')
        parent = item.get('parent')
        seen = {ident}
        while parent:
            if parent not in known or parent in seen:
                add('graph-parent-' + ident, 'Architecture containment must be acyclic and reference existing graph nodes.')
                break
            seen.add(parent)
            parent = metadata.get(parent, {}).get('parent')
    # A structurally valid architecture may still have unapproved sizing/licensing.
    # Those findings block release, while export stays an explicitly non-quote artifact.
    issues.extend(item for item in findings(solution)
                  if not item['key'].startswith(('management-entitlement-', 'management-placement-', 'management-attestation-')))
    return issues


def _require_valid(solution):
    problems = lint(solution)
    if problems:
        raise DiagramError('Architecture lint failed: ' + '; '.join(item['message'] for item in problems[:10]))


def _label(value):
    # D2 quoted-string syntax escapes all structural characters and control bytes.
    return json.dumps(str(value).replace('\r', ' ').replace('\n', ' ')[:220], ensure_ascii=False)


def _keys(solution):
    return {n['id']: 'n_' + hashlib.sha256(n['id'].encode()).hexdigest()[:20] for n in solution['nodes']}


def to_d2(solution):
    _require_valid(solution)
    keys = _keys(solution)
    metadata = solution['management']['nodes']
    node_map = {n['id']: n for n in solution['nodes']}
    target = solution['management']['target']
    children = {}
    for ident in sorted(node_map):
        children.setdefault(metadata.get(ident, {}).get('parent'), []).append(ident)
    def path(ident):
        parent = metadata.get(ident, {}).get('parent')
        return path(parent) + '.' + keys[ident] if parent else keys[ident]
    lines = ['direction: right', 'vars: { d2-config: { sketch: false } }']
    def emit(ident, indent=''):
        node = node_map[ident]
        info = metadata.get(ident, {})
        role = info.get('role', node.get('architecture_role', 'other'))
        label = f"{node['label']} × {node['quantity']}"
        label += ' · Recovery' if node.get('zone') == 'Recovery' else ''
        lines.append(indent + keys[ident] + ': ' + _label(label) + ' {')
        lines.append(indent + '  shape: ' + SHAPES.get(role, 'rectangle'))
        lines.append(indent + '  style.fill: "' + ('#edf5ff' if role in ('account', 'network') else '#f3f4f6' if children.get(ident) else '#ffffff') + '"')
        icon = ICON_MAP.get(target, {}).get(role)
        if icon and (ASSETS / icon).is_file():
            lines.append(indent + '  icon: ' + _label(str(ASSETS / icon)))
        for child in children.get(ident, []):
            emit(child, indent + '  ')
        lines.append(indent + '}')
    for ident in children.get(None, []):
        emit(ident)
    for edge in sorted(solution['edges'], key=lambda e: e['id']):
        lines.append(f"{path(edge['source'])} -> {path(edge['target'])}: {_label(edge.get('label', ''))}")
    return '\n'.join(lines) + '\n'


def to_mermaid(solution):
    """Text-only diff projection of exactly the same graph IDs and relationships."""
    _require_valid(solution)
    keys = _keys(solution)
    def escape(text):
        return str(text).replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;').replace('>', '&gt;').replace('\n', ' ').replace('\r', ' ')
    lines = ['flowchart LR']
    lines.extend(f'  {keys[n["id"]]}["{escape(n["label"])} × {n["quantity"]}"]' for n in sorted(solution['nodes'], key=lambda n: n['id']))
    lines.extend(f'  {keys[e["source"]]} -->|"{escape(e.get("label", ""))}"| {keys[e["target"]]}' for e in sorted(solution['edges'], key=lambda e: e['id']))
    return '\n'.join(lines) + '\n'


def render_svg(source, *, binary=None, layout='elk', timeout=30, compact=False):
    """The renderer receives only generated source, a fixed layout, and a minimal env."""
    if layout not in LAYOUTS:
        raise DiagramError('Only open-source dagre and elk layouts are supported.')
    if len(source.encode()) > 2_000_000:
        raise DiagramError('Architecture exceeds the renderer input limit.')
    executable = binary or shutil.which('d2')
    if not executable:
        raise DiagramError('D2 renderer is not installed. Install the pinned open-source D2 v0.9.0 CLI.')
    with tempfile.TemporaryDirectory(prefix='ntt-d2-') as directory:
        input_path, output_path = Path(directory) / 'architecture.d2', Path(directory) / 'architecture.svg'
        input_path.write_text(source, encoding='utf-8')
        env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': directory, 'TMPDIR': directory, 'LANG': 'C.UTF-8'}
        try:
            version = subprocess.run([str(executable), 'version'], capture_output=True, text=True,
                                     timeout=5, check=True, env=env).stdout.strip()
            if version != PINNED_D2_VERSION:
                raise DiagramError('D2 renderer version differs from the pinned v0.9.0 release.')
            spacing = ['--dagre-nodesep', '20', '--dagre-edgesep', '5'] if compact and layout == 'dagre' else []
            subprocess.run([str(executable), '--layout', layout, '--theme', '0', '--pad', '30', *spacing, str(input_path), str(output_path)],
                           capture_output=True, text=True, timeout=timeout, check=True, env=env)
        except (subprocess.SubprocessError, OSError) as exc:
            raise DiagramError('D2 could not render this validated architecture. No quote or release was produced.') from exc
        if not output_path.is_file() or output_path.stat().st_size > 10_000_000:
            raise DiagramError('D2 produced no SVG or exceeded the export size limit.')
        svg = output_path.read_text(encoding='utf-8')
        try:
            root = ET.fromstring(svg)
        except ET.ParseError as exc:
            raise DiagramError('D2 returned an invalid SVG.') from exc
        if root.tag.rsplit('}', 1)[-1] != 'svg':
            raise DiagramError('Renderer output is not an SVG document.')
        # This is a downloadable artifact. Reject active content even if a renderer changes.
        for element in root.iter():
            if element.tag.rsplit('}', 1)[-1] in ('script', 'foreignObject'):
                raise DiagramError('Renderer output contains unsupported active content.')
            if any(key.lower().startswith('on') for key in element.attrib):
                raise DiagramError('Renderer output contains an event handler.')
        return svg


def export(solution, *, binary=None, layout='elk'):
    source = to_d2(solution)
    return {'format': 'architecture', 'is_quote': False, 'released': False,
            'renderer': 'd2-' + PINNED_D2_VERSION, 'layout': layout,
            'graph_sha256': hashlib.sha256(json.dumps({'nodes': sorted(solution['nodes'], key=lambda n: n['id']),
                                                     'edges': sorted(solution['edges'], key=lambda e: e['id']),
                                                     'management': solution['management']}, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
            'd2': source, 'mermaid': to_mermaid(solution), 'svg': render_svg(source, binary=binary, layout=layout)}
