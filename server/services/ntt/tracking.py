"""Derived proposal lifecycle and individually assigned, revision-safe reviews."""
from copy import deepcopy
from datetime import datetime, timezone

from services.platform import workspaces as w, versions
from .rules import signature, EVALUATOR_VERSION

REVIEW_ROLES=('architect','product','delivery','finance','business_head')
EDIT_ACTIONS=('save','apply','reprice','add_template','discount','map_product','intake_apply',
              'architecture','migration_apply','migration_source','rules_changed','reopen_review')


def timestamp(value):
    if isinstance(value,datetime):return value.astimezone(timezone.utc).isoformat()
    if not isinstance(value,str):return None
    try:
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        return parsed.astimezone(timezone.utc).isoformat() if parsed.tzinfo else None
    except ValueError:return None


def cycle(role,approval):
    return signature({'role':role,'requested_at':approval.get('at'),'solution_revision':approval.get('solution_revision')})


def roster(cur,org,wid):
    cur.execute('''SELECT m.user_id,COALESCE(NULLIF(BTRIM(u.name),''),NULLIF(BTRIM(u.email),''),m.user_id),m.role FROM ntt_members m
        JOIN users u ON u.id=m.user_id AND u.org_id=m.org_id
        JOIN platform_workspace_members p ON p.org_id=m.org_id AND p.workspace_id=m.workspace_id
          AND p.user_id=m.user_id AND p.enabled
        WHERE m.org_id=%s AND m.workspace_id=%s AND m.user_id NOT LIKE 'svc:%%' ORDER BY u.name,m.user_id''',(org,wid))
    people=[{'user_id':str(user),'name':name or None,'roles':list(REVIEW_ROLES) if role=='demo-admin' else [role],
             'administrator':role=='demo-admin'} for user,name,role in cur.fetchall()]
    cur.execute('SELECT id,name,role FROM ntt_review_personas WHERE org_id=%s AND workspace_id=%s AND enabled ORDER BY name',(org,wid))
    people.extend({'user_id':ident,'name':name,'roles':[role],'administrator':False,'persona':True}
                  for ident,name,role in cur.fetchall())
    return people


def may_decide(people,user,role,approval,admin):
    if not eligible(people.get(user),role,approval):return False
    assigned=approval.get('assignment',{}).get('user_id')
    if not assigned:return True
    owner=people.get(assigned)
    return bool(owner and (assigned==user or admin and owner.get('persona') and eligible(owner,role,approval)))


def assign_defaults(cur,org,wid,deal_id,revision,approvals,user,acting_role):
    """Only explicitly provisioned personas are automatic owners; no login is created."""
    from .service import event
    people=[p for p in roster(cur,org,wid) if p.get('persona')]
    result=deepcopy(approvals)
    for role,approval in result.items():
        if approval.get('status')!='pending' or approval.get('assignment',{}).get('user_id'):continue
        owner=next((p for p in people if eligible(p,role,approval)),None)
        if not owner:continue
        now=datetime.now(timezone.utc).isoformat()
        approval['assignment']={'user_id':owner['user_id'],'name':owner['name'],'at':now,'by':user,'version':1}
        event(cur,org,wid,deal_id,revision,user,acting_role,'review_assigned',
              {'message':'Review assigned to '+owner['name']+'.','review_role':role,'owner':{k:owner[k] for k in ('user_id','name')},
               'pending_since':now,'review_cycle':cycle(role,approval),'assignment_version':1})
    return result


def eligible(person,role,approval):
    return bool(person and role in person['roles'] and
                (person['administrator'] or person['user_id']!=approval.get('requested_by')))


