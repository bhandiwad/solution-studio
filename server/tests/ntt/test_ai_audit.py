"""Actual provider receipts and restricted harness ledger; no external model calls."""
import asyncio
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from types import SimpleNamespace
from uuid import uuid4
import pytest
from services.ntt import ai, ai_audit, architecture_judge, service
from services.platform import workspaces as w
from test_walkthrough_acceptance import isolated_workspace, ORG


@pytest.mark.parametrize('usage,expected',[
    ({'input_tokens':123,'output_tokens':17,'input_token_details':{'cache_read':25},'output_token_details':{'reasoning':3}},'provider_reported'),
    ({'prompt_tokens':123,'completion_tokens':17,'prompt_tokens_details':{'cached_tokens':25},'completion_tokens_details':{'reasoning_tokens':3}},'provider_reported'),
    ({},'estimated'),
])
def test_provider_receipts_account_for_usage_without_sdk_retries(usage,expected):
    records=[]
    class Client:
        async def ainvoke(self,messages):
            return SimpleNamespace(content='{"ok":true}',usage_metadata=usage,response_metadata={'finish_reason':'stop'})
    def factory(*args,**kwargs):
        assert kwargs['max_retries']==0
        return Client()
    provider=ai.PlatformProvider({},model_factory=factory,audit=lambda kind,data:records.append((kind,data)))
    result=asyncio.run(provider.generate(SimpleNamespace(model_ref='design',model_name='fixture'),'Instructions',[{'role':'user','content':'10 VMs'}],[],100,2))
    assert [r[0] for r in records]==['request','response']
    assert records[0][1]['messages'][1]['content']=='10 VMs'
    assert records[1][1]['usage_source']==expected
    if usage:
        assert (result.input_tokens,result.output_tokens,result.cached_tokens,result.reasoning_tokens)==(123,17,25,3)
    else:assert result.input_tokens>0 and result.output_tokens>0


def test_failed_call_is_not_zero_token_success_or_raw_exception():
    records=[]
    class Client:
        async def ainvoke(self,messages):raise TimeoutError('api_key=secret-should-not-appear')
    provider=ai.PlatformProvider({},model_factory=lambda *a,**k:Client(),audit=lambda kind,data:records.append((kind,data)))
    with pytest.raises(TimeoutError):asyncio.run(provider.generate(SimpleNamespace(model_ref='design',model_name='fixture'),'Instructions',[],[],100,1))
    assert [r[0] for r in records]==['request','failure']
    assert 'secret-should-not-appear' not in json.dumps(records)
    assert 'input_tokens' not in records[-1][1]


def test_audit_redacts_credentials_without_erasing_normal_context():
    value={'messages':[{'content':'30 VMs; api_key=private-value; password="secret"'}],'authorization':'Bearer abc','token_count':42}
    redacted=ai_audit.redact(value)
    assert 'private-value' not in json.dumps(redacted) and 'secret' not in json.dumps(redacted)
    assert '30 VMs' in json.dumps(redacted) and redacted['token_count']==42
    assert value['authorization']=='Bearer abc'


def test_coordination_is_not_a_model_call_and_legacy_usage_is_explicit():
    now=datetime.now(timezone.utc)
    events=[{'kind':'model.started','created_at':now,'data':{'agent':'rfp-coordinator','meter':{'call_id':'coordinator'}}},
            {'kind':'model.started','created_at':now,'data':{'agent':'rfp-technical','meter':{'call_id':'actual'},'configured_model':'test'}},
            {'kind':'model.completed','created_at':now,'data':{'agent':'rfp-technical','meter':{'call_id':'actual'},'input_tokens':20,'output_tokens':8}}]
    calls=ai_audit.calls(events)
    assert len(calls)==1 and calls[0]['usage_source']=='legacy_recorded'
    assert not calls[0]['details_available']


def test_architecture_snapshot_retains_every_connection_and_included_billing():
    from test_dpc_planning_offer import candidate
    from services.ntt import domain
    solution,_=candidate(dr_scope='all')
    deal={'revision':1,'solution':solution,'pricing':domain.price(solution),'checks':domain.checks(solution)}
    snapshot=architecture_judge.review_snapshot(deal)
    assert len(json.dumps(snapshot).encode())<350_000
    assert len(snapshot['nodes'])==len(solution['nodes'])
    for node,original in zip(snapshot['nodes'],solution['nodes']):
        if original.get('note'):assert snapshot['node_notes'][node['note_index']]==original['note']
    reconstructed=[(snapshot['nodes'][a]['id'],snapshot['nodes'][b]['id'],*snapshot['relationship_types'][c]) for a,b,c in snapshot['connections']]
    assert reconstructed==[(e['source'],e['target'],e.get('kind','dependency'),e.get('label','')) for e in solution['edges']]
    vip=next(n for n in snapshot['nodes'] if n['management'].get('role')=='api_load_balancer')
    assert vip['management']['cost_treatment']=='included' and vip['management']['covered_by']


