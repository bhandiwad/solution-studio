"""Deterministic discussion proposals from saved server-calculated deal data.

This export does not grant an approval, release a quote, or substitute public
service descriptions for the customer's signed NTT service schedule.
"""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from html import escape
import base64
import xml.etree.ElementTree as ET

VERSION = 'ntt-proposal-2026-10-16-v1'
CATEGORIES = ('Compute', 'Storage', 'Network', 'Security', 'Backup & DR',
              'Database & Middleware', 'Platform & Licences', 'Managed Services',
              'Professional Services', 'Other / Product Review')
SOURCES = [
    {'title': 'NTT DATA · Managed Private Cloud Services', 'url': 'https://services.global.ntt/-/media/ntt/global/insights-and-resources/data-sheets/managed-private-cloud-services-datasheet.pdf?rev=960b3a4555714b9bbd124eb8067b3054', 'scope': 'Public service structure: platform management, service design, backup and DR, responsibilities and service levels. Customer-specific contract terms take precedence.'},
    {'title': 'NTT DATA · Cloud contracting framework', 'url': 'https://www.nttdata.com/en-ca/contracts/saas-and-cloud-services---united-states', 'scope': 'Public document hierarchy: local Cloud Solutions Agreement, service description and customer-specific statement of work. Not an India contract.'},
    {'title': 'NTT DATA India · Managed Public Cloud', 'url': 'https://services.global.ntt/en-in/services-and-products/multicloud-as-a-service-india/managed-public-cloud',
     'scope': 'India product description; advertised service levels apply to the named offering, not automatically to this solution.'},
    {'title': 'NTT DATA UK · Cloud Managed Service definition', 'url': 'https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-14/documents/92500/305021333126352-service-definition-document-2024-04-25-1112.pdf',
     'scope': 'UK service structure reference: operating scope, customer responsibilities and commercial arrangements. Not an India contract.'},
    {'title': 'NTT DATA · Service-level agreement library', 'url': 'https://services.global.ntt/en-us/legal/sla',
     'scope': 'Service-specific Americas agreements; applicability and the India contracting entity must be confirmed.'},
]


def _display_label(value):
    labels = {'dedicated': 'Dedicated environment', 'shared': 'Shared environment', 'hybrid': 'Hybrid environment',
              'openshift_virtualization': 'NTT Dedicated Private Cloud', 'aws': 'Amazon Web Services',
              'azure': 'Microsoft Azure', 'gcp': 'Google Cloud'}
    if value is None or value == '':
        return 'To be confirmed'
    if value in labels:
        return labels[value]
    acronyms = {'rpo': 'RPO', 'rto': 'RTO', 'dr': 'DR', 'ha': 'HA', 'vm': 'VM', 'vms': 'VMs',
                'db': 'DB', 'dns': 'DNS', 'api': 'API', 'os': 'OS', 'sla': 'SLA', 'cpu': 'CPU',
                'vcpu': 'vCPU', 'gpu': 'GPU', 'sso': 'SSO', 'siem': 'SIEM'}
    return ' '.join(acronyms.get(word.lower(), word.capitalize() if index == 0 else word.lower())
                    for index, word in enumerate(str(value).replace('_', ' ').split()))