def read_data(cur,org,wid,idents):
    """Three bounded bulk reads, independent of solution/rule evaluation."""
    people=roster(cur,org,wid)
    if not idents:return {'people':people,'events':{},'releases':{}}
    cur.execute('''SELECT deal_id,revision,actor,role,action,created_at,
        jsonb_build_object('state',detail->'lifecycle_state','review_role',detail->'review_role',
          'owner',detail->'owner','previous_owner',detail->'previous_owner',
          'pending_since',detail->'pending_since','previous_pending_since',detail->'previous_pending_since',
          'approval_assignments',(SELECT jsonb_object_agg(key,value->'assignment')
             FROM jsonb_each(COALESCE(detail->'approvals','{}'::jsonb))),
          'approval_statuses',(SELECT jsonb_object_agg(key,value->'status')
             FROM jsonb_each(COALESCE(detail->'approvals','{}'::jsonb))))
        FROM ntt_events WHERE org_id=%s AND workspace_id=%s AND deal_id=ANY(%s::uuid[])
          AND (action=ANY(%s) OR detail ? 'lifecycle_state') ORDER BY created_at,id''',
        (org,wid,idents,list(EDIT_ACTIONS)+['created','submit','return','approve','approve_exception',
         'attest','platform_attest','request_exception','review_assigned','released']))
    events={ident:[] for ident in idents}
    for ident,revision,actor,role,action,at,data in cur.fetchall():
        events[str(ident)].append({'revision':revision,'actor':actor,'role':role,'action':action,'at':timestamp(at),'data':data})
    cur.execute('''SELECT DISTINCT ON (r.deal_id) r.deal_id,r.id,r.revision,r.created_at,o.status,o.updated_at,
        r.snapshot->'binding',r.snapshot->>'valid_until',
        CASE WHEN r.snapshot->'binding'->>'binding_version'='2' THEN NULL ELSE r.snapshot->'rulebook' END
        FROM ntt_releases r JOIN ntt_cpq_outbox o ON o.org_id=r.org_id AND o.workspace_id=r.workspace_id AND o.release_id=r.id
        WHERE r.org_id=%s AND r.workspace_id=%s AND r.deal_id=ANY(%s::uuid[])
        ORDER BY r.deal_id,r.revision DESC''',(org,wid,idents))
    releases={str(row[0]):{'id':str(row[1]),'revision':row[2],'released_at':timestamp(row[3]),'status':row[4],
                         'status_since':timestamp(row[5]),'binding':row[6],'valid_until':row[7],'rulebook':row[8] if len(row)>8 else None} for row in cur.fetchall()}
    return {'people':people,'events':events,'releases':releases}


def compact_release(deal,record,book,*,now):
    """Version-bound list status; issuing/exporting still verifies the full release."""
    if not record:return {'status':'not_released','quote_ready':False}
    from .release import binding_matches,approval_binding,required_roles
    binding=record.get('binding') or {};approvals=deal.get('approvals',{})
    expected=approval_binding(deal['solution'],book) if record['revision']==deal['revision'] and deal['status']=='approved' else None
    current=(record['revision']==deal['revision'] and deal['status']=='approved'
             and required_roles(deal['solution']).issubset(approvals)
             and all(a.get('status')=='approved' and a.get('actor') and a.get('decided_at')
                     and binding_matches(deal['solution'],book,a,expected=expected) for a in approvals.values())
             and binding_matches(deal['solution'],book,binding,record.get('rulebook'),expected=expected))

    expiry=timestamp(record.get('valid_until'))
    expired=not expiry or datetime.fromisoformat(expiry)<=now
    return {**{key:record.get(key) for key in ('id','revision','released_at','status_since','valid_until')},
            'status':'expired' if expired else record['status'],'current_revision':bool(current),
            'quote_ready':bool(current and not expired and record['status']=='reconciled')}


def event_state(event):
    data=event['data'];action=event['action']
    if data.get('state') in ('draft','changes_requested','in_review','approved'):return data['state']
    if action=='created' or action in EDIT_ACTIONS:return 'draft'
    if action=='return':return 'changes_requested'
    if action in ('submit','request_exception'):return 'in_review'
    if action=='released':return 'release_pending'
    statuses=list((data.get('approval_statuses') or {}).values())
    if action in ('approve','approve_exception'):
        return 'approved' if statuses and all(value=='approved' for value in statuses) else 'in_review'
    if action in ('attest','platform_attest'):return 'in_review' if statuses else 'draft'
    return None


