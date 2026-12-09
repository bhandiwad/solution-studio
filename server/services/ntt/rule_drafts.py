"""Immutable draft revisions and input-bound rule trial reports."""
from datetime import date
from hashlib import sha256
from uuid import UUID, uuid4
from services.platform import versions, workspaces as w
from . import rule_store, rules

FIXTURE_VERSION = 'rule-authoring-scenarios-1'
MAX_CASES = 10


def digest(value):
    return sha256(versions.canonical(value).encode()).hexdigest()


def identifier(value):
    try: return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError): raise ValueError('Choose a valid draft, test report or opportunity.')


def fixtures():
    """Synthetic test inputs, never customer approvals or deployable designs."""
    from .domain import new_solution
    result = []
    for key, mode, brief in (
        ('shared', 'shared', '10 Linux VMs, 1 TB storage, backup, no DR'),
        ('dedicated', 'dedicated', '10 Linux VMs, 1 TB storage, backup, no DR'),
        ('recovery', 'dedicated', '10 Linux VMs, PostgreSQL, backup and DR, RPO 15 minutes and RTO 60 minutes'),
    ):
        solution = new_solution('Rule scenario: ' + key, mode, brief)
        ids = {n['id']: f'node-{i}' for i, n in enumerate(solution['nodes'])}
        ids.update({e['id']: f'edge-{i}' for i, e in enumerate(solution['edges'])})
        def stable(value):
            if isinstance(value, dict): return {ids.get(k, k): stable(v) for k, v in value.items()}
            if isinstance(value, list): return [stable(v) for v in value]
            return ids.get(value, value) if isinstance(value, str) else value
        result.append({'id': key, 'name': 'Standard ' + key + ' scenario', 'revision': FIXTURE_VERSION, 'solution': stable(solution)})
    return result


def _row(row):
    return {'id': str(row[0]), 'revision': row[1], 'base_version': row[2], 'operation': row[3], 'rule_id': row[4], 'rule': row[5], 'reason': row[6], 'status': row[7], 'published_version': row[8], 'created_by': row[9], 'created_at': row[10].isoformat()}


def _load(cur, org, wid, ident):
    cur.execute('SELECT id,revision,base_version,operation,rule_id,rule,reason,status,published_version,created_by,created_at FROM ntt_rule_drafts WHERE org_id=%s AND workspace_id=%s AND id=%s ORDER BY revision DESC LIMIT 1', (org, wid, identifier(ident)))
    row = cur.fetchone()
    if not row: raise w.NotFound('Rule draft not found.')
    return _row(row)


def _append(cur, org, wid, user, draft):
    cur.execute('INSERT INTO ntt_rule_drafts(org_id,workspace_id,id,revision,base_version,operation,rule_id,rule,reason,status,published_version,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', (org, wid, draft['id'], draft['revision'], draft['base_version'], draft['operation'], draft['rule_id'], versions.canonical(draft['rule']), draft['reason'], draft['status'], draft.get('published_version'), user))
    return _load(cur, org, wid, draft['id'])


def _authorize(draft, book, role, admin):
    old = next((r for r in book['rules'] if r['id'] == draft['rule_id']), None)
    if not rule_store.allowed(draft['rule'], role, admin) or old and not rule_store.allowed(old, role, admin):
        raise w.Forbidden('This rule requires its technical, Product or Finance owner.')


def candidate(book, draft):
    rule = rules.validate_rule(draft['rule'])
    if draft['operation'] == 'retire':
        if rule['id'] == 'F01': raise ValueError('The mandatory Finance routing control cannot be retired.')
        if not any(r['id'] == rule['id'] for r in book['rules']): raise w.Conflict('The rule is no longer published.')
        return [r for r in book['rules'] if r['id'] != rule['id']]
    result = [rule if r['id'] == rule['id'] else r for r in book['rules']]
    if not any(r['id'] == rule['id'] for r in book['rules']):
        if len(result) >= 1000: raise ValueError('Rule library limit reached.')
        result.append(rule)
    return result


