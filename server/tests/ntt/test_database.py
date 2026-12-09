"""Rollback-only PostgreSQL fixture: real RLS, membership checks and atomic audit."""
import os
import uuid
from datetime import date,timedelta
from contextlib import contextmanager
import psycopg2
import pytest
from scoped_access_fixture import create_access_tables, configure_access
from services.platform import versions, workspaces as w
from services.platform.schema import TABLES
from services.ntt import service
from services.ntt.domain import REQUIREMENTS


@pytest.mark.skipif(os.getenv('PLATFORM_DB_TEST')!='1',reason='Database opt-in required')
def test_deal_revision_roles_approvals_and_audit(monkeypatch):
    conn=psycopg2.connect(**{k:os.environ[v] for k,v in {'dbname':'POSTGRES_DB','user':'POSTGRES_USER','password':'POSTGRES_PASSWORD','host':'POSTGRES_HOST','port':'POSTGRES_PORT'}.items()})
    suffix=uuid.uuid4().hex[:12];schema='workspace_test_'+suffix;role='workspace_role_'+suffix
    class Connection:
        def cursor(self):return conn.cursor()
        def commit(self):pass
        def rollback(self):
            with conn.cursor() as cur:cur.execute('ROLLBACK TO SAVEPOINT service_call')
    class Pool:
        @contextmanager
        def get_connection(self):
            with conn.cursor() as cur:cur.execute('SAVEPOINT service_call')
            try:yield Connection()
            finally:
                with conn.cursor() as cur:cur.execute('RELEASE SAVEPOINT service_call')
    def scope(cur,_,user,**kwargs):
        cur.execute('SELECT org_id FROM users WHERE id=%s',(user,));row=cur.fetchone();org=row[0] if row else None
        cur.execute("SELECT set_config('myapp.current_org_id',%s,true)",(org or '',));return org
    try:
        with conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{schema}"');cur.execute(f'SET LOCAL search_path TO "{schema}"')
            cur.execute('CREATE TABLE organizations(id VARCHAR(255) PRIMARY KEY)');cur.execute("INSERT INTO organizations VALUES('a'),('b')")
            cur.execute('CREATE TABLE users(id TEXT PRIMARY KEY,org_id TEXT,name TEXT,email TEXT)')
            cur.execute("INSERT INTO users VALUES('admin-a','a','Admin A','admin-a@example.test'),('reader','a','Reader','reader@example.test'),('other','a','Other','other@example.test'),('admin-b','b','Admin B','admin-b@example.test')")
            for table in ('platform_versions','platform_workspaces','platform_workspace_members','platform_workspace_events',*[key for key in TABLES if key.startswith('ntt_')]):
                cur.execute(TABLES[table]);cur.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');cur.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
                cur.execute(f"CREATE POLICY tenant ON {table} USING(org_id=current_setting('myapp.current_org_id',true)) WITH CHECK(org_id=current_setting('myapp.current_org_id',true))")
            create_access_tables(cur)
            cur.execute(f'CREATE ROLE "{role}" NOLOGIN NOSUPERUSER NOBYPASSRLS');cur.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO "{role}"')
            cur.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA "{schema}" TO "{role}"')
            cur.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA "{schema}" TO "{role}"');cur.execute(f'SET LOCAL ROLE "{role}"')
        monkeypatch.setattr(versions,'db_pool',Pool());monkeypatch.setattr(versions,'set_rls_context',scope)
        configure_access(monkeypatch, conn, [('admin-' + org, org) for org in ('a', 'b')],
                         [('reader', 'a', 'operator')])
        monkeypatch.setattr(w,'enforce_with_reload',lambda user,org,res,action:action=='read' or user=='admin-'+org)
        from sample_estate import sample_estate
        from services.ntt import rule_store
        from services.ntt.rules import SEED as legacy_rules
        monkeypatch.setattr(rule_store,'SEED',legacy_rules)
        create_solution=service.new_solution
        monkeypatch.setattr(service,'new_solution',sample_estate)
        wid=service.bootstrap('admin-a','a')['workspace_id']
        monkeypatch.setattr(service,'new_solution',create_solution)
        snap=service.snapshot('admin-a','a','sales')
        assert len(snap['deals'])==2 and snap['administrator']
        template_request={'role':'sales','customer_id':'acme','name':'Container service','mode':'shared','template_id':'kubernetes','template_version':service.blueprints.VERSION,'parameters':{'workers':5},'request_id':str(uuid.uuid4())}
        with pytest.raises(w.Forbidden):service.create('admin-a','a',{**template_request,'role':'finance'})
        cluster=service.create('admin-a','a',template_request)
        assert cluster['solution']['platform']=='openshift_virtualization'
        assert len(cluster['solution']['guest_clusters'][0]['worker_ids'])==5
        assert not cluster['pricing']['complete']
        assert service.create('admin-a','a',template_request)['id']==cluster['id']
        created=service.detail('admin-a','a',cluster['id'],'sales')['events'][0]
        assert created['detail']['template']['id']=='kubernetes'
        with pytest.raises(w.Conflict):service.create('admin-a','a',{**template_request,'parameters':{'workers':6}})

        from test_intake import workbook_bytes, HEAD, ROW
        migration=service.create('admin-a','a',{'role':'sales','customer_id':'acme','name':'Migration assessment',
            'mode':'dedicated','brief':'Existing estate migration','entry_intent':'migration','migration_target':'ntt_dpc',
            'request_id':str(uuid.uuid4())})
        mid=migration['id']
        inventory=service.intake_preview('admin-a','a',mid,workbook_bytes([HEAD,ROW]),'inventory.xlsx','sales','openshift_virtualization',1)
        migration=service.mutate('admin-a','a',mid,{'role':'sales','revision':1,'action':'intake_apply','intake_id':inventory['intake_id']})
        assessment=service.migration_preview('admin-a','a',mid,{'role':'sales','revision':2,'options':{'settings':{'target':'ntt_dpc'}}})
        assert service.detail('admin-a','a',mid,'sales')['revision']==2
        planning=service.migration_preview('admin-a','a',mid,{'role':'sales','revision':2,'options':{'settings':{'target':'ntt_dpc','use_planning_defaults':True}}})
        assert planning['assessment']['tco']['mode']=='planning_defaults'
        assert planning['assessment']['tco']['target_bom']['monthly'] is not None
        assert planning['assessment']['quote_ready'] is False
        assert not planning['assessment']['settings'].get('cost_inputs')
        cost_case=service.cost_scenario('admin-a','a',mid,{'role':'finance','revision':2,'assessment_id':planning['assessment_id'],'inputs':{'name':'Storage sensitivity','overrides':{'target':{'storage':'24000'}}},'save':True})
        assert cost_case['quote_ready'] is False and cost_case['id']
        after_cost=service.detail('admin-a','a',mid,'sales')
        assert after_cost['migration_preview']['assessment_id']==planning['assessment_id']
        assert after_cost['cost_scenarios'][0]['name']=='Storage sensitivity'
        with pytest.raises(w.Conflict):service.cost_scenario('admin-a','a',mid,{'role':'finance','revision':1,'inputs':{}})
        with pytest.raises(w.Forbidden):service.cost_scenario('admin-a','a',mid,{'role':'customer','revision':2,'inputs':{}})
        with pytest.raises(ValueError):service.cost_scenario('admin-a','a',mid,{'role':'finance','revision':2,'solution':{}})
        licence=service.migration_preview('admin-a','a',mid,{'role':'sales','revision':2,'options':{'settings':{
            'target':'ntt_dpc','use_planning_defaults':True,'comparison_scope':'platform_licensing',
            'cost_inputs':{'source':{'hardware':{'annual':'unfinished'}}}}}})
        assert licence['assessment']['licensing']['benefit']['scope']=='platform_licensing'
        assert licence['assessment']['tco']['status']=='not_requested'
        assert licence['assessment']['quote_ready'] is False
        with conn.cursor() as cur:
            cur.execute("SELECT revision,detail FROM ntt_events WHERE id=%s AND action='migration_preview'",(licence['assessment_id'],))
            revision,record=cur.fetchone()
        assert revision==2
        assert record['candidate']['migration']['settings']['comparison_scope']=='platform_licensing'
        assert record['assessment']['licensing']['benefit']==licence['assessment']['licensing']['benefit']
        unchanged=service.detail('admin-a','a',mid,'sales')
        assert unchanged['revision']==2 and unchanged['solution']==migration['solution']
        with pytest.raises(w.Forbidden):service.migration_preview('admin-a','a',mid,{'role':'finance','revision':2,'options':{}})
        with pytest.raises(ValueError):service.migration_preview('admin-a','a',mid,{'role':'sales','revision':2,'options':{'source_estate':{},'settings':{}}})
        migration=service.mutate('admin-a','a',mid,{'role':'sales','revision':2,'action':'migration_apply','assessment_id':assessment['assessment_id']})
        assert migration['solution']['management']['profile']=='ntt_dpc'
        assert migration['pricing']['currency']=='USD'
        assert migration['solution']['migration']['assessment']['quote_ready'] is False
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',mid,{'role':'sales','revision':3,'action':'migration_apply','assessment_id':assessment['assessment_id']})
        forged=__import__('copy').deepcopy(migration['solution']);forged['migration']['confirmations']={'actor':'client'}
        with pytest.raises(ValueError):service.mutate('admin-a','a',mid,{'role':'sales','revision':3,'action':'save','solution':forged})

        from services.ntt.connectors import manage
        connections=manage('admin-a','a',requested='architect')
        assert {'servicenow','salesforce','oracle_cpq','billing','catalog','capacity'} == {row['kind'] for row in connections['connections']}
        contract={'kind':'oracle_cpq','revision':0,'endpoint':'https://cpq.example.com','owner':'Commercial systems','mapping_notes':'Oracle account and transaction mapping','role':'architect'}
        assert next(c for c in manage('admin-a','a',contract)['connections'] if c['kind']=='oracle_cpq')['revision']==1
        with pytest.raises(w.Conflict):manage('admin-a','a',contract)
        with pytest.raises(w.Forbidden):manage('admin-a','a',requested='customer')
        from services.ntt.connectors import test_read
        with pytest.raises(ValueError):test_read('admin-a','a',{'role':'architect','kind':'oracle_cpq','revision':1})
        class Secrets:
            def store_secret(self,name,value):assert value=='scoped-test-token';return 'vault:fixture/'+name
        monkeypatch.setattr('utils.secrets.get_secrets_backend',lambda:Secrets())
        connected=manage('admin-a','a',{**contract,'revision':1,'token':'scoped-test-token'})
        public_connection=next(c for c in connected['connections'] if c['kind']=='oracle_cpq')
        assert public_connection['has_credential'] and 'credential' not in public_connection and 'scoped-test-token' not in str(connected)
        monkeypatch.setattr('services.platform.integrations.destination',lambda _: '93.184.216.34')
        seen_reads=[]
        def read_endpoint(contract,method,path):
            seen_reads.append((method,path));assert 'credential' in contract
            return 200,b'{"items":[]}'
        monkeypatch.setattr('services.platform.adapter_http.request',read_endpoint)
        result=test_read('admin-a','a',{'role':'architect','kind':'oracle_cpq','revision':2})
        assert result['status'].startswith('Authenticated JSON read verified') and seen_reads==[('GET','/')]
        with pytest.raises(w.Conflict):test_read('admin-a','a',{'role':'architect','kind':'oracle_cpq','revision':2})
        changed=manage('admin-a','a',{**contract,'revision':4,'endpoint':'https://other.example.com'})
        assert not next(c for c in changed['connections'] if c['kind']=='oracle_cpq')['has_credential']
        existing=service.create('admin-a','a',{'source':'cmdb','customer_id':'acme','name':'Add capacity','mode':'shared','brief':'Add four VMs','request_id':str(uuid.uuid4()),'role':'sales'})
        tampered=__import__('copy').deepcopy(existing['solution']);tampered['baseline']['hash']='changed'
        with pytest.raises(ValueError):service.mutate('admin-a','a',existing['id'],{'role':'sales','revision':1,'action':'save','solution':tampered})
        ident=next(d['id'] for d in snap['deals'] if d['solution']['mode']=='shared')
        deal=service.detail('admin-a','a',ident,'sales');solution=deal['solution']
        with pytest.raises(w.NotFound):service.detail('admin-b','b',ident,'sales')
        with pytest.raises(w.NotFound):service.detail('reader','a',ident,'sales')
        with pytest.raises(w.Forbidden):service.mutate('admin-a','a',ident,{'role':'finance','revision':1,'action':'save','solution':solution})
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'sales','revision':1,'action':'submit'})
        plan=deal['review_plan']
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'sales','revision':1,'action':'submit','review_token':plan['token']})
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'sales','revision':1,'action':'submit','review_token':'stale','confirm_defaults':True})
        monkeypatch.setattr('services.ntt.workflow.dispatch',lambda *args:None)
        pending=service.mutate('admin-a','a',ident,{'role':'sales','revision':1,'action':'submit','review_token':plan['token'],'confirm_defaults':True})
        assert pending['status']=='in_review' and pending['design_state']=='indicative_estimate'
        assert pending['solution']['answers']['retention'].startswith('Confirmed planning assumption:')
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'architect','revision':pending['revision'],'action':'approve','note':'Missing technical evidence must still block approval'})
        from services.ntt import conversation
        messages=[]
        def design(query,current,history,requirement_text=None):
            messages.append(query)
            return {'message':'Proposed recorded scope.','query':query,'proposal':{'answers':{'retention':'Back up all persistent application and database data daily for 30 days'},'facts':{},'components':[]},'solution_revision':current['revision']}
        monkeypatch.setattr(conversation,'design',design)
        chat_migration=service.create('admin-a','a',{'role':'sales','customer_id':'acme','name':'Conversation migration',
            'mode':'dedicated','brief':'Migrate 30 VMs from VMware to NTT with backup and DR','request_id':str(uuid.uuid4())})
        assert chat_migration['migration_context']['source_type']=='vmware'
        assert chat_migration['migration_source']['summary']['workloads']==30
        cid=chat_migration['id']
        reply=service.research('admin-a','a',cid,{'role':'sales','kind':'design','query':'Protect all workloads with private access.',
            'guided_choices':{'backup':'backup_all','network':'network_private','recovery':'dr_all'}})
        assert service.detail('admin-a','a',cid,'sales')['revision']==1
        assert 'backup_scope' not in chat_migration['solution']['answers']
        assert reply['guided_choices']['backup']=='backup_all'
        assert reply['preview_solution']['answers']['network'].startswith('Private application')
        applied=service.mutate('admin-a','a',cid,{'role':'sales','revision':1,'action':'apply','proposal_id':reply['proposal_id']})
        reopened=service.detail('admin-a','a',cid,'sales')
        assert applied['solution']['answers']['backup_scope']==reopened['solution']['answers']['backup_scope']
        assert reopened['solution']['answers']['network'].startswith('Private application')
        assert next(e for e in reopened['events'] if e['action']=='conversation')['detail']['guided_choices']==reply['guided_choices']
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',cid,{'role':'sales','revision':2,'action':'apply','proposal_id':reply['proposal_id']})
        before_calls=len(messages)
        direct=service.research('admin-a','a',cid,{'role':'sales','kind':'design','query':'Keep backups for 30 days.',
            'draft':'','guided_choices':{'backup_retention':'retention_30'}})
        assert direct['provider']=='rules' and len(messages)==before_calls
        assert direct['preview_solution']['answers']['retention']=='30-day backup retention.'
        assert direct['proposal']['components']==[]
        later=service.create('admin-a','a',{'role':'sales','customer_id':'acme','name':'Migration added in chat',
            'mode':'dedicated','brief':'10 VMs with backup','request_id':str(uuid.uuid4())})
        followup=service.research('admin-a','a',later['id'],{'role':'sales','kind':'design','query':'I want to migrate from VMware to NTT.'})
        assert 'migration' not in service.detail('admin-a','a',later['id'],'sales')['solution']
        assert followup['preview_solution']['migration']['source_type']=='vmware'
        later=service.mutate('admin-a','a',later['id'],{'role':'sales','revision':1,'action':'apply','proposal_id':followup['proposal_id']})
        assert later['solution']['migration']['intent']=='migration'
        assert later['migration_source']['summary']['workloads']==10
        for query in ['ERP application with managed infrastructure', 'all backup\n']:
            reply=service.research('admin-a','a',ident,{'role':'sales','kind':'design','query':query})
            pending=service.mutate('admin-a','a',ident,{'role':'sales','revision':pending['revision'],'action':'apply','proposal_id':reply['proposal_id']})
        assert messages[-1]=='all backup'
        assert len([e for e in service.detail('admin-a','a',ident,'sales')['events'] if e['action']=='conversation'])==2
        solution['answers']={key:'Customer confirmed requirement' for key,_,_ in REQUIREMENTS if key!='catalog_requests'}
        solution['nodes']=[{**n,'zone':'Primary'} for n in solution['nodes'] if n['sku']!='dr']
        solution.pop('recovery_region',None)
        solution.pop('recovery_plan',None)
        solution['answers']['dr_scope']='No DR required'
        ids={n['id'] for n in solution['nodes']}
        solution['edges']=[e for e in solution['edges'] if e['source'] in ids and e['target'] in ids]
        solution['facts']={'dr_required':False,'management_model':'customer','protected_tb':1,'daily_change_tb':0.02,'retention_days':30,'backup_copies':1,'reduction_ratio':1,'repository_tb':2,'restore_gb':100,'restore_mbps':100,'rto_minutes':120,'restart_minutes':15}
        solution['brief']='Business applications with backup-only recovery'
        solution['platform']='openshift_virtualization'
        for n in solution['nodes']:
            if n['sku']=='db':n['database_config']={'topology':'single','replicas':0,'replication':'none','failover':'manual'}
        solution['discount']=20
        saved=service.mutate('admin-a','a',ident,{'role':'sales','revision':pending['revision'],'action':'save','solution':solution})
        assert saved['revision']==5
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'sales','revision':1,'action':'save','solution':solution})
        monkeypatch.setattr('services.ntt.workflow.dispatch',lambda *args:None)
        saved=service.mutate('admin-a','a',ident,{'role':'sales','revision':saved['revision'],'action':'submit'})
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'architect','revision':saved['revision'],'action':'approve','note':'Attempt approval with missing evidence'})
        eligible=next(t for t in saved['review_work']['items'] if t['waivable'] and t['blocking'])
        with pytest.raises(w.Forbidden):service.mutate('admin-a','a',ident,{'role':'finance','revision':saved['revision'],'action':'discount','discount':10,'note':'Counterproposal'})
        with pytest.raises(ValueError):service.mutate('admin-a','a',ident,{'role':'sales','revision':saved['revision'],'action':'request_exception','finding_ids':['check:unpriced'],'note':'Accept selected risk with accountable owner'})
        saved=service.mutate('admin-a','a',ident,{'role':'sales','revision':saved['revision'],'action':'request_exception','finding_ids':[eligible['id']],'note':'Accept selected evidence risk with accountable owner'})
        with pytest.raises(w.Forbidden):service.mutate('admin-a','a',ident,{'role':'product','revision':saved['revision'],'action':'approve_exception','note':'Accept subject to owner confirmation before activation'})
        saved=service.mutate('admin-a','a',ident,{'role':'business_head','revision':saved['revision'],'action':'approve_exception','note':'Accept subject to owner confirmation before activation'})
        assert saved['exception_conditions'] and any(t['status']=='accepted_exception' for t in saved['review_work']['items'])
        for r in saved['rule_results']:
            if r['severity']=='blocking' and r['kind'] in ('evidence','replication','backup_capacity','restore','host_resilience') and r.get('gate_status',r['status'])=='unknown':
                from services.ntt.review_tasks import owner
                saved=service.mutate('admin-a','a',ident,{'role':owner(r),'valid_until':(date.today()+timedelta(days=30)).isoformat(),'revision':saved['revision'],'action':'attest','rule_id':r['id'],'evidence_status':'satisfied','note':'Reviewed approved catalog and compatibility source version 1'})
        review=saved
        assert review['status']=='in_review'
        assert set(review['pending'])=={'architect','product','delivery','finance'}
        with pytest.raises(w.Forbidden):service.mutate('admin-a','a',ident,{'role':'sales','revision':review['revision'],'action':'approve','note':'Self approval attempt'})
        for role_name in ['architect','product','delivery','finance']:
            assert not [t for t in review['review_work']['items'] if t['owner']==role_name and t['blocking'] and t['status']=='open'],review['review_work']['items']
            review=service.mutate('admin-a','a',ident,{'role':role_name,'revision':review['revision'],'action':'approve','note':'Reviewed scoped technical and commercial evidence'})
        assert review['status']=='approved' and review['design_state']=='reviews_complete'
        exported=service.export('admin-a','a',ident,'customer')
        assert exported['deal']['status']=='approved' and exported['mermaid'].startswith('flowchart LR')
        assert exported['deal']['pricing']['monthly']>0
        customer=service.detail('admin-a','a',ident,'customer')
        assert all('floor' not in line for line in customer['pricing']['lines'])
        from services.ntt import rule_store
        from services.ntt.rules import SEED
        with conn.cursor() as cur:
            cur.execute('INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES(%s,%s,%s,true)',('a',wid,'reader'))
            cur.execute('INSERT INTO ntt_members(org_id,workspace_id,user_id,role) VALUES(%s,%s,%s,%s)',('a',wid,'reader','finance'))
        rule={**SEED[0],'name':'Revised business scope','owner':'Named solution lead','review_due':(date.today()+timedelta(days=90)).isoformat()}
        def publish_rule(rule,version,operation='upsert'):
            saved_draft=rule_store.save('admin-a','a',{'action':'draft_save','base_version':version,'rule':rule,'rule_id':rule['id'],'operation':operation,'reason':'Retire the superseded policy after owner review.','role':'architect'})['draft']
            assert service.detail('admin-a','a',ident,'sales')['rule_version']==version
            report=rule_store.save('admin-a','a',{'action':'draft_test','draft_id':saved_draft['id'],'draft_revision':saved_draft['revision'],'fixture_ids':['shared'],'role':'architect'})['report']
            return rule_store.save('admin-a','a',{'action':'publish','draft_id':saved_draft['id'],'draft_revision':saved_draft['revision'],'report_id':report['id'],'role':'architect'})['rulebook']
        with pytest.raises(w.Forbidden):rule_store.save('reader','a',{'action':'draft_save','base_version':0,'rule':rule,'role':'finance'})
        book=publish_rule(rule,0)
        assert book['version']==1
        with pytest.raises(w.Conflict):rule_store.save('admin-a','a',{'action':'draft_save','base_version':0,'rule':rule,'role':'architect'})
        review=service.detail('admin-a','a',ident,'sales')
        assert review['status']=='draft' and not review['approvals']
        updated=service.mutate('admin-a','a',ident,{'role':'sales','revision':review['revision'],'action':'save','solution':solution})
        assert updated['status']=='draft' and not updated['approvals']
        assert all(r.get('gate_status',r['status'])!='satisfied' for r in updated['rule_results'] if r.get('assurance',{}).get('evidence',{}).get('status')=='stale')
        proposal_id=str(uuid.uuid4())
        with conn.cursor() as cur:
            cur.execute('INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(proposal_id,'a',wid,ident,updated['revision'],'admin-a','sales','conversation',versions.canonical({'proposal':{'facts':{'management_model':'customer'},'answers':{},'components':[]}})))
        updated=service.mutate('admin-a','a',ident,{'role':'sales','revision':updated['revision'],'action':'apply','proposal_id':proposal_id})
        with pytest.raises(w.Conflict):service.mutate('admin-a','a',ident,{'role':'sales','revision':updated['revision'],'action':'apply','proposal_id':proposal_id})

        for legacy_action in ('adopt_source','import_builder','remove'):
            with pytest.raises(ValueError):rule_store.save('admin-a','a',{'action':legacy_action,'version':book['version'],'role':'architect'})
        custom={**rule,'id':'USER-TEST','name':'Scoped review rule'}
        book=publish_rule(custom,book['version'])
        custom['owner']='Named network lead'
        book=publish_rule(custom,book['version'])
        assert next(r for r in book['rules'] if r['id']=='USER-TEST')['owner']=='Named network lead'
        book=publish_rule(custom,book['version'],'retire')
        assert not any(r['id']=='USER-TEST' for r in book['rules'])
        with conn.cursor() as cur:
            cur.execute('SELECT rules FROM ntt_rulebooks WHERE org_id=%s AND workspace_id=%s AND version=%s',('a',wid,book['version']-1))
            assert any(r['id']=='USER-TEST' for r in cur.fetchone()[0])

        with conn.cursor() as cur:
            cur.execute('RESET ROLE');cur.execute("CREATE FUNCTION reject_ntt_event() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit unavailable'; END $$")
            cur.execute('CREATE TRIGGER reject_event BEFORE INSERT ON ntt_events FOR EACH ROW EXECUTE FUNCTION reject_ntt_event()');cur.execute(f'SET LOCAL ROLE "{role}"')
        with pytest.raises(psycopg2.errors.RaiseException):service.mutate('admin-a','a',ident,{'role':'sales','revision':updated['revision'],'action':'save','solution':solution})
        assert service.detail('admin-a','a',ident,'sales')['revision']==updated['revision']
    finally:
        conn.rollback();conn.close()