def present(deal,data,user,role,admin,book,*,release_state=None,now=None,history=True):
    now=now or datetime.now(timezone.utc);events=data['events'].get(deal['id'],[])
    people={p['user_id']:p for p in data['people']};created=next((e['at'] for e in events if e['action']=='created'),None)
    state=deal['status'];state_since=None;stages=[];last_state=None;ownership=[];active_roles=set()
    for event in events:
        if event['revision']>deal['revision']:continue
        observed=event_state(event)
        if observed and observed!=last_state:
            if stages:stages[-1]['ended_at']=event['at']
            stages.append({'action':'state_changed','state':observed,'at':event['at'],'ended_at':None})
            last_state=observed
        if event['action']=='review_assigned':
            record=event['data']
            ownership.append({'action':'review_assigned','at':event['at'],'role':record.get('review_role'),
                'owner':record.get('owner'),'previous_owner':record.get('previous_owner'),
                'pending_since':record.get('pending_since'),'previous_pending_since':record.get('previous_pending_since'),
                'ended_at':None})
        elif event['action']=='request_exception':
            ownership.append({'action':'review_reopened' if 'business_head' in active_roles else 'review_requested',
                              'at':event['at'],'role':'business_head','owner':None,
                              'pending_since':event['at'],'ended_at':None})
        elif event['action'] in ('attest','platform_attest') and observed=='in_review':
            current_roles=set(event['data'].get('approval_statuses') or {})
            for removed_role in active_roles-current_roles:
                prior=next((entry for entry in reversed(ownership) if entry.get('role')==removed_role),{})
                ownership.append({'action':'review_closed','at':event['at'],'role':removed_role,
                                  'owner':prior.get('owner'),'ended_at':event['at']})
            for review_role,status in (event['data'].get('approval_statuses') or {}).items():
                if status!='pending':continue
                assignment=(event['data'].get('approval_assignments') or {}).get(review_role) or {}
                ownership.append({'action':'review_reopened','at':event['at'],'role':review_role,
                    'owner':{key:assignment.get(key) for key in ('user_id','name')} if assignment.get('user_id') else None,
                    'pending_since':event['at'],'ended_at':None})
        elif event['action'] in ('approve','approve_exception','return'):
            person=people.get(event['actor'])
            ownership.append({'action':event['action'],'at':event['at'],'role':event['role'],
                              'owner':{'user_id':event['actor'],'name':person['name'] if person else None},'ended_at':event['at']})
        if event['data'].get('approval_statuses') is not None:active_roles=set(event['data']['approval_statuses'])
    if stages and stages[-1]['state']==state:state_since=stages[-1]['at']
    release_state=release_state if release_state is not None else compact_release(deal,data['releases'].get(deal['id']),book,now=now)
    if state=='approved' and release_state.get('current_revision'):
        if release_state.get('status')=='expired':state='quote_expired';state_since=timestamp(release_state.get('valid_until'))
        elif release_state.get('quote_ready'):state='quote_ready';state_since=timestamp(release_state.get('status_since'))
        elif release_state.get('status') in ('failed','mismatch','not_configured'):state='release_failed';state_since=timestamp(release_state.get('status_since'))
        elif release_state.get('status') in ('pending','processing'):state='release_pending';state_since=timestamp(release_state.get('released_at'))
    if state!=deal['status'] and (not stages or stages[-1]['state']!=state):
        if stages:stages[-1]['ended_at']=state_since
        stages.append({'action':'state_changed','state':state,'at':state_since,'ended_at':None})
    pending=[]
    if state=='in_review' and role!='customer':
        for review_role,approval in sorted(deal.get('approvals',{}).items(),key=lambda item:REVIEW_ROLES.index(item[0]) if item[0] in REVIEW_ROLES else len(REVIEW_ROLES)):
            if approval.get('status')!='pending':continue
            assignment=approval.get('assignment',{});owner=people.get(assignment.get('user_id'))
            available=eligible(owner,review_role,approval)
            viewer=people.get(user);may_review=eligible(viewer,review_role,approval) and (admin or role==review_role)
            requested=timestamp(approval.get('pending_since') or approval.get('at'))
            reopened=[item['at'] for item in ownership if item['action']=='review_reopened' and item['role']==review_role]
            if reopened:requested=max(filter(None,[requested,*reopened]))
            assigned_at=timestamp(assignment.get('at'))
            since=max(filter(None,(requested,assigned_at))) if requested and assigned_at else requested or assigned_at
            if not available:since=requested
            pending.append({'role':review_role,'user_id':assignment.get('user_id'),
                'name':owner['name'] if owner else assignment.get('name'),
                'pending_since':since,'role_pending_since':requested,'assignment_version':assignment.get('version',0),
                'review_cycle':cycle(review_role,approval),'assignment_status':'assigned' if available else 'unavailable' if assignment.get('user_id') else 'unassigned',
                'is_mine':bool(available and assignment.get('user_id')==user),'can_claim':bool(may_review and not available),
                'can_assign':bool(admin or may_review),
                'can_decide':bool(may_review and may_decide(people,user,review_role,approval,admin))})
    actions={
        'draft':('Review & submit','reviews','sales'),
        'changes_requested':('Review changes & resubmit','reviews','sales'),
        'in_review':('Complete pending reviews','reviews',None),
        'approved':('Reconfirm approvals and release' if release_state.get('id') else 'Release reviewed quote','quote','sales'),
        'release_pending':('Check CPQ reconciliation','quote','sales'),
        'release_failed':('Configure CPQ connection' if release_state.get('status')=='not_configured' else 'Resolve CPQ failure and retry','connections' if release_state.get('status')=='not_configured' else 'quote','sales'),
        'quote_ready':('View reconciled quote','quote',None),
        'quote_expired':('Update validity and obtain fresh review','requirements','sales'),
    }
    label,target,assigned=actions.get(state,actions['draft'])
    for item in ownership:
        if item['action'] not in ('review_assigned','review_reopened','review_requested'):continue
        ends=[event['at'] for event in ownership if event['at']>item['at'] and event.get('role')==item['role']]
        ends += [stage['at'] for stage in stages if stage['at'] and stage['at']>item['at'] and stage['state']!='in_review']
        if ends:item['ended_at']=min(ends)
    timeline=sorted(stages+ownership,key=lambda item:item['at'] or '')[-100:]
    next_actions=[{'label':label,'target':target,**({'role':assigned} if assigned else {})}]
    if state in ('draft','changes_requested'):
        next_actions[0]['action']='prepare_review'
    if state=='quote_expired' or state=='approved' and release_state.get('id') and not release_state.get('current_revision'):
        next_actions=[{'label':'Reopen for review','target':'reviews','role':'sales','action':'reopen_review'}]
    if state=='in_review' and role!='customer':
        ordered=sorted(pending,key=lambda item:(item['role']!=role,REVIEW_ROLES.index(item['role']) if item['role'] in REVIEW_ROLES else 99))
        next_actions=[{'label':'Open '+item['role'].replace('_',' ').title()+' review','target':'reviews','role':item['role']} for item in ordered]
    if role=='customer':pending=[];timeline=[];next_actions=[{'label':'Review proposal with your account team','target':'quote'}]
    return {'state':state,'created_at':created,'state_since':state_since,'as_of':now.isoformat(),'pending':pending,
            'can_view_all':bool(admin and role!='customer'),'next_actions':next_actions,
            'history':timeline if history else []}