def publication_checks(draft):
    if draft['operation'] == 'retire':
        if len(draft['reason'].strip()) < 15: raise ValueError('Explain why this rule is being retired (at least 15 characters).')
        return
    rule = draft['rule']
    if not rule.get('owner', '').strip(): raise ValueError('Assign a named rule owner before publishing.')
    try: due = date.fromisoformat(rule.get('review_due', ''))
    except ValueError: raise ValueError('Set the next rule review date before publishing.')
    if due < date.today(): raise ValueError('The rule review date has expired.')
    if rule.get('definition', {}).get('verify_before_production') and len(rule.get('review_note', '').strip()) < 15:
        raise ValueError('Record the required source / contract verification reference before publishing this rule.')


def _cases(cur, org, wid, deal_ids, fixture_ids):
    from . import service
    if not isinstance(deal_ids, list) or not isinstance(fixture_ids, list) or not all(isinstance(i, str) for i in deal_ids + fixture_ids) or not 1 <= len(deal_ids) + len(fixture_ids) <= MAX_CASES:
        raise ValueError('Choose between 1 and 10 saved opportunities or standard scenarios.')
    if len(set(deal_ids)) != len(deal_ids) or len(set(fixture_ids)) != len(fixture_ids): raise ValueError('Choose each test case once.')
    available = {f['id']: f for f in fixtures()}
    result = []
    for ident in sorted(deal_ids):
        deal = service.load(cur, org, wid, identifier(ident))
        result.append({'kind': 'deal', 'id': deal['id'], 'name': deal['solution']['name'], 'revision': deal['revision'], 'solution': deal['solution']})
    for ident in sorted(fixture_ids):
        if ident not in available: raise ValueError('Unknown standard test scenario.')
        result.append({'kind': 'fixture', **available[ident]})
    return result


def binding(book, draft, cases):
    return {'draft_hash': digest({k: draft[k] for k in ('id', 'revision', 'base_version', 'operation', 'rule_id', 'rule', 'reason')}), 'base_version': book['version'], 'base_hash': digest(book['rules']), 'evaluator_version': rules.EVALUATOR_VERSION, 'evaluated_on': date.today().isoformat(), 'cases': [{'kind': c['kind'], 'id': c['id'], 'revision': c['revision'], 'input_hash': digest(c['solution'])} for c in cases]}


def trial(book, draft, cases, expectations=None):
    after_rules = candidate(book, draft)
    expectations = expectations or {}
    allowed = {'satisfied', 'violated', 'unknown', 'not_applicable'}
    keys = {c['kind'] + ':' + c['id'] for c in cases}
    if not isinstance(expectations, dict) or set(expectations) - keys or any(v not in allowed for v in expectations.values()):
        raise ValueError('Choose an expected outcome for each selected test case.')
    assertions = []
    result = []
    def summary(rows):
        return {status: sum(r.get('gate_status', r['status']) == status for r in rows) for status in ('satisfied', 'violated', 'unknown', 'not_applicable')}
    def shape(r):
        if not r: return None
        return {key: r.get(key) for key in ('status', 'gate_status', 'finding', 'missing', 'assurance', 'calculation')}
    for case in cases:
        before = rules.evaluate(case['solution'], book['rules']); after = rules.evaluate(case['solution'], after_rules)
        old = {r['id']: r for r in before}; new = {r['id']: r for r in after}
        key = case['kind'] + ':' + case['id']
        actual = new.get(draft['rule_id'], {}).get('status', 'not_applicable')
        if key in expectations:
            assertions.append({'case_id': key, 'expected': expectations[key], 'actual': actual, 'passed': expectations[key] == actual})
        changes = [{'rule_id': ident, 'before': shape(old.get(ident)), 'after': shape(new.get(ident))} for ident in sorted(old.keys() | new.keys()) if shape(old.get(ident)) != shape(new.get(ident))]
        result.append({k: case[k] for k in ('kind', 'id', 'name', 'revision')} | {'before': summary(before), 'after': summary(after), 'changes': changes})
    bound = binding(book, draft, cases)
    from .production import enabled
    distinct_outcomes = len(set(expectations.values())) >= 2
    retirement = draft['operation'] == 'retire' and set(expectations.values()) == {'not_applicable'}
    covered = len(assertions) == len(cases) and len(cases) >= 2 and (distinct_outcomes or retirement)
    passed = all(a['passed'] for a in assertions)
    return {'binding': bound, 'binding_hash': digest(bound), 'cases': result,
            'expectations': expectations, 'assertions': assertions, 'assertion_coverage': covered,
            'changed_cases': sum(bool(c['changes']) for c in result),
            'publishable': passed and (covered or not enabled()),
            **({'publication_issue': 'Expected outcomes must pass for at least two scenarios covering different outcomes.'}
               if not passed or enabled() and not covered else {})}


