"""Published rule snapshots. Authoring is staged in rule_drafts."""
from copy import deepcopy
from services.platform import workspaces as w, versions
from .builder import imported_rules

SEED = imported_rules()


def current(cur, org, wid):
    cur.execute('SELECT version,rules,created_by,created_at FROM ntt_rulebooks WHERE org_id=%s AND workspace_id=%s ORDER BY version DESC LIMIT 1', (org, wid))
    row = cur.fetchone()
    result = {'version': row[0], 'rules': row[1], 'created_by': row[2], 'created_at': row[3].isoformat()} if row else {'version': 0, 'rules': deepcopy(SEED), 'created_by': 'Baseline import', 'created_at': None}
    from .targets import executable_rule
    result['excluded_rule_ids'] = [r['id'] for r in result['rules'] if not executable_rule(r)]
    return result


def allowed(rule, role, admin=False):
    from .review_tasks import owner
    finance = owner(rule) == 'finance'
    return admin or role == ('finance' if finance else 'architect') or role == owner(rule)


def publish(cur, org, wid, user, role, rules, message):
    """Called only after draft validation, with the workspace locked."""
    prior = current(cur, org, wid)
    version = prior['version'] + 1
    from .rule_impact import preview
    impacted = preview(cur,org,wid,prior['rules'],rules)
    cur.execute('INSERT INTO ntt_rulebooks(org_id,workspace_id,version,rules,created_by) VALUES(%s,%s,%s,%s,%s)', (org, wid, version, versions.canonical(rules), user))
    from . import service
    for item in impacted:
        ident=item['id']
        deal = service.load(cur, org, wid, str(ident)); revision = deal['revision'] + 1
        cur.execute("UPDATE ntt_deals SET status='draft',approvals='{}',revision=%s,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s", (revision, org, wid, ident))
        service.event(cur, org, wid, ident, revision, user, role, 'rules_changed', {'message': message + f' Policy version {version}. Prior approvals invalidated; review is required.'})
    # Rebind only decisions that were demonstrably current under the prior pack.
    # A publication counter is not a commercial change. Never upgrade an already
    # stale or unauthenticated decision, and never mutate a released snapshot.
    cur.execute("SELECT id,solution,approvals,revision FROM ntt_deals WHERE org_id=%s AND workspace_id=%s AND status IN ('in_review','approved')",(org,wid))
    from .release import binding_matches, approval_binding
    next_book={'version':version,'rules':rules}
    for ident,solution,approvals,revision in cur.fetchall():
        updated=deepcopy(approvals)
        prior_binding=approval_binding(solution,prior)
        next_binding=approval_binding(solution,next_book)
        for decision in updated.values():
            if decision.get('status')=='approved' and binding_matches(solution,prior,decision,expected=prior_binding):
                decision.update(next_binding)
        decision=updated.get('business_head',{})
        if decision.get('rule_version')==prior['version']:
            decision.update(rule_version=version,previous_rule_version=prior['version'],policy_revalidated=True)
        if updated!=approvals:
            cur.execute('UPDATE ntt_deals SET approvals=%s WHERE org_id=%s AND workspace_id=%s AND id=%s',(versions.canonical(updated),org,wid,ident))
            service.event(cur,org,wid,ident,revision,user,role,'policy_revalidated',{'from':prior['version'],'to':version,'reason':'No applicable rule changed; original decision retained.'})
    return current(cur, org, wid)


def save(user, org, payload):
    from . import rule_drafts
    if payload.get('action') not in ('draft_save', 'draft_test', 'publish'):
        raise ValueError('Save a rule draft, test its impact, then explicitly publish it. Direct publication and removal are no longer supported.')
    return rule_drafts.mutate(user, org, payload)
