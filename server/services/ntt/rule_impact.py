"""Policy impact is evaluated against saved designs before publication."""
from . import rules


def changed_ids(before, after):
    old={r['id']:r for r in before};new={r['id']:r for r in after}
    # Evidence bindings include source and ownership metadata, so compare the full rule.
    return {key for key in old.keys()|new.keys() if old.get(key)!=new.get(key)}


def affected(solution, before, after):
    changed=changed_ids(before,after)
    if not changed:return []
    old={r['id']:r for r in rules.evaluate(solution,[r for r in before if r['id'] in changed])}
    new={r['id']:r for r in rules.evaluate(solution,[r for r in after if r['id'] in changed])}
    # Changed applicable policy needs review even when the current numeric result passes.
    return sorted(key for key in changed if any(row and row['status']!='not_applicable' for row in (old.get(key),new.get(key))))


def preview(cur,org,wid,before,after):
    cur.execute("SELECT id,solution,revision,status FROM ntt_deals WHERE org_id=%s AND workspace_id=%s AND status IN ('in_review','approved') ORDER BY id",(org,wid))
    result=[]
    for ident,solution,revision,status in cur.fetchall():
        ids=affected(solution,before,after)
        if ids:result.append({'id':str(ident),'name':solution['name'],'revision':revision,'status':status,'rule_ids':ids,'solution_hash':rules.signature(solution)})
    return result


def audit(book):
    from datetime import date
    from .rule_automation import describe
    from .targets import executable_rule
    groups={'automated':0,'partial':0,'human':0,'reference':0}
    issues=[];seen={}
    for rule in book['rules']:
        metadata=describe(rule)
        category='reference' if not executable_rule(rule) or metadata['mode'] in ('reference','advisory') else 'partial' if metadata.get('partial') and metadata.get('supported') else 'automated' if metadata.get('supported') and metadata['mode']=='deterministic' else 'human'
        groups[category]+=1
        reasons=[]
        if not rule.get('owner'):reasons.append('Assign an owner')
        if not rule.get('review_due') or rule['review_due']<date.today().isoformat():reasons.append('Review source and renewal date')
        if metadata.get('definition_drift'):reasons.append('Update the evaluator for the revised definition')
        key=(rule.get('name','').strip().lower(),rule.get('scope'))
        if key in seen:reasons.append('Possible duplicate of '+seen[key])
        seen[key]=rule['id']
        if reasons:issues.append({'id':rule['id'],'name':rule['name'],'coverage':category,'actions':reasons,'owner':rule.get('owner')})
    return {'coverage':groups,'items':issues}
