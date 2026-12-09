"""Read optimizations must preserve fresh validation and immutable audit evidence."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json
import uuid

import pytest

from services.ntt import domain, review, service
from services.ntt.rules import SEED, evaluate
from test_review import dpc_backup_solution
from test_v04_routes import http_workspace, auth


def test_review_reuses_only_same_call_results_for_an_unchanged_design(monkeypatch):
    solution=dpc_backup_solution();book={'version':1,'rules':SEED}
    solution=review.apply_proposal(solution,review.prepare(solution,book)['proposal'])
    expected=review.prepare(solution,book)
    assert expected['assumptions']==[]
    calculated={'calculated_checks':domain.checks(solution),'calculated_rules':evaluate(solution,SEED),
                'calculated_pricing':domain.price(solution)}
    def forbidden(*args,**kwargs):raise AssertionError('Unchanged input was unnecessarily recomputed.')
    for name in ('checks','evaluate','price'):monkeypatch.setattr(review,name,forbidden)
    assert review.prepare(solution,book,**calculated)==expected


def test_review_recomputes_proposed_assumptions_instead_of_reusing_previous_findings(monkeypatch):
    solution=dpc_backup_solution();book={'version':1,'rules':SEED}
    expected=review.prepare(solution,book);seen=[]
    original=review.evaluate
    def evaluate_preview(preview,rules):
        seen.append(deepcopy(preview))
        return original(preview,rules)
    monkeypatch.setattr(review,'evaluate',evaluate_preview)
    assert review.prepare(solution,book,calculated_checks=[],calculated_rules=[],calculated_pricing=domain.price(solution))==expected
    assert len(seen)==1 and seen[0]!=solution
    assert expected['rules'], 'Missing evidence must survive preparation.'


def test_detail_releases_read_transaction_before_processing_and_preserves_role_checks(monkeypatch):
    ident=str(uuid.uuid4());now=datetime.now(timezone.utc);active={'value':False};queries=[]
    solution={'name':'Read-only fixture'}
    class Cursor:
        def execute(self,sql,args):
            assert 'FOR UPDATE' not in sql
            queries.append(sql);self.sql=sql
        def fetchone(self):
            if 'platform_workspaces' in self.sql:return ('workspace',)
            if 'ntt_members' in self.sql:return ('sales',)
            if 'ntt_deals' in self.sql:return (ident,'acme',solution,3,'draft',{},'user',now)
            if 'ntt_rulebooks' in self.sql:return None
            if "action='discount'" in self.sql:return None
            raise AssertionError(self.sql)
        def fetchall(self):return [(3,'user','sales','created',{'message':'Created'},now,str(uuid.uuid4()))]
    @contextmanager
    def transaction(user,org):
        active['value']=True
        try:yield Cursor(),False
        finally:active['value']=False
    monkeypatch.setattr(service.w,'transaction',transaction)
    monkeypatch.setattr(service.w,'get',lambda *args:None)
    from services.platform import scoped_access
    from types import SimpleNamespace
    monkeypatch.setattr(scoped_access,'context',lambda *args:SimpleNamespace(application='ntt'))
    from services.ntt import identity, release, tracking
    monkeypatch.setattr(identity,'enforce_request',lambda *args:None)
    def state(*args):
        assert active['value']
        return {'status':'not_released','quote_ready':False}
    monkeypatch.setattr(release,'summary',state)
    monkeypatch.setattr(tracking,'read_data',lambda *args:{'people':[],'events':{},'releases':{}})
    def render(deal,role,book):
        assert not active['value']
        return {**deal,'validation':{'status':'blocked'}}
    monkeypatch.setattr(service,'public',render)
    result=service.detail('user','org',ident,'sales')
    assert result['revision']==3 and result['validation']['status']=='blocked'
    assert result['events'][0]['detail']['message']=='Created'
    assert not result['release_state']['quote_ready']
    event_queries=[sql for sql in queries if 'FROM ntt_events' in sql]
    assert len(event_queries)==2
    discount_query=next(sql for sql in event_queries if "action='discount'" in sql)
    assert 'LIMIT 1' in discount_query and "detail->'solution'->>'discount'" in discount_query
    with pytest.raises(service.w.Forbidden):service.detail('user','org',ident,'finance')


def test_http_detail_compacts_history_but_preserves_current_proposal_and_durable_audit(http_workspace):
    client,conn=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Read performance',
        'mode':'shared','brief':'Two VMs, backup, no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json;ident=deal['id'];revision=deal['revision'];audit_id=str(uuid.uuid4())
    events=[(audit_id,revision,'revised',{'message':'Saved','solution':deal['solution'],'approvals':{},'template':{'id':'kept'}}),
            (str(uuid.uuid4()),revision,'conversation',{'query':'Superseded','message':'Superseded reply','proposal':{'facts':{}},'preview_solution':deal['solution']}),
            (str(uuid.uuid4()),revision-1,'conversation',{'query':'Previous','message':'Previous reply','proposal':{'facts':{}},'preview_solution':deal['solution']}),
            (str(uuid.uuid4()),revision,'conversation',{'query':'Current','message':'Current reply','proposal':{'facts':{'vm_count':2}},'preview_solution':deal['solution']}),
            (str(uuid.uuid4()),revision,'migration_preview',{'assessment':{'id':'current-assessment'},'candidate':deal['solution']}),
            (str(uuid.uuid4()),revision,'cost_scenario',{'scenario':{'id':'current-cost'}})]
    with conn.cursor() as cur:
        cur.execute('SELECT workspace_id FROM ntt_deals WHERE id=%s',(ident,));wid=cur.fetchone()[0]
        for event_id,rev,action,detail in events:
            cur.execute('INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                        (event_id,'a',wid,ident,rev,'sales-a','sales',action,json.dumps(detail)))
    response=client.get('/ntt/deals/'+ident+'?role=sales',headers=auth())
    assert response.status_code==200,response.json
    assert response.headers['Server-Timing'].startswith('ntt;dur=')
    result=response.json
    assert result['solution']==deal['solution'] and result['checks']==deal['checks']
    assert result['rule_results']==deal['rule_results']
    assert result['migration_preview']['assessment']=={'id':'current-assessment'}
    assert result['cost_scenarios'][0]['id']=='current-cost'
    for event in result['events']:
        assert not {'solution','candidate','assessment','scenario','source_estate','approvals'}&event['detail'].keys()
        if event['action']=='conversation':
            assert event['detail']['query'] and event['detail']['message']
            assert ('preview_solution' in event['detail'])==(event['detail']['query']=='Current')
    assert next(e for e in result['events'] if e['id']==audit_id)['detail']['template']=={'id':'kept'}
    with conn.cursor() as cur:
        cur.execute('SELECT detail FROM ntt_events WHERE id=%s',(audit_id,))
        assert cur.fetchone()[0]['solution']==deal['solution']
        cur.execute("SELECT count(*) FROM ntt_events WHERE deal_id=%s AND detail ? 'preview_solution'",(ident,))
        assert cur.fetchone()[0]==3


def test_design_chat_does_not_reload_the_whole_workspace(http_workspace,monkeypatch):
    from services.ntt import conversation
    client,conn=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Conversation latency',
        'mode':'shared','brief':'10 VMs, backup, no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    before=created.json
    def no_snapshot(*args,**kwargs):raise AssertionError('Chat must not price every unrelated opportunity.')
    monkeypatch.setattr(service,'snapshot',no_snapshot)
    monkeypatch.setattr(conversation,'design',lambda query,deal,history,**kwargs:{'message':'Review backup scope.',
        'proposal':{'answers':{},'facts':{},'components':[]},'query':query,'solution_revision':deal['revision']})
    reply=client.post('/ntt/deals/'+before['id']+'/research',headers=auth(),json={'role':'sales','kind':'design','query':'All backup'})
    assert reply.status_code==200 and reply.json['proposal_id'],reply.json
    unchanged=client.get('/ntt/deals/'+before['id']+'?role=sales',headers=auth()).json
    assert unchanged['revision']==before['revision'] and unchanged['solution']==before['solution']
    denied=client.post('/ntt/deals/'+before['id']+'/research',headers=auth('product-token'),json={'role':'product','kind':'design','query':'All backup'})
    assert denied.status_code==403


def test_repeated_inventory_previews_keep_one_graph_and_all_messages(http_workspace):
    from pathlib import Path
    client,conn=http_workspace
    deal=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme',
        'name':'Large conversation','mode':'dedicated','brief':'85 VMs, backup, no DR',
        'request_id':str(uuid.uuid4())}).json
    preview=deepcopy(deal['solution'])
    preview['workloads']=json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_85_workloads.json').read_text())['workloads']
    with conn.cursor() as cur:
        cur.execute('SELECT workspace_id FROM ntt_deals WHERE id=%s',(deal['id'],));wid=cur.fetchone()[0]
        for i in range(25):
            service.event(cur,'a',wid,deal['id'],deal['revision'],'sales-a','sales','conversation',
                          {'query':str(i),'message':'Review proposed requirements','proposal':{'facts':{}},'preview_solution':preview})
        cur.execute("SELECT detail FROM ntt_events WHERE deal_id=%s AND action='conversation'",(deal['id'],))
        baseline_bytes=len(json.dumps([r[0] for r in cur.fetchall()]).encode())
    result=client.get('/ntt/deals/'+deal['id'],headers=auth()).json
    messages=[e['detail'] for e in result['events'] if e['action']=='conversation']
    assert len(messages)==25 and sum('preview_solution' in e for e in messages)==1
    assert next(e for e in messages if 'preview_solution' in e)['query']=='24'
    current_bytes=len(json.dumps(messages).encode())
    assert current_bytes < baseline_bytes*.06
    print(f'85-VM history payload: {baseline_bytes} -> {current_bytes} bytes ({100*(1-current_bytes/baseline_bytes):.1f}% reduction)')