@pytest.fixture
def ledger(monkeypatch):
    from sqlalchemy import create_engine, event, text
    from sqlalchemy.engine import URL
    from pandita_harness.agent.storage import migrate
    url=URL.create('postgresql+psycopg2',username=os.environ['POSTGRES_USER'],password=os.environ['POSTGRES_PASSWORD'],host=os.environ['POSTGRES_HOST'],port=int(os.environ['POSTGRES_PORT']),database=os.environ['POSTGRES_DB'])
    admin=create_engine(url,hide_parameters=True)
    migrate(admin)
    with admin.begin() as conn:
        conn.execute(text("DO $$ BEGIN IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='ntt_agent_runtime') THEN CREATE ROLE ntt_agent_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS; END IF; END $$"))
        conn.execute(text('GRANT USAGE ON SCHEMA agent TO ntt_agent_runtime'))
        conn.execute(text('GRANT SELECT ON agent.schema_version,agent.workspace_policies TO ntt_agent_runtime'))
        conn.execute(text('GRANT SELECT,INSERT,UPDATE ON agent.sessions TO ntt_agent_runtime'))
        conn.execute(text('GRANT SELECT,INSERT ON agent.events,agent.commands TO ntt_agent_runtime'))
    restricted=create_engine(url,hide_parameters=True)
    @event.listens_for(restricted,'connect')
    def restrict(conn,_):
        with conn.cursor() as cur:cur.execute('SET ROLE ntt_agent_runtime')
        conn.commit()
    monkeypatch.setattr(ai,'engine',lambda:restricted)
    yield restricted
    restricted.dispose();admin.dispose()


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST')!='1',reason='Restricted ledger integration is opt-in')
def test_actual_harness_receipts_paging_permissions_and_advisory_judge(isolated_workspace,ledger,monkeypatch):
    from chat.backend.agent import providers
    from services.platform import governance
    monkeypatch.setattr(governance,'require_unintegrated',lambda *a,**k:None)
    class Client:
        async def ainvoke(self,messages):
            return SimpleNamespace(content=json.dumps({'assessment':'insufficient_data','summary':'Confirm recovery scope.','findings':[]}),usage_metadata={'input_tokens':123,'output_tokens':17},response_metadata={'finish_reason':'stop'})
    monkeypatch.setattr(providers,'create_chat_model',lambda *a,**k:Client())
    deal=service.create('fixture-sales',ORG,{'request_id':str(uuid4()),'role':'sales','customer_id':'acme','name':'Audit qualification','mode':'shared','brief':'10 RHEL 9 VMs, 1 TB storage, backup and DR'})
    before=deepcopy(deal)
    result=architecture_judge.review('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision']})
    assert result['advisory'] and result['harness']['purpose']=='architecture-review'
    after=service.detail('fixture-sales',ORG,deal['id'],'sales')
    assert after['solution']==before['solution'] and after['pricing']==before['pricing'] and after['approvals']==before['approvals']
    rows=ai_audit.listing('fixture-architect',ORG,{'role':'architect','days':7})
    assert len(rows['items'])==1
    row=rows['items'][0]
    assert row['calls']==1 and row['input_tokens']==123 and row['output_tokens']==17 and row['capture']=='detailed'
    detail=ai_audit.detail('fixture-architect',ORG,row['id'],'architect')
    assert len(detail['calls'])==1 and detail['calls'][0]['usage_source']=='provider_reported'
    receipt=ai_audit.detail('fixture-architect',ORG,row['id'],'architect',detail['calls'][0]['id'])
    assert receipt['records']['request']['messages'] and receipt['records']['response']['response']
    assert 'native_reasoning_context' not in json.dumps(receipt)
    cursor=row['updated_at']+'|'+row['id']
    assert ai_audit.listing('fixture-architect',ORG,{'role':'architect','before':cursor})['items']==[]
    for role in ('sales','customer','product','finance'):
        with pytest.raises(w.Forbidden):ai_audit.listing('fixture-'+role,ORG,{'role':'architect'})
    with pytest.raises(w.NotFound):ai_audit.detail('fixture-architect',ORG,str(uuid4()),'architect')
    with pytest.raises(w.NotFound):ai_audit.detail('fixture-architect',ORG,row['id'],'architect','not-a-call')
    with pytest.raises(w.Conflict):architecture_judge.review('fixture-sales',ORG,deal['id'],{'role':'sales','revision':999})
    with pytest.raises(ValueError):ai_audit.listing('fixture-architect',ORG,{'days':1000})


def test_audit_subject_names_are_scoped_and_resolve_deals_and_rfps(monkeypatch):
    deal_id,rfp_id=str(uuid4()),str(uuid4())
    class Cursor:
        def execute(self,sql,params):
            assert 'org_id=%s AND workspace_id=%s' in sql
            assert params[:2]==('org-a','workspace-a')
            assert set(params[2])=={deal_id,rfp_id}
            self.sql=sql
        def fetchall(self):
            if 'FROM ntt_deals' in self.sql:
                return [(deal_id,'acme','Migration assessment')]
            assert "document->>'context_customer_name'" in self.sql
            return [(rfp_id,'Cloud RFP.pdf','Example Customer')]
    @contextmanager
    def transaction(user,org):
        assert (user,org)==('user-a','org-a')
        yield Cursor(),None
    monkeypatch.setattr(w,'transaction',transaction)
    monkeypatch.setattr(service,'workspace',lambda *a,**k:'workspace-a')
    result=ai_audit._subject_names('user-a','org-a',[deal_id,rfp_id,'not-a-uuid'])
    assert result[deal_id]['subject_name']=='Migration assessment'
    assert result[deal_id]['subject_kind']=='deal'
    assert result[rfp_id]['customer_name']=='Example Customer'