def decorate(result,deal,data,user,role,admin,book,*,release_state=None):
    result['tracking']=present(deal,data,user,role,admin,book,release_state=release_state)
    if role!='customer':
        result['reviewer_roster']=[{**{key:p[key] for key in ('user_id','name','roles')},
            'eligible_roles':[review_role for review_role,approval in deal.get('approvals',{}).items()
                              if deal['status']=='in_review' and approval.get('status')=='pending' and eligible(p,review_role,approval)]}
            for p in data['people']]
    work=result.get('review_work')
    if work:
        approval=deal.get('approvals',{}).get(role,{})
        work['can_decide']=bool(deal['status']=='in_review' and approval.get('status')=='pending' and may_decide({p['user_id']:p for p in data['people']},user,role,approval,admin))
        work['can_approve']=bool(work.get('can_approve') and work['can_decide'])
    return result


def decision_owner(cur,org,wid,approvals,user,role,admin):
    """Called inside the same locked transaction as the actual review decision."""
    people={p['user_id']:p for p in roster(cur,org,wid)};approval=approvals[role]
    if not eligible(people.get(user),role,approval):raise w.Forbidden('An eligible independent workspace reviewer is required.')
    assignment=approval.get('assignment',{})
    if not may_decide(people,user,role,approval,admin):
        raise w.Forbidden('This review belongs to another person. Reassign it before making a decision.')
    result=deepcopy(approvals)
    if not assignment.get('user_id'):
        result[role]['assignment']={'user_id':user,'name':people[user]['name'],'at':datetime.now(timezone.utc).isoformat(),
                                    'by':user,'version':assignment.get('version',0)+1}
    return result