def commercial_category(item=None, node=None):
    item, node = item or {}, node or {}
    family, category = str(item.get('family', '')).lower(), str(item.get('category', '')).lower()
    if family.startswith('compute') or category in ('compute', 'gpu'):
        return 'Compute'
    if family.startswith('storage') or category == 'storage':
        return 'Storage'
    if family in ('backup', 'dr') or category in ('protection', 'backup', 'dr', 'backup & dr'):
        return 'Backup & DR'
    if family == 'network' or category == 'network':
        return 'Network'
    if family == 'security' or category == 'security':
        return 'Security'
    if family == 'managed_service' or category == 'managed services':
        return 'Managed Services'
    if family == 'professional_service' or category in ('services', 'professional services'):
        return 'Professional Services'
    if family in ('database', 'messaging', 'cache', 'analytics') or category in ('database', 'messaging', 'analytics'):
        return 'Database & Middleware'
    if 'licen' in family or family.startswith('openshift') or category in ('platform', 'licenses', 'licences'):
        return 'Platform & Licences'
    role = node.get('architecture_role') or node.get('requirement_kind')
    if role in ('app', 'guest_allocation', 'kubernetes_guest', 'control_plane', 'infra', 'worker', 'management_host'):
        return 'Compute'
    if role in ('storage', 'volume_allocation', 'pure_storage', 'portworx', 'odf'):
        return 'Storage'
    if role in ('database', 'cache', 'messaging', 'service_host'):
        return 'Database & Middleware'
    if role in ('firewall', 'waf', 'certificates', 'bastion', 'identity', 'keys'):
        return 'Security'
    if role in ('backup', 'backup_allocation', 'dr', 'replication'):
        return 'Backup & DR'
    if role in ('network', 'internet', 'dns', 'ingress_load_balancer', 'api_load_balancer', 'egress'):
        return 'Network'
    return 'Other / Product Review'


