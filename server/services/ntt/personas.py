"""Explicitly provisioned walkthrough reviewers, with no authentication identity."""
from datetime import date, timedelta
from copy import deepcopy

PEOPLE=(('sales','Arjun Mehta'),('architect','Priya Sharma'),('product','Rohan Desai'),
        ('delivery','Neha Iyer'),('finance','Kavita Rao'),('business_head','Vikram Shah'))


def provision(user,org):
    from services.platform import workspaces as w
    from . import service, rule_store
    from .review_tasks import owner
    from .targets import executable_rule
    with w.transaction(user,org,manage=True) as (cur,manager):
        wid=service.workspace(cur,user,org,manager)
        _,admin=service.access(cur,user,org,wid,'sales')
        if not admin:raise w.Forbidden('Workspace administrator access is required.')
        for role,name in PEOPLE:
            cur.execute('''INSERT INTO ntt_review_personas(org_id,workspace_id,id,name,role,created_by)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(org_id,workspace_id,role) DO NOTHING''',
                (org,wid,'persona:'+role,name,role,user))
        book=rule_store.current(cur,org,wid);rules=deepcopy(book['rules']);changed=False
        names=dict(PEOPLE)
        for rule in rules:
            if not executable_rule(rule) or not rule.get('definition'):continue
            if not rule.get('owner'):
                rule['owner']=names[owner(rule)];changed=True
            if not rule.get('review_due'):
                rule['review_due']=(date.today()+timedelta(days=90)).isoformat();changed=True
            # No contract review, certification or reference is invented here.
        if changed:
            book=rule_store.publish(cur,org,wid,user,'architect',rules,'Named policy ownership and quarterly review schedule assigned.')
        return {'workspace_id':wid,'people':[{'role':r,'name':n} for r,n in PEOPLE],'rulebook_version':book['version']}