def assign(user,org,ident,payload):
    from . import service
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager);role,admin=service.access(cur,user,org,wid,payload.get('role'))
        deal=service.load(cur,org,wid,ident);review_role=payload.get('review_role')
        if role=='customer' or review_role not in REVIEW_ROLES:raise w.Forbidden('An eligible review role is required.')
        if type(payload.get('revision')) is not int or payload['revision']!=deal['revision']:raise w.Conflict('The opportunity changed. Reload its review assignments.')
        approval=deal['approvals'].get(review_role)
        if deal['status']!='in_review' or not approval or approval.get('status')!='pending':raise w.Conflict('This review is no longer pending.')
        previous=approval.get('assignment',{})
        if payload.get('review_cycle')!=cycle(review_role,approval) or type(payload.get('assignment_version')) is not int or payload['assignment_version']!=previous.get('version',0):
            raise w.Conflict('This review assignment changed. Reload before assigning it.')
        people={p['user_id']:p for p in roster(cur,org,wid)}
        if not admin and (role!=review_role or not eligible(people.get(user),review_role,approval)):
            raise w.Forbidden('Only a workspace administrator or an eligible reviewer for this role can assign it.')
        action=payload.get('action')
        if action not in ('claim','assign'):raise ValueError('Choose claim or assign.')
        assignee=user if action=='claim' else payload.get('assignee_id')
        if assignee is not None and (not isinstance(assignee,str) or not eligible(people.get(assignee),review_role,approval)):
            raise w.Forbidden('The selected person is not an eligible independent reviewer for this role.')
        if action=='claim' and previous.get('user_id') and eligible(people.get(previous['user_id']),review_role,approval) and previous['user_id']!=user:
            raise w.Conflict('Another reviewer owns this review. Use reassignment to transfer it.')
        if previous.get('user_id')==assignee:raise w.Conflict('This assignment is already current.')
        note=w.text(payload.get('note',''),'Assignment note',1000,minimum=0)
        now=datetime.now(timezone.utc).isoformat();owner={'user_id':assignee,'name':people[assignee]['name']} if assignee else None
        assignment={'user_id':assignee,'name':owner['name'] if owner else None,'by':user,'at':now,'version':previous.get('version',0)+1}
        approvals=deepcopy(deal['approvals']);approvals[review_role]['assignment']=assignment
        cur.execute('UPDATE ntt_deals SET approvals=%s,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s',
                    (versions.canonical(approvals),org,wid,ident))
        service.event(cur,org,wid,ident,deal['revision'],user,role,'review_assigned',
            {'message':'Review assigned to '+owner['name'] if owner and owner['name'] else 'Review ownership updated.',
             'note':note,'review_role':review_role,'review_cycle':cycle(review_role,approval),
             'assignment_version':assignment['version'],'owner':owner,
             'previous_owner':{key:previous.get(key) for key in ('user_id','name')} if previous.get('user_id') else None,
             'pending_since':now,'previous_pending_since':previous.get('at') or approval.get('pending_since') or approval.get('at')})
    return service.detail(user,org,ident,role)
