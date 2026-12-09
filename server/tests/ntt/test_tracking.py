"""Named review ownership, lifecycle clocks and release-state consistency."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import uuid

import pytest

from services.ntt import domain, release, rules, tracking
from test_v04_routes import http_workspace, auth

NOW=datetime(2026,10,16,12,tzinfo=timezone.utc)
T0=(NOW-timedelta(days=5)).isoformat()
T1=(NOW-timedelta(days=3)).isoformat()
T2=(NOW-timedelta(days=2)).isoformat()
T3=(NOW-timedelta(days=1)).isoformat()


def person(user='architect-a',role='architect',name='Architect A',admin=False):
    return {'user_id':user,'name':name,'roles':list(tracking.REVIEW_ROLES) if admin else [role],'administrator':admin}


def event(action,at,*,role='sales',data=None,revision=2,actor='sales-a'):
    return {'action':action,'at':at,'role':role,'actor':actor,'revision':revision,'data':data or {}}


def case():
    solution=domain.new_solution('Tracked design','shared','Two VMs, backup, no DR')
    approval={'status':'pending','requested_by':'sales-a','at':T1,'solution_revision':2}
    deal={'id':'deal','solution':solution,'status':'in_review','revision':4,'approvals':{'architect':approval,'product':deepcopy(approval)}}
    data={'people':[person(),person('product-a','product','Product A'),person('admin-a','demo-admin','Workspace Admin',True)],
          'events':{'deal':[event('created',T0,revision=1),event('submit',T1)]},'releases':{}}
    book={'version':1,'rules':rules.SEED}
    return deal,data,book


def test_created_and_stage_clocks_do_not_reset_on_draft_save_or_another_review_decision():
    deal,data,book=case()
    data['events']['deal'].append(event('approve',T2,role='product',data={'approval_statuses':{'product':'approved','architect':'pending'}}))
    result=tracking.present(deal,data,'architect-a','architect',False,book,now=NOW)
    assert result['created_at']==T0 and result['state_since']==T1
    assert result['pending'][0]['pending_since']==T1
    assert result['pending'][0]['assignment_status']=='unassigned' and result['pending'][0]['name'] is None
    assert result['pending'][0]['can_claim'] and not result['pending'][0]['is_mine']
    assert result['next_actions'][0]['role']=='architect'
    deal['status']='draft';deal['approvals']={}
    data['events']['deal']=[event('created',T0,revision=1),event('save',T1)]
    assert tracking.present(deal,data,'sales-a','sales',False,book,now=NOW)['state_since']==T0


@pytest.mark.parametrize('status',['draft','changes_requested'])
def test_sales_next_action_opens_review_preparation_without_claiming_a_review_is_pending(status):
    deal,data,book=case();deal['status']=status;deal['approvals']={}
    result=tracking.present(deal,data,'sales-a','sales',False,book,now=NOW)
    assert result['pending']==[]
    action=result['next_actions'][0]
    assert action['action']=='prepare_review' and action['target']=='reviews' and action['role']=='sales'
    assert 'submit' in action['label']
    customer=tracking.present(deal,data,'customer-a','customer',False,book,now=NOW)
    assert 'action' not in customer['next_actions'][0]


def test_return_hides_other_pending_roles_and_resubmission_starts_new_cycle():
    deal,data,book=case();old=tracking.cycle('architect',deal['approvals']['architect'])
    deal['status']='changes_requested'
    data['events']['deal'].append(event('return',T2,role='product'))
    result=tracking.present(deal,data,'architect-a','architect',False,book,now=NOW)
    assert result['pending']==[] and result['state_since']==T2
    assert result['history'][1]['ended_at']==T2
    deal['status']='in_review';deal['approvals']['architect']['at']=T3
    data['events']['deal'].append(event('submit',T3,revision=4))
    result=tracking.present(deal,data,'architect-a','architect',False,book,now=NOW)
    assert result['state_since']==T3 and result['pending'][0]['pending_since']==T3
    assert result['pending'][0]['review_cycle']!=old


def test_reassignment_and_evidence_reopen_preserve_previous_owner_intervals():
    deal,data,book=case()
    first={'user_id':'architect-a','name':'Architect A'};second={'user_id':'admin-a','name':'Workspace Admin'}
    data['events']['deal'] += [
        event('review_assigned',T1,data={'review_role':'architect','owner':first,'pending_since':T1}),
        event('review_assigned',T2,data={'review_role':'architect','owner':second,'previous_owner':first,'pending_since':T2,'previous_pending_since':T1}),
        event('attest',T3,role='delivery',data={'approval_statuses':{'architect':'pending'},'approval_assignments':{'architect':second}})]
    deal['approvals']['architect']['assignment']={**second,'at':T2,'version':2}
    result=tracking.present(deal,data,'admin-a','architect',True,book,now=NOW)
    pending=result['pending'][0]
    assert pending['name']=='Workspace Admin' and pending['is_mine']
    assert pending['pending_since']==T3
    ownership=[h for h in result['history'] if h['action'] in ('review_assigned','review_reopened')]
    assert [h['ended_at'] for h in ownership]==[T2,T3,None]
    assert ownership[1]['previous_owner']==first and ownership[1]['previous_pending_since']==T1


def test_disabled_or_moved_owner_is_unavailable_not_an_eligible_named_reviewer():
    deal,data,book=case()
    deal['approvals']['architect']['assignment']={'user_id':'removed','name':'Former reviewer','at':T2,'version':1}
    result=tracking.present(deal,data,'architect-a','architect',False,book,now=NOW)
    row=result['pending'][0]
    assert row['assignment_status']=='unavailable' and row['name']=='Former reviewer'
    assert row['can_claim'] and row['pending_since']==T1 and not row['is_mine']


def test_customer_has_no_internal_roster_queue_or_history_and_unknown_origin_is_null():
    deal,data,book=case();data['events']={}
    result={'review_work':{'can_approve':True}}
    tracking.decorate(result,deal,data,'customer-a','customer',False,book)
    assert 'reviewer_roster' not in result
    assert result['tracking']['pending']==[] and result['tracking']['history']==[]
    assert result['tracking']['created_at'] is None and result['tracking']['state_since'] is None


def test_removed_or_rerequested_business_review_closes_prior_owner_interval():
    deal,data,book=case()
    data['events']['deal'] += [event('request_exception',T1,data={'approval_statuses':{'business_head':'pending','architect':'pending'}}),
        event('review_assigned',T2,data={'review_role':'business_head','owner':{'user_id':'admin-a','name':'Workspace Admin'},'pending_since':T2}),
        event('attest',T3,data={'approval_statuses':{'architect':'pending'}})]
    result=tracking.present(deal,data,'admin-a','architect',True,book,now=NOW)
    previous=next(item for item in result['history'] if item['action']=='review_assigned')
    assert previous['ended_at']==T3
    assert any(item['action']=='review_closed' and item['role']=='business_head' for item in result['history'])
    data['events']['deal'][-1]=event('request_exception',T3,data={'approval_statuses':{'business_head':'pending','architect':'pending'}})
    repeated=tracking.present(deal,data,'admin-a','architect',True,book,now=NOW)
    assert next(item for item in repeated['history'] if item['action']=='review_assigned')['ended_at']==T3


def test_return_capability_is_owner_bound_but_not_blocked_by_open_findings():
    deal,data,book=case()
    deal['approvals']['architect']['assignment']={'user_id':'architect-a','name':'Architect A','at':T2,'version':1}
    result={'review_work':{'can_approve':False}}
    tracking.decorate(result,deal,data,'architect-a','architect',False,book)
    assert result['review_work']['can_decide'] and not result['review_work']['can_approve']
    result={'review_work':{'can_approve':True}}
    tracking.decorate(result,deal,data,'admin-a','architect',True,book)
    assert not result['review_work']['can_decide'] and not result['review_work']['can_approve']


@pytest.mark.parametrize('status,expected',[('pending','release_pending'),('processing','release_pending'),('failed','release_failed'),('mismatch','release_failed'),('not_configured','release_failed'),('reconciled','quote_ready')])
def test_release_status_never_implies_sent_and_stale_bindings_never_quote_ready(status,expected):
    deal,data,book=case();deal['status']='approved'
    binding=release.approval_binding(deal['solution'],book)
    deal['approvals']={role:{'status':'approved','actor':'admin-a','decided_at':T2,**binding} for role in release.required_roles(deal['solution'])}
    record={'id':'release','revision':4,'released_at':T2,'status_since':T3,'status':status,'binding':binding,'valid_until':(NOW+timedelta(days=1)).isoformat()}
    data['releases']['deal']=record
    state=tracking.present(deal,data,'sales-a','sales',False,book,now=NOW)
    assert state['state']==expected and 'sent' not in json.dumps(state).lower()
    record['revision']=3
    stale=tracking.present(deal,data,'sales-a','sales',False,book,now=NOW)
    assert stale['state']=='approved' and stale['next_actions'][0]['action']=='reopen_review'
    record['revision']=4
    changed=tracking.present(deal,data,'sales-a','sales',False,{**book,'version':2},now=NOW)
    assert changed['state']==expected  # A publication counter alone is not a policy change.
    record['valid_until']=T3
    expired=tracking.present(deal,data,'sales-a','sales',False,book,now=NOW)
    assert expired['state']=='quote_expired' and expired['state_since']==T3


def test_full_release_and_compact_list_use_matching_state_clocks_and_current_price_binding(monkeypatch):
    from services.ntt import rule_store, dpc
    deal,data,book=case();deal['status']='approved'
    deal['solution']=dpc.activate(deal['solution'])
    assert domain.price(deal['solution'])['monthly']>0
    binding=release.approval_binding(deal['solution'],book)
    deal['approvals']={role:{'status':'approved','actor':'admin-a','decided_at':T2,**binding} for role in release.required_roles(deal['solution'])}
    snapshot={'binding':binding,'valid_until':'2099-01-01T00:00:00+00:00'}
    record={'id':'release','revision':4,'released_at':T2,'status_since':T3,'status':'reconciled','binding':binding,'valid_until':snapshot['valid_until']}
    class Cursor:
        def execute(self,*args):pass
        def fetchone(self):return ('release',4,rules.signature(snapshot),datetime.fromisoformat(T2),'reconciled',{},snapshot,datetime.fromisoformat(T3))
    monkeypatch.setattr(rule_store,'current',lambda *args:book)
    full=release.summary(Cursor(),'org','workspace',deal)
    compact=tracking.compact_release(deal,record,book,now=NOW)
    assert full['quote_ready'] and compact['quote_ready']
    assert full['status_since']==compact['status_since']==T3
    deal['solution']['discount']+=1
    assert not release.summary(Cursor(),'org','workspace',deal)['quote_ready']
    assert not tracking.compact_release(deal,record,book,now=NOW)['quote_ready']


def submit(client,monkeypatch,*,role='sales',token='sales-token',discount=None):
    from services.ntt import workflow
    monkeypatch.setattr(workflow,'dispatch',lambda *args:None)
    created=client.post('/ntt/deals',headers=auth(token),json={'role':role,'customer_id':'acme','name':'Assigned review',
        'mode':'shared','brief':'Two Linux VMs, backup, no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json
    if discount is not None:
        saved=client.post('/ntt/deals/'+deal['id'],headers=auth(token),json={'role':role,'revision':deal['revision'],
            'action':'discount','discount':discount,'note':'Customer requests a three-year commitment discount.'})
        assert saved.status_code==200,saved.json
        deal=saved.json
    expected_roles=deal['review_plan']['review_roles']
    response=client.post('/ntt/deals/'+deal['id'],headers=auth(token),json={'role':role,'revision':deal['revision'],
        'action':'submit','review_token':deal['review_plan']['token'],'confirm_defaults':True})
    assert response.status_code==200,response.json
    assert set(response.json['approvals'])==set(expected_roles)
    return response.json


def test_saved_discount_routes_to_finance_and_submission_replaces_sales_preparation(http_workspace,monkeypatch):
    client,_=http_workspace
    result=submit(client,monkeypatch,discount=15)
    assert result['solution']['discount']==15
    assert result['tracking']['state']=='in_review'
    assert 'finance' in result['approvals']
    assert set(item['role'] for item in result['tracking']['pending'])==set(result['approvals'])
    assert all(item.get('action')!='prepare_review' and item['target']=='reviews' for item in result['tracking']['next_actions'])


def assignment_body(deal,role='architect',**values):
    row=next(item for item in deal['tracking']['pending'] if item['role']==role)
    return {'role':role,'review_role':role,'revision':deal['revision'],'review_cycle':row['review_cycle'],
            'assignment_version':row['assignment_version'],'action':'claim',**values}


def test_assignment_uses_real_roles_concurrency_independence_and_preserves_design_revision(http_workspace,monkeypatch):
    client,conn=http_workspace;deal=submit(client,monkeypatch);path='/ntt/deals/'+deal['id']+'/review-assignment'
    body=assignment_body(deal)
    assert client.post(path,json=body).status_code==401
    assert client.post(path,headers=auth(),json=body).status_code==403
    assert client.post(path,headers=auth('other-token'),json=body).status_code==404
    assigned=client.post(path,headers=auth('architect-token'),json=body)
    assert assigned.status_code==200,assigned.json
    current=assigned.json
    assert current['revision']==deal['revision'] and current['solution']==deal['solution']
    assert next(p for p in current['tracking']['pending'] if p['role']=='architect')['name']=='Architect A'
    assert client.post(path,headers=auth('architect-token'),json=body).status_code==409
    wrong=client.post(path,headers=auth('architect-token'),json=assignment_body(current,action='assign',assignee_id='product-a'))
    assert wrong.status_code==403
    wrong=client.post(path,headers=auth('architect-token'),json=assignment_body(current,action='assign',assignee_id='admin-b'))
    assert wrong.status_code==403
    # Administrators must explicitly transfer another person's review before deciding.
    blocked=client.post('/ntt/deals/'+deal['id'],headers=auth('admin-token'),json={'role':'architect','action':'return','revision':current['revision'],'note':'Please resolve the requested architecture corrections.'})
    assert blocked.status_code==403
    transfer=client.post(path,headers=auth('admin-token'),json=assignment_body(current,role='architect',action='assign',assignee_id='admin-a'))
    assert transfer.status_code==200,transfer.json
    assigned=transfer.json
    returned=client.post('/ntt/deals/'+deal['id'],headers=auth('admin-token'),json={'role':'architect','action':'return','revision':assigned['revision'],'note':'Please resolve the requested architecture corrections.'})
    assert returned.status_code==200,returned.json
    assert returned.json['tracking']['state']=='changes_requested' and returned.json['tracking']['pending']==[]
    assert returned.json['pending']==[]
    assert client.post(path,headers=auth('architect-token'),json=assignment_body(assigned)).status_code==409
    snapshot=client.get('/ntt?role=sales',headers=auth()).json
    card=next(row for row in snapshot['deals'] if row['id']==deal['id'])
    assert card['tracking']['state']=='changes_requested' and card['tracking']['created_at']==returned.json['tracking']['created_at']
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM ntt_events WHERE deal_id=%s AND action='review_assigned'",(deal['id'],))
        assert cur.fetchone()[0]==2


def test_disabled_reviewer_is_not_selectable_and_cannot_decide(http_workspace,monkeypatch):
    client,conn=http_workspace;deal=submit(client,monkeypatch);path='/ntt/deals/'+deal['id']+'/review-assignment'
    claimed=client.post(path,headers=auth('architect-token'),json=assignment_body(deal));assert claimed.status_code==200
    with conn.cursor() as cur:cur.execute("UPDATE platform_workspace_members SET enabled=false WHERE user_id='architect-a'")
    current=client.get('/ntt/deals/'+deal['id']+'?role=sales',headers=auth()).json
    row=next(item for item in current['tracking']['pending'] if item['role']=='architect')
    assert row['assignment_status']=='unavailable'
    assert 'architect-a' not in {p['user_id'] for p in current['reviewer_roster']}
    denied=client.post(path,headers=auth('admin-token'),json=assignment_body(current,action='assign',assignee_id='architect-a'))
    assert denied.status_code==403
    decision=client.post('/ntt/deals/'+deal['id'],headers=auth('architect-token'),json={'role':'architect','action':'return','revision':current['revision'],'note':'No longer an active member.'})
    assert decision.status_code==404


def test_requester_cannot_claim_own_review_and_forged_cycle_is_rejected(http_workspace,monkeypatch):
    client,conn=http_workspace;deal=submit(client,monkeypatch,role='architect',token='architect-token')
    path='/ntt/deals/'+deal['id']+'/review-assignment'
    claim=client.post(path,headers=auth('architect-token'),json=assignment_body(deal))
    assert claim.status_code==403
    forged=client.post(path,headers=auth('admin-token'),json=assignment_body(deal,review_cycle='stale-cycle'))
    assert forged.status_code==409
    assigned=client.post(path,headers=auth('admin-token'),json=assignment_body(deal,action='assign',assignee_id='architect-a'))
    assert assigned.status_code==403


def test_reopening_a_reviewed_proposal_preserves_origin_and_clears_stale_reviews(http_workspace,monkeypatch):
    client,conn=http_workspace;deal=submit(client,monkeypatch)
    # Rollback-only fixture for the already-reviewed state; reopening must remove
    # every old approval rather than treating this fixture as a released quote.
    with conn.cursor() as cur:
        cur.execute("UPDATE ntt_deals SET status='approved' WHERE id=%s",(deal['id'],))
    denied=client.post('/ntt/deals/'+deal['id'],headers=auth('product-token'),json={'role':'product','action':'reopen_review','revision':deal['revision']})
    assert denied.status_code==403
    response=client.post('/ntt/deals/'+deal['id'],headers=auth(),json={'role':'sales','action':'reopen_review','revision':deal['revision']})
    assert response.status_code==200,response.json
    result=response.json
    assert result['status']=='draft' and result['revision']==deal['revision']+1
    assert result['approvals']=={} and result['tracking']['pending']==[]
    assert result['tracking']['created_at']==deal['tracking']['created_at']
    assert result['solution']==deal['solution']