def listing(user, org, requested_role=None):
    from . import service
    from .rule_automation import describe
    from .rule_applicability import condition_schema
    with w.transaction(user, org) as (cur, manager):
        wid = service.workspace(cur, user, org, manager); role, admin = service.access(cur, user, org, wid, requested_role)
        if role == 'customer': raise w.Forbidden('Internal rule access is required.')
        book = rule_store.current(cur, org, wid)
        cur.execute('SELECT DISTINCT ON (id) id,revision,base_version,operation,rule_id,rule,reason,status,published_version,created_by,created_at FROM ntt_rule_drafts WHERE org_id=%s AND workspace_id=%s ORDER BY id,revision DESC', (org, wid))
        drafts = [_row(row) for row in cur.fetchall()]
        drafts.sort(key=lambda d: d['created_at'], reverse=True)
        for draft in drafts[:100]:
            draft['editable'] = rule_store.allowed(draft['rule'], role, admin)
            cur.execute('SELECT id,report,created_by,created_at FROM ntt_rule_tests WHERE org_id=%s AND workspace_id=%s AND draft_id=%s AND draft_revision=%s ORDER BY created_at DESC LIMIT 1', (org, wid, draft['id'], draft['revision']))
            row = cur.fetchone()
            draft['report'] = {'id': str(row[0]), **row[1], 'created_by': row[2], 'created_at': row[3].isoformat()} if row else None
        from .rule_impact import audit
        return {'audit':audit(book),'drafts': drafts[:100], 'version': book['version'], 'automation': {r['id']: describe(r) for r in book['rules']}, 'condition_schema': condition_schema(), 'fixtures': [{k: f[k] for k in ('id', 'name')} for f in fixtures()], 'evaluator_version': rules.EVALUATOR_VERSION}


