"""One explainable validation report, assembled from authoritative engines."""
from datetime import date
from .rules import signature, EVALUATOR_VERSION

VERSION = 'ntt-validation-2'


def report(solution, book, checks, results, pricing, *, as_of=None):
    from .production import commercial_findings, enabled
    from .review_tasks import owner
    today = as_of or date.today()
    findings = []
    for check in checks:
        findings.append({'id': 'architecture:' + check['key'], 'layer': 'architecture',
                         'status': 'fail' if check['level'] == 'blocking' else 'unknown',
                         'severity': check['level'], 'owner': 'architect',
                         'title': check['message'], 'remedy': check['message'], 'stage': 'design'})
    for result in results:
        state = result.get('gate_status', result['status'])
        if not result.get('enabled') or state in ('satisfied', 'not_applicable'):
            continue
        findings.append({'id': 'rule:' + result['id'], 'layer': 'policy',
                         'status': 'fail' if state == 'violated' else 'unknown',
                         'severity': result['severity'], 'owner': owner(result),
                         'title': result['name'], 'remedy': result.get('finding', ''),
                         'rule_id': result['id'], 'stage': 'release',
                         'condition': bool(result.get('disposition'))})
    production = enabled()
    commercial = commercial_findings(solution, pricing, as_of=today)
    if not production:
        for finding in commercial:
            finding.update(severity='warning', stage='production_release')
    findings.extend(commercial)
    groups = []
    for role in ('sales', 'architect', 'product', 'finance', 'delivery', 'business_head'):
        selected = [f for f in findings if f['owner'] == role]
        if selected:
            groups.append({'owner': role, 'count': len(selected), 'finding_ids': [f['id'] for f in selected]})
    blocking = [f for f in findings if f['severity'] == 'blocking' and not f.get('condition')]
    return {'engine_version': VERSION, 'evaluator_version': EVALUATOR_VERSION,
            'solution_hash': signature(solution), 'rulebook_version': book['version'],
            'evaluated_on': today.isoformat(), 'operating_mode': 'production' if production else 'planning',
            'status': 'blocked' if blocking else 'checks_complete',
            'checks_complete': not blocking and not any(f.get('condition') for f in findings),
            'findings': findings, 'groups': groups,
            'counts': {'action_required': len(findings), 'blocking': len(blocking),
                       'passed': sum(r.get('gate_status',r['status']) == 'satisfied' for r in results),
                       'not_applicable': sum(r['status'] == 'not_applicable' for r in results)}}