def _money(value):
    if value is None:
        return None
    return str(Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


def _description(item):
    spec = str(item.get('spec', '') or '').strip()
    if spec.startswith('{') and (item.get('cpu') or item.get('memory')):
        return ' · '.join(f'{item[key]} {unit}' for key, unit in (('cpu', 'vCPU'), ('memory', 'GiB RAM')) if item.get(key))
    return spec


def build(deal):
    """Accept the authorized public deal representation, never browser pricing."""
    solution, pricing = deal['solution'], deal['pricing']
    catalog = {item['id']: item for item in deal.get('catalog', [])}
    price_lines = {line['node']: line for line in pricing.get('lines', [])}
    metadata = solution.get('management', {}).get('nodes', {})
    groups = {category: {'category': category, 'lines': [], 'monthly': Decimal(0), 'setup': Decimal(0), 'unpriced': 0, 'included': 0} for category in CATEGORIES}
    all_rows = []
    for node in solution.get('nodes', []):
        item, line = catalog.get(node['sku'], {}), price_lines.get(node['id'])
        included = metadata.get(node['id'], {}).get('cost_treatment') == 'included'
        category = commercial_category(item, node)
        status = 'included' if included else 'unpriced' if line is None else 'estimated' if line.get('estimated') or item.get('status') == 'estimated' else 'priced'
        row = {'id': node['id'], 'name': node['label'], 'sku': item.get('sku') or node.get('template_sku') or node['sku'],
               'configuration': _description(item), 'quantity': node['quantity'], 'unit': item.get('unit', 'To be confirmed'),
               'zone': node.get('zone', 'Primary'), 'placement': node.get('placement') or item.get('tenancy') or solution.get('mode'),
               'commitment_months': node.get('commitment_months', 0), 'category': category, 'status': status,
               'one_time': bool((line or item).get('one_time')), 'unit_price': _money(line['unit_price']) if line and not included else None,
               'total': '0.00' if included else _money(line['total']) if line else None,
               'note': node.get('note', ''), 'software': node.get('software'), 'currency': pricing.get('currency', 'INR')}
        group = groups[category]; group['lines'].append(row); all_rows.append(row)
        if included:
            group['included'] += 1
        elif line is None:
            group['unpriced'] += 1
        else:
            group['setup' if row['one_time'] else 'monthly'] += Decimal(str(line['total']))
    nonempty = [{**group, 'monthly': _money(group['monthly']), 'setup': _money(group['setup'])} for group in groups.values() if group['lines']]
    facts, answers = solution.get('facts', {}), solution.get('answers', {})
    def target(key, suffix, answer=None):
        value = facts.get(key)
        return (str(value) + suffix) if value is not None else answers.get(answer or key) or 'To be confirmed'
    recovery = [node for node in solution.get('nodes', []) if node.get('zone') == 'Recovery']
    zones = []
    for name in dict.fromkeys(node.get('zone', 'Primary') for node in solution.get('nodes', [])):
        nodes = [node for node in solution['nodes'] if node.get('zone', 'Primary') == name]
        zones.append({'name': name, 'region': solution.get('recovery_region') if name == 'Recovery' else solution.get('region'),
                      'components': [{'id': n['id'], 'name': n['label'], 'quantity': n['quantity'], 'role': n.get('architecture_role') or metadata.get(n['id'], {}).get('role', '')} for n in nodes]})
    node_names = {node['id']: node['label'] for node in solution.get('nodes', [])}
    edges = [{'source': node_names.get(e['source'], e['source']), 'target': node_names.get(e['target'], e['target']), 'kind': e.get('kind', 'dependency'), 'label': e.get('label', '')} for e in solution.get('edges', [])]
    pending = [str(role).replace('_', ' ').title() for role in deal.get('pending', [])]
    assumptions = []
    for item in deal.get('assumptions', []) + solution.get('assumptions', []) + solution.get('management', {}).get('assumptions', []):
        value = item if isinstance(item, str) else item.get('text') or item.get('label') or item.get('finding') or item.get('note')
        if value and value not in assumptions:
            assumptions.append(value)
    findings = [{'name': row.get('name') or row.get('key', 'Design check'), 'finding': ' '.join(filter(None,[row.get('finding') or row.get('message', ''),*[i['reason'] for i in row.get('assurance',{}).get('issues',[])]])), 'owner': row.get('owner') or 'Solution Architect'}
                for row in deal.get('checks', []) + deal.get('rule_results', []) if not row.get('disposition') and (row.get('level') == 'blocking' or row.get('severity') == 'blocking' and row.get('gate_status',row.get('status')) in ('unknown', 'violated'))]
    from .proposal_policy import condition_register
    proposal_conditions = condition_register(deal.get('rule_results', []), deal.get('checks', []))
    managed = [row for row in all_rows if row['category'] == 'Managed Services']
    terms = [
        ('Contracting entity & documents', 'Legal', 'Confirm the NTT legal entity and governing MSA, service schedule, order form and document precedence.'),
        ('Price validity & payment', 'Sales / Finance', 'Confirm offer validity, invoice cycle, payment due date, currency, FX treatment and purchase-order requirements.'),
        ('Discount & commitment', 'Finance', f"Requested discount: {solution.get('discount', 0)}%. Confirm approval, reservation eligibility, renewal and early-exit obligations."),
        ('SLA measurement & service credits', 'Delivery / Legal', 'Confirm the eligible service, measurement point, maintenance exclusions, claim process, credit schedule and maximum remedy.'),
        ('Liability & indemnities', 'Legal', 'Confirm negotiated liability caps, excluded losses, indemnities and applicable law; no limits are asserted in this proposal.'),
        ('Data protection & security', 'Security / Legal', 'Confirm data processing, residency, access control, incident notification, audit and subcontractor obligations.'),
        ('Change, exit & transition', 'Delivery / Legal', 'Confirm change control, termination, data return/deletion and transition assistance.'),
    ]
    platform = _display_label(solution.get('platform'))
    scope_summary = f"Proposed {platform} in {solution.get('region') or 'a location to be confirmed'}."
    if solution.get('workloads'):
        scope_summary += f" The design includes {len(solution['workloads'])} imported workloads."
    if recovery:
        scope_summary += f" Recovery infrastructure is included in {solution.get('recovery_region') or 'a location to be confirmed'}; the protected scope is defined in the architecture and service schedule."
    else:
        scope_summary += " No recovery environment is included in this revision."
    decisions = []
    for role, record in sorted(deal.get('approvals', {}).items()):
        assignment = record.get('assignment') or {}
        actor = record.get('actor')
        reviewer = assignment.get('name') if actor and actor == assignment.get('user_id') else actor
        decisions.append({'role': _display_label(role), 'status': _display_label(record.get('status')),
                          'reviewer': reviewer or assignment.get('name') or 'Unassigned',
                          'decided_at': record.get('decided_at') or 'Pending',
                          'solution_revision': record.get('solution_revision'), 'note': record.get('note', '')})
    return {'version': VERSION, 'artifact_type': 'draft_proposal', 'is_quote': False, 'status': 'Discussion draft',
        'disclaimer': 'Draft solution proposal for discussion. It is not an issued quote or an acceptance of contractual terms. Commercial release and CPQ reconciliation remain separate controlled actions.',
        'reference': 'NTT-' + str(deal['id'])[:8].upper() + '-R' + str(deal['revision']), 'revision': deal['revision'],
        'updated_at': deal.get('updated_at'), 'title': solution['name'], 'customer': deepcopy(deal.get('customer', {})),
        'executive_summary': scope_summary,
        'environment': {'mode': solution.get('mode'), 'platform': solution.get('platform') or 'To be confirmed', 'primary_region': solution.get('region'),
                        'recovery_region': solution.get('recovery_region') if recovery else None, 'term_months': solution.get('term')},
        'rfp_response': deepcopy(solution.get('rfp')),
        'requirements': [{'name': _display_label(key), 'value': str(value)} for key, value in answers.items() if value],
        'architecture': {'zones': zones, 'relationships': edges, 'node_count': len(node_names), 'edge_count': len(edges)},
        'commercials': {'currency': pricing.get('currency', 'INR'), 'pricebook': pricing.get('pricebook'), 'complete': bool(pricing.get('complete')),
                        'monthly': _money(pricing['monthly']), 'setup': _money(pricing['setup']), 'contract': _money(pricing['contract']),
                        'term_months': solution.get('term'), 'requested_discount_percent': solution.get('discount', 0),
                        'estimated_lines': sum(row['status'] == 'estimated' for row in all_rows), 'unpriced_lines': sum(row['status'] == 'unpriced' for row in all_rows),
                        'tax_note': 'Amounts exclude taxes. Tax applicability and rates require Finance confirmation.'},
        'bom': nonempty,
        'service_levels': [
            {'measure': 'Availability', 'target': target('availability_percent', '%', 'sla'), 'basis': 'Requested design target; service boundary and SLA measurement to be agreed.', 'owner': 'Solution Architect / Delivery'},
            {'measure': 'Recovery point objective', 'target': target('rpo_minutes', ' minutes', 'rpo'), 'basis': 'Requested recovery target; measured replication and protected-workload scope require validation.', 'owner': 'Solution Architect / Delivery'},
            {'measure': 'Recovery time objective', 'target': target('rto_minutes', ' minutes', 'rto'), 'basis': 'Requested restore target; dependency startup and recovery testing require validation.', 'owner': 'Delivery'},
            {'measure': 'Support coverage', 'target': answers.get('management') or 'NTT managed; coverage hours to be confirmed', 'basis': 'Managed-service scope and incident response matrix require an approved service schedule.', 'owner': 'Delivery'},
            {'measure': 'Incident response & restoration', 'target': 'Priority matrix to be agreed', 'basis': 'P1–P4 definitions, response targets, escalation and service restoration targets remain uncommitted.', 'owner': 'Delivery'},
            {'measure': 'Service credits', 'target': 'To be agreed', 'basis': 'No automatic credit percentages, claim windows or liability caps are assumed.', 'owner': 'Legal / Finance'},
        ],
        'managed_services': {'status': 'Proposed operating scope; Delivery sign-off required', 'catalog_lines': [{'name': row['name'], 'sku': row['sku'], 'status': row['status']} for row in managed],
            'responsibilities': [
                {'activity': 'Platform monitoring and incident handling', 'ntt': 'Proposed: monitor the contracted platform and coordinate incidents.', 'customer': 'Provide application contacts and business priorities.'},
                {'activity': 'Patch, configuration and change control', 'ntt': 'Proposed: maintain covered components within agreed change windows.', 'customer': 'Approve business downtime and test application compatibility.'},
                {'activity': 'Backup and recovery operations', 'ntt': 'Proposed for BoM-protected workloads: monitor jobs and execute approved restore runbooks.', 'customer': 'Confirm retention, recovery scope and application consistency; witness recovery tests.'},
                {'activity': 'Security and access', 'ntt': 'Operate contracted infrastructure controls and escalation procedures.', 'customer': 'Own identities, application controls, data classification and regulatory requirements.'},
                {'activity': 'Service reporting and optimization', 'ntt': 'Proposed: report availability, incidents, capacity and agreed improvement actions.', 'customer': 'Review service results and authorize scope or spend changes.'},
            ]},
        'transition': [{'phase': 'Discover & validate', 'deliverable': 'Confirm inventory, dependencies, sizing, licensing and acceptance criteria.'},
                       {'phase': 'Build & secure', 'deliverable': 'Provision the approved design, connectivity, access, monitoring and recovery controls.'},
                       {'phase': 'Pilot & migrate', 'deliverable': 'Agree migration waves, downtime windows, validation and rollback.'},
                       {'phase': 'Accept & operate', 'deliverable': 'Complete service handover, runbooks, customer tests and delivery acceptance.'}],
        'context_sources':deepcopy(solution.get('context_sources',[])),
        'assumptions': assumptions, 'proposal_conditions': proposal_conditions,
        'exclusions': ['Application remediation, data cleansing and performance guarantees unless explicitly scoped and priced.',
                       'Unmapped or unpriced products, third-party support and software entitlements are not committed by this draft.',
                       'Consumption overages, bandwidth egress and additional change requests require the agreed commercial schedule.',
                       'Published NTT product or overseas contract terms do not automatically apply to this solution.'],
        'terms': [{'subject': subject, 'owner': owner, 'status': 'Confirmation required', 'detail': detail} for subject, owner, detail in terms],
        'acceptance': ['Confirm architecture and workload scope.', 'Approve the service schedule, commercial terms and all identified exceptions.',
                       'Agree test evidence, migration acceptance and operational handover criteria.', 'Execute the applicable order documents after the controlled quote-release process.'],
        'governance': {'design_state': deal.get('design_state'), 'deal_status': deal.get('status'), 'rule_version': deal.get('rule_version'), 'pending_reviews': pending, 'decisions': decisions,
                       'release_status': (deal.get('release_state') or {}).get('status', 'not_released'), 'quote_ready': bool((deal.get('release_state') or {}).get('quote_ready')), 'findings': findings, 'exception_conditions': deal.get('exception_conditions'), 'accepted_exceptions': deepcopy(deal.get('accepted_exceptions') or [])},
        'validation_disclosures': deepcopy(next((row['calculation'] for row in deal.get('rule_results', []) if row['id']=='COM-009' and row.get('calculation')), {})),
        'references': deepcopy(SOURCES)}


def export_html(deal):
    """Render one authorized saved revision; diagram availability never releases it."""
    from . import diagram, diagram_overview
    document = build(deal)
    svg, note = None, None
    try:
        artifact = diagram_overview.export(deal['solution'])
        svg = artifact['svg']
        coverage = artifact['coverage']
        note = (f"Grouped architecture overview: {coverage['nodes']} graph nodes across {coverage['groups']} groups; "
                f"{coverage['displayed_relationships']} displayed group links represent {coverage['displayed_edges']} saved relationships. "
                f"{coverage['detail_edges']} additional relationships and {coverage['internal_edges']} within-group relationships "
                f"are listed in Appendix A, which includes all {coverage['edges']} saved relationships.")
        architecture = {'status': 'rendered', 'view': 'grouped_overview', 'graph_sha256': artifact['graph_sha256'],
                        'coverage': coverage}
    except diagram.DiagramError as exc:
        note = 'Architecture diagram unavailable: ' + str(exc) + ' The saved architecture and relationship schedule are included below.'
        architecture = {'status': 'unavailable', 'reason': str(exc)}
    return {'html': render_html(document, architecture_svg=svg, architecture_note=note),
            'revision': document['revision'], 'is_quote': False, 'architecture': architecture}


def render_html(document, *, architecture_svg=None, architecture_note=None):
    """Portable print/PDF layout; text is escaped and optional SVG stays an image."""
    esc = lambda value: escape(str(value if value is not None else '—'), quote=True)
    money = lambda value: 'Unpriced' if value is None else document['commercials']['currency'] + ' ' + f'{Decimal(str(value)):,.2f}'
    def table(headers, rows):
        return '<table><thead><tr>' + ''.join('<th>' + esc(h) + '</th>' for h in headers) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join('<td>' + esc(v) + '</td>' for v in row) + '</tr>' for row in rows) + '</tbody></table>'
    def section(number, title, content):
        return '<section><h2><span>' + esc(number) + '</span>' + esc(title) + '</h2>' + content + '</section>'
    def paragraphs(values):
        return ''.join('<p>' + esc(value) + '</p>' for value in values)
    def listing(values):
        return '<ul>' + ''.join('<li>' + esc(value) + '</li>' for value in values) + '</ul>'
    c, env = document['commercials'], document['environment']
    body = '<header class="cover"><div class="brand">NTT DATA</div><p class="eyebrow">SOLUTION PROPOSAL · DISCUSSION DRAFT</p><h1>' + esc(document['title']) + '</h1><p class="customer">Prepared for ' + esc(document['customer'].get('name')) + '</p><div class="cover-meta">' + esc(document['reference']) + ' · Revision ' + esc(document['revision']) + '<br>' + esc(env.get('primary_region')) + ' · ' + esc(env.get('term_months')) + '-month proposed term</div><p class="disclaimer">' + esc(document['disclaimer']) + '</p></header>'
    body += section('01', 'Executive summary', paragraphs([document['executive_summary']]) + table(['Environment', 'Platform', 'Primary', 'Recovery'], [[_display_label(env.get('mode')), _display_label(env.get('platform')), env.get('primary_region'), env.get('recovery_region') or 'Not included in current design']]))
    body += section('02', 'Requirements & scope', table(['Requirement', 'Design basis'], [[r['name'], r['value']] for r in document['requirements']]) if document['requirements'] else '<p>Requirements remain subject to confirmation.</p>')
    architecture = ''
    if architecture_svg:
        root = ET.fromstring(architecture_svg)
        if root.tag.rsplit('}', 1)[-1] != 'svg' or any(e.tag.rsplit('}', 1)[-1] in ('script', 'foreignObject') or any(k.lower().startswith('on') for k in e.attrib) for e in root.iter()):
            raise ValueError('Only the server-generated architecture SVG can be embedded.')
        architecture = '<img class="architecture" alt="Saved solution architecture overview" src="data:image/svg+xml;base64,' + base64.b64encode(architecture_svg.encode()).decode() + '">'
    if architecture_note:
        architecture += '<p class="note">' + esc(architecture_note) + '</p>'
    architecture += table(['Deployment zone', 'Region', 'Components'], [[z['name'], z.get('region') or 'To be confirmed', len(z['components'])] for z in document['architecture']['zones']])
    architecture += '<p class="note">Architecture and relationship schedule reflect the saved solution revision; the detailed graph remains available in Solution Architecture.</p>'
    body += section('03', 'Solution architecture', architecture)
    commercial = table(['Monthly recurring' if c['complete'] else 'Priced monthly subtotal', 'One-time implementation', str(c['term_months']) + ('-month value' if c['complete'] else '-month priced value')], [[money(c['monthly']), money(c['setup']), money(c['contract'])]])
    commercial += paragraphs([f"Pricebook: {c['pricebook']} · Requested discount: {c['requested_discount_percent']}% · Estimated lines: {c['estimated_lines']} · Unpriced lines: {c['unpriced_lines']}", c['tax_note']])
    for group in document['bom']:
        commercial += '<h3>' + esc(group['category']) + '</h3>' + table(['Component / SKU', 'Zone', 'Qty', 'Billing unit', 'Monthly', 'One-time'], [[r['name'] + '\n' + r['sku'] + ('\nEstimate' if r['status'] == 'estimated' else ''), r['zone'], r['quantity'], r['unit'], 'Included' if r['status'] == 'included' else money(r['total']) if not r['one_time'] else '—', money(r['total']) if r['one_time'] else '—'] for r in group['lines']])
        commercial += '<p class="subtotal">Priced subtotal · monthly ' + esc(money(group['monthly'])) + ' · one-time ' + esc(money(group['setup'])) + (' · ' + str(group['unpriced']) + ' unpriced' if group['unpriced'] else '') + '</p>'
    body += section('04', 'BoM & commercial schedule', commercial)
    body += section('05', 'Service levels', '<p>Proposed targets, not contractual commitments. Final measures and remedies require an approved service schedule.</p>' + table(['Measure', 'Proposed target', 'Basis / owner'], [[r['measure'], r['target'], r['basis'] + '\nOwner: ' + r['owner']] for r in document['service_levels']]))
    body += section('06', 'Managed services & responsibilities', paragraphs([document['managed_services']['status']]) + table(['Activity', 'NTT proposed responsibility', 'Customer responsibility'], [[r['activity'], r['ntt'], r['customer']] for r in document['managed_services']['responsibilities']]))
    body += section('07', 'Transition & acceptance', table(['Phase', 'Deliverable'], [[r['phase'], r['deliverable']] for r in document['transition']]) + '<h3>Acceptance checkpoints</h3>' + listing(document['acceptance']))
    body += section('07b', 'Proposal conditions & delivery acceptance', table(['Owner', 'Control', 'Obligation'], [[group['owner'].replace('_', ' ').title(), item['id'], item['obligation']] for group in document['proposal_conditions'] for item in group['items']])) if document['proposal_conditions'] else ''
    body += section('08', 'Assumptions & exclusions', listing(document['assumptions'] or ['No additional assumptions recorded. Requirements and contractual confirmations remain open.']) + '<h3>Exclusions</h3>' + listing(document['exclusions']))
    if document.get('rfp_response'):
        rfp=document['rfp_response']
        body += section('RFP', 'Source requirements & bid conditions', paragraphs([rfp['filename']+' · SHA-256 '+rfp['sha256']]) + table(['Clause','Requirement','Source','Position','Owner'],[[c['id'],c['title'],c['location'],c['status'].replace('_',' '),c['owner'].replace('_',' ')] for c in rfp['requirements']]))
    body += section('09', 'Commercial & legal confirmations', table(['Subject', 'Confirmation required', 'Owner'], [[r['subject'], r['detail'], r['owner']] for r in document['terms']]))
    g = document['governance']
    if document.get('context_sources'):
        body += section('09a','Source context',table(['Document','Scope','Version'],[[r['title'],r['scope'],str(r['version'])] for r in document['context_sources']]))
    body += section('10', 'Review & decision record', (paragraphs(['Business Head risk acceptance: ' + g['exception_conditions']]) if g.get('exception_conditions') else '') + paragraphs(['Design state: ' + str(g['design_state']) + ' · Rule version: ' + str(g['rule_version']), 'Pending reviews: ' + (', '.join(g['pending_reviews']) or 'See the current review record.'), document['disclaimer']]) + table(['Open design item', 'Finding'], [[r['name'], r['finding']] for r in g['findings']]) + '<div class="signatures"><p>Customer representative<br><br>Name / title: __________________<br>Date: __________________</p><p>NTT authorized representative<br><br>Name / title: __________________<br>Date: __________________</p></div><p class="note">Discussion acknowledgement only; commercial acceptance requires the executed order documents.</p>')
    if g.get('decisions'):
        body += section('10a', 'Recorded stakeholder decisions', table(['Role / reviewer', 'Decision', 'Decision time / scope revision'],
            [[r['role']+'\n'+r['reviewer'], r['status'], r['decided_at']+'\nScope revision '+str(r['solution_revision'] or 'Not recorded')] for r in g['decisions']]))
    body += section('A', 'Architecture relationship schedule', table(['Source', 'Destination', 'Relationship'], [[r['source'], r['target'], r['label'] or r['kind']] for r in document['architecture']['relationships']]))
    body += section('B', 'Public reference material', ''.join('<p><a href="' + esc(r['url']) + '">' + esc(r['title']) + '</a><br><small>' + esc(r['scope']) + '</small></p>' for r in document['references']))
    disclosure = document.get('validation_disclosures', {})
    if disclosure.get('pending_checks'):
        body += section('C', 'Validation disclosure register', table(['Rule / owner', 'Status', 'Pending decision'],
            [[row['rule_id']+' · '+row['owner'], row['status'], row['finding']+'\n'+', '.join(row['missing'])]
             for row in disclosure['pending_checks']]))
    css = '''@page{size:A4;margin:17mm 15mm}*{box-sizing:border-box}body{font:12px/1.55 Arial,sans-serif;color:#24465b;margin:0;background:#eef3f6}main{max-width:900px;margin:24px auto;background:white;padding:48px}h1{font-size:37px;line-height:1.15;max-width:650px;font-weight:600}h2{font-size:21px;color:#0d4668;display:flex;gap:15px;border-bottom:1px solid #d7e3eb;padding-bottom:12px;margin:34px 0 20px}h2 span{font-size:12px;color:#83a3b8;padding-top:7px}h3{font-size:14px;color:#1b658a;margin-top:25px}.cover{min-height:580px;border-top:7px solid #008bc3;padding-top:24px;display:flex;flex-direction:column;justify-content:center}.brand{font-size:28px;font-weight:750;letter-spacing:-1px;color:#0076aa;margin-bottom:65px}.eyebrow{font-size:10px;letter-spacing:2px;color:#4d819e}.customer{font-size:20px}.cover-meta{color:#638194;margin:25px 0}.disclaimer{border-top:1px solid #dbe5ec;padding-top:18px;margin-top:35px;font-size:10px;color:#6b8392;max-width:660px}section{break-inside:auto}table{width:100%;border-collapse:collapse;font-size:10px;margin:15px 0;table-layout:fixed}th{text-align:left;background:#edf5fa;color:#376781;font-weight:600;padding:10px 8px}td{padding:10px 8px;border-bottom:1px solid #e0e9ef;vertical-align:top;overflow-wrap:anywhere;white-space:pre-line}tr{break-inside:avoid}thead{display:table-header-group}.subtotal{text-align:right;font-size:10px;background:#f6fafc;padding:10px}.note,small{font-size:10px;color:#6e8796}.architecture{width:100%;height:auto;max-height:800px;object-fit:contain}.signatures{display:flex;gap:80px;margin-top:35px}a{color:#087baa;overflow-wrap:anywhere}li{margin-bottom:8px}@media print{body{background:white}main{margin:0;padding:0;max-width:none}.cover{break-after:page;min-height:235mm}h2,h3{break-after:avoid}a{text-decoration:none;color:#24465b}.no-print{display:none}}'''
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; base-uri \'none\'"><title>' + esc(document['title']) + ' · Draft proposal</title><style>' + css + '</style></head><body><main>' + body + '</main></body></html>'