def mutate(user, org, payload):
    from . import service
    with w.transaction(user, org) as (cur, manager):
        wid = service.workspace(cur, user, org, manager); role, admin = service.access(cur, user, org, wid, payload.get('role'))
        book = rule_store.current(cur, org, wid); action = payload.get('action')
        if action == 'draft_save':
            if type(payload.get('base_version')) is not int or payload['base_version'] != book['version']: raise w.Conflict('Rules changed. Reload and save a new draft against the current policy.')
            operation = payload.get('operation', 'upsert')
            if operation not in ('upsert', 'retire'): raise ValueError('Choose edit or retire.')
            prior = _load(cur, org, wid, payload['draft_id']) if payload.get('draft_id') else None
            if prior:
                _authorize(prior, book, role, admin)
                if prior['status'] != 'draft' or payload.get('draft_revision') != prior['revision']: raise w.Conflict('The draft changed. Reload before saving.')
            rule = rules.validate_rule(payload.get('rule')) if operation == 'upsert' else next((r for r in book['rules'] if r['id'] == payload.get('rule_id')), None)
            if rule is None: raise w.NotFound('Published rule not found.')
            if prior and prior['rule_id'] != rule['id']: raise ValueError('A saved draft cannot change its rule ID.')
            reason = payload.get('reason', '')
            if not isinstance(reason, str) or len(reason) > 2000: raise ValueError('Use a reason of at most 2,000 characters.')
            draft = {'id': prior['id'] if prior else str(uuid4()), 'revision': prior['revision'] + 1 if prior else 1, 'base_version': book['version'], 'operation': operation, 'rule_id': rule['id'], 'rule': rule, 'reason': reason.strip(), 'status': 'draft'}
            _authorize(draft, book, role, admin); candidate(book, draft)
            return {'draft': _append(cur, org, wid, user, draft)}
        if action not in ('draft_test', 'publish'): raise ValueError('Unsupported rule authoring action.')
        draft = _load(cur, org, wid, payload.get('draft_id')); _authorize(draft, book, role, admin)
        if draft['status'] != 'draft' or payload.get('draft_revision') != draft['revision']: raise w.Conflict('The draft changed. Reload before continuing.')
        if draft['base_version'] != book['version']: raise w.Conflict('The published policy changed. Save this draft against the current version and test it again.')
        if action == 'draft_test':
            cases = _cases(cur, org, wid, payload.get('deal_ids', []), payload.get('fixture_ids', []))
            report = trial(book, draft, cases, payload.get('expectations')); ident = str(uuid4())
            from .rule_impact import preview
            report['affected_deals']=preview(cur,org,wid,book['rules'],candidate(book,draft))
            try: publication_checks(draft)
            except ValueError as exc: report.update(publishable=False, publication_issue=str(exc))
            cur.execute('INSERT INTO ntt_rule_tests(id,org_id,workspace_id,draft_id,draft_revision,report,inputs,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)', (ident, org, wid, draft['id'], draft['revision'], versions.canonical(report), versions.canonical(cases), user))
            return {'draft': draft, 'report': {'id': ident, **report}}
        publication_checks(draft)
        cur.execute('SELECT report FROM ntt_rule_tests WHERE org_id=%s AND workspace_id=%s AND id=%s AND draft_id=%s AND draft_revision=%s', (org, wid, identifier(payload.get('report_id')), draft['id'], draft['revision']))
        row = cur.fetchone()
        if not row: raise w.Conflict('Test this draft before publishing it.')
        report = row[0]; cases = _cases(cur, org, wid, [c['id'] for c in report['binding']['cases'] if c['kind'] == 'deal'], [c['id'] for c in report['binding']['cases'] if c['kind'] == 'fixture'])
        fresh = trial(book, draft, cases, report.get('expectations'))
        if not fresh.get('publishable') or not report.get('publishable') or report['binding_hash'] != fresh['binding_hash'] or report['cases'] != fresh['cases']: raise w.Conflict('The tested policy, evaluator or opportunity inputs changed. Run the draft test again.')
        from .rule_impact import preview
        impact=preview(cur,org,wid,book['rules'],candidate(book,draft))
        if report.get('affected_deals')!=impact:
            raise w.Conflict('Affected opportunities changed. Test the draft again to review the current impact.')
        from .production import enabled
        if enabled():
            cur.execute('SELECT 1 FROM ntt_rule_drafts WHERE org_id=%s AND workspace_id=%s AND id=%s AND created_by=%s LIMIT 1', (org, wid, draft['id'], user))
            if cur.fetchone():
                raise w.Forbidden('A different authorised policy owner must publish this rule.')
        published = rule_store.publish(cur, org, wid, user, role, candidate(book, draft), f"Rule {draft['rule_id']} {'retired' if draft['operation'] == 'retire' else 'published'} from tested draft {draft['id']}.")
        draft.update(revision=draft['revision'] + 1, status='published', published_version=published['version'])
        return {'draft': _append(cur, org, wid, user, draft), 'rulebook': published, 'report_id': identifier(payload['report_id'])}
