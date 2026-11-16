"""Authenticated HTTP boundary with rollback-only storage and real role/revision checks."""
from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import os
import uuid

from flask import Flask, request
from openpyxl import Workbook
import psycopg2
import pytest
from scoped_access_fixture import create_access_tables, configure_access

from services.platform import versions, workspaces as w
from services.platform.schema import TABLES
from services.ntt import service
from routes import ntt
from utils.auth import rbac_decorators


def workbook():
    book=Workbook();sheet=book.active;sheet.title='vInfo'
    sheet.append(['VM','CPUs','Memory','Disk GiB','Guest OS','Powerstate','Datacenter','Cluster','VMware license','Price'])
    sheet.append(['checkout',4,16384,100,'Linux','poweredOn','Mumbai','source-cluster','VCF-CORE',199])
    stream=BytesIO();book.save(stream);stream.seek(0)
    return stream


@pytest.fixture
def http_workspace(monkeypatch):
    if os.getenv('PLATFORM_DB_TEST')!='1':pytest.skip('Database opt-in required')
    conn=psycopg2.connect(**{k:os.environ[v] for k,v in {'dbname':'POSTGRES_DB','user':'POSTGRES_USER','password':'POSTGRES_PASSWORD','host':'POSTGRES_HOST','port':'POSTGRES_PORT'}.items()})
    suffix=uuid.uuid4().hex[:12];schema='ntt_route_test_'+suffix;dbrole='ntt_route_role_'+suffix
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
    def permission(user,org,resource,action):return action=='read' or user=='admin-'+org
    tokens={'admin-token':('admin-a','a'),'sales-token':('sales-a','a'),'other-token':('admin-b','b'),'architect-token':('architect-a','a'),'product-token':('product-a','a'),'delivery-token':('delivery-a','a')}
    def identity():return tokens.get(request.headers.get('Authorization','').removeprefix('Bearer '))
    try:
        with conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{schema}"');cur.execute(f'SET LOCAL search_path TO "{schema}"')
            cur.execute('CREATE TABLE organizations(id VARCHAR(255) PRIMARY KEY)');cur.execute("INSERT INTO organizations VALUES('a'),('b')")
            cur.execute('CREATE TABLE users(id TEXT PRIMARY KEY,org_id TEXT,name TEXT,email TEXT)')
            cur.execute("INSERT INTO users VALUES('admin-a','a','Admin A','a@example.test'),('sales-a','a','Sales A','s@example.test'),('admin-b','b','Admin B','b@example.test'),('architect-a','a','Architect A','arch@example.test'),('product-a','a','Product A','product@example.test'),('delivery-a','a','Delivery A','delivery@example.test')")
            tables=[key for key in TABLES if key in ('platform_versions','platform_workspaces','platform_workspace_members','platform_workspace_events') or key.startswith('ntt_')]
            for table in tables:
                cur.execute(TABLES[table]);cur.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');cur.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
                cur.execute(f"CREATE POLICY tenant ON {table} USING(org_id=current_setting('myapp.current_org_id',true)) WITH CHECK(org_id=current_setting('myapp.current_org_id',true))")
            create_access_tables(cur)
            cur.execute(f'CREATE ROLE "{dbrole}" NOLOGIN NOSUPERUSER NOBYPASSRLS');cur.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO "{dbrole}"')
            cur.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA "{schema}" TO "{dbrole}"')
            cur.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA "{schema}" TO "{dbrole}"');cur.execute(f'SET LOCAL ROLE "{dbrole}"')
        monkeypatch.setattr(versions,'db_pool',Pool());monkeypatch.setattr(versions,'set_rls_context',scope)
        configure_access(monkeypatch, conn, [('admin-' + org, org) for org in ('a', 'b')],
                         [(role + '-a', 'a', 'operator') for role in ('sales', 'architect', 'product', 'delivery')])
        monkeypatch.setattr(w,'enforce_with_reload',permission)
        # Stub only authentication's external token lookup; retain the actual route decorator.
        monkeypatch.setattr(rbac_decorators,'get_user_id_from_request',lambda:identity()[0] if identity() else None)
        monkeypatch.setattr(rbac_decorators,'get_org_id_from_request',lambda:identity()[1] if identity() else None)
        monkeypatch.setattr(rbac_decorators,'enforce_with_reload',permission)
        monkeypatch.setattr(rbac_decorators,'_audit_auth_failure',lambda *args:None)
        monkeypatch.setattr(ntt,'get_org_id_from_request',lambda:identity()[1] if identity() else None)
        wid=service.bootstrap('admin-a','a')['workspace_id']
        with conn.cursor() as cur:
            for assigned in ('sales','architect','product','delivery'):
                user=assigned+'-a'
                cur.execute('INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES(%s,%s,%s,true)',('a',wid,user))
                cur.execute('INSERT INTO ntt_members(org_id,workspace_id,user_id,role) VALUES(%s,%s,%s,%s)',('a',wid,user,assigned))
        app=Flask(__name__);app.config['TESTING']=True;app.register_blueprint(ntt.ntt_bp)
        yield app.test_client(),conn
    finally:
        conn.rollback();conn.close()


def auth(token='sales-token'):return {'Authorization':'Bearer '+token}


def upload(client,ident,revision=1,role='sales',token='sales-token',target='aws'):
    return client.post('/ntt/deals/'+ident+'/intake',headers=auth(token),data={'file':(workbook(),'rvtools.xlsx'),'target':target,'revision':str(revision),'role':role},content_type='multipart/form-data')


def test_authenticated_upload_apply_is_revisioned_and_server_owned(http_workspace):
    client,conn=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Inventory migration','mode':'shared','brief':'Import existing workloads','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json;ident=deal['id'];revision=deal['revision']
    denied=client.post('/ntt/deals/'+ident+'/intake',data={'file':(workbook(),'rvtools.xlsx'),'revision':str(revision),'target':'aws'})
    assert denied.status_code==401
    assert upload(client,ident,revision,role='finance').status_code==403
    assert upload(client,ident,revision,token='other-token').status_code==404
    assert upload(client,ident,revision-1).status_code==409
    preview=upload(client,ident,revision)
    assert preview.status_code==200,preview.json
    assert preview.json['workloads'][0]['ram_gib']==16
    assert 'VCF-CORE' not in str(preview.json)
    assert client.get('/ntt/deals/'+ident,headers=auth()).json['revision']==revision
    with conn.cursor() as cur:
        cur.execute("SELECT detail FROM ntt_events WHERE id=%s AND action='intake_preview'",(preview.json['intake_id'],))
        assert cur.fetchone()[0]['source_sha256']==preview.json['source_sha256']
    updated=client.post('/ntt/deals/'+ident,headers=auth(),json={'action':'intake_apply','intake_id':preview.json['intake_id'],'revision':revision,'role':'sales'})
    assert updated.status_code==200,updated.json
    assert updated.json['solution']['platform']=='aws'
    assert updated.json['solution']['workloads'][0]['name']=='checkout'
    assert updated.json['revision']==revision+1
    assert not updated.json['pricing']['complete']
    assert not updated.json['approvals']
    assert client.post('/ntt/deals/'+ident,headers=auth(),json={'action':'intake_apply','intake_id':preview.json['intake_id'],'revision':revision+1,'role':'sales'}).status_code==409
    tampered=updated.json['solution'];tampered['workloads'][0]['vcpu']=100
    rejected=client.post('/ntt/deals/'+ident,headers=auth(),json={'action':'save','solution':tampered,'revision':revision+1,'role':'sales'})
    assert rejected.status_code==400,rejected.json
    assert client.get('/ntt/deals/'+ident,headers=auth()).json['solution']['workloads'][0]['vcpu']==4


def test_rfp_intake_is_explicit_and_old_unscoped_routes_stay_absent():
    app=Flask(__name__);app.register_blueprint(ntt.ntt_bp)
    assert any(rule.rule=='/ntt/rfps' and 'POST' in rule.methods for rule in app.url_map.iter_rules())
    with app.test_client() as client:
        assert client.post('/ntt/rfp/upload').status_code==404
        assert client.post('/ntt/deals/unused/rfp').status_code==404


@pytest.mark.parametrize('chunked', [False, True])
def test_json_body_limits_count_utf8_bytes_and_bound_streams_before_parse(chunked):
    from werkzeug.test import EnvironBuilder
    app=Flask(__name__);app.register_blueprint(ntt.ntt_bp)
    def read(raw, *, content_type='application/json', limit=32):
        builder=EnvironBuilder(path='/ntt/deals/test',method='POST',data=raw,content_type=content_type)
        environ=builder.get_environ()
        if chunked:
            environ.pop('CONTENT_LENGTH',None);environ['wsgi.input_terminated']=True
        try:
            with app.request_context(environ):
                response=ntt.respond(lambda:ntt.body(limit))
                return app.make_response(response)
        finally:builder.close()
    within=json.dumps({'note':'é'*10},ensure_ascii=False,separators=(',',':')).encode()
    assert len(within)==31 and read(within).status_code==200
    assert read(within+b' ').status_code==200
    assert read(within+b'  ').status_code==413
    assert read(b'{invalid').status_code==400
    assert read(b'{"note":"ok"}',content_type='text/plain').status_code==400


def test_authenticated_large_architecture_save_retains_source_authority_and_request_bounds(http_workspace):
    from werkzeug.test import EnvironBuilder
    client,_=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Large inventory save',
        'mode':'dedicated','entry_intent':'migration','source_type':'vmware','brief':'Migrate existing workloads; no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json;ident=deal['id']
    fixture=json.loads((Path(__file__).parent/'fixtures/rvtools_42_workloads.json').read_text())
    book=Workbook();sheet=book.active;sheet.title='vInfo'
    sheet.append(['VM','CPUs','Memory','Disk GiB','Guest OS','Powerstate','Datacenter','Cluster','Environment','Network #1'])
    for workload in fixture['workloads']:
        sheet.append([workload['name'],workload['vcpu'],workload['ram_gib']*1024,workload['disk_gib'],workload['guest_os'],
                      workload['power_state'],workload['site'],workload['cluster_label'],workload['environment_label'],workload['networks'][0]['name']])
    sheet=book.create_sheet('vLicense')
    sheet.append(['Name','Cost Unit','Total','Used','Expiration Date'])
    sheet.append(['VMware vSphere 8 Enterprise Plus','cpuPackage',16,12,'Never'])
    sheet.append(['VMware vCenter Server 8 Standard','server',1,1,'Never'])
    stream=BytesIO();book.save(stream);stream.seek(0)
    preview=client.post('/ntt/deals/'+ident+'/intake',headers=auth(),data={'file':(stream,'rvtools.xlsx'),'target':'openshift_virtualization','role':'sales','revision':str(deal['revision'])})
    assert preview.status_code==200,preview.json
    applied=client.post('/ntt/deals/'+ident,headers=auth(),json={'role':'sales','revision':deal['revision'],'action':'intake_apply','intake_id':preview.json['intake_id']})
    assert applied.status_code==200,applied.json
    deal=applied.json
    assessed=client.post('/ntt/deals/'+ident+'/migration/assess',headers=auth(),json={'role':'sales','revision':deal['revision'],
        'options':{'settings':{'target':'ntt_dpc','comparison_scope':'platform_licensing','use_planning_defaults':True}}})
    assert assessed.status_code==200,assessed.json
    applied=client.post('/ntt/deals/'+ident,headers=auth(),json={'role':'sales','revision':deal['revision'],'action':'migration_apply','assessment_id':assessed.json['assessment_id']})
    assert applied.status_code==200,applied.json
    deal=applied.json
    planned=client.post('/ntt/deals/'+ident+'/architecture-plan',headers=auth(),json={'role':'sales','revision':deal['revision']})
    assert planned.status_code==200,planned.json
    payload={'role':'sales','revision':deal['revision'],'action':'save','solution':planned.json['solution']}
    # Match JSON.parse/JSON.stringify in the browser, which emits 16 for 16.0.
    def browser_numbers(value):
        if type(value) is float and value.is_integer():return int(value)
        if isinstance(value,dict):return {key:browser_numbers(item) for key,item in value.items()}
        if isinstance(value,list):return [browser_numbers(item) for item in value]
        return value
    from services.ntt.intake import estate_fingerprint
    payload=browser_numbers(payload)
    source=payload['solution']['migration']['source_estate']
    assert estate_fingerprint(source)!=source['fingerprint']
    raw=json.dumps(payload,separators=(',',':')).encode()
    assert ntt.JSON_REQUEST_LIMIT<len(raw)<ntt.SOLUTION_REQUEST_LIMIT
    # The other JSON routes retain their smaller budget.
    assert client.post('/ntt/deals',headers=auth(),data=raw,content_type='application/json').status_code==413
    saved=client.post('/ntt/deals/'+ident,headers=auth(),data=raw,content_type='application/json')
    assert saved.status_code==200,saved.json
    assert saved.json['revision']==deal['revision']+1
    assert len(saved.json['solution']['workloads'])==42
    assert saved.json['solution']['migration']['source_estate']['fingerprint']==deal['solution']['migration']['source_estate']['fingerprint']
    saved_source=saved.json['solution']['migration']['source_estate']
    assert estate_fingerprint(saved_source)==saved_source['fingerprint']
    assert type(saved_source['license_inventory']['licenses'][0]['total']) is float
    assert saved.json['pricing']['monthly']==deal['pricing']['monthly']
    reassessed=client.post('/ntt/deals/'+ident+'/migration/assess',headers=auth(),json={'role':'sales','revision':saved.json['revision'],
        'options':{'settings':{'target':'ntt_dpc','comparison_scope':'platform_licensing','use_planning_defaults':True}}})
    assert reassessed.status_code==200,reassessed.json
    tampered=deepcopy(saved.json['solution']);tampered['workloads'][0]['vcpu']=999
    denied=client.post('/ntt/deals/'+ident,headers=auth(),json={'role':'sales','revision':saved.json['revision'],'action':'save','solution':tampered})
    assert denied.status_code==400 and 'server-owned' in denied.json['error']
    # The expanded update route is still bounded even without Content-Length.
    oversized=json.dumps({'note':'x'*ntt.SOLUTION_REQUEST_LIMIT}).encode()
    for chunked in (False,True):
        builder=EnvironBuilder(path='/ntt/deals/'+ident,method='POST',headers=auth(),data=oversized,content_type='application/json')
        environ=builder.get_environ()
        if chunked:
            environ.pop('CONTENT_LENGTH',None);environ['wsgi.input_terminated']=True
        try:assert client.open(environ).status_code==413
        finally:builder.close()
    assert client.get('/ntt/deals/'+ident,headers=auth()).json['revision']==saved.json['revision']


def test_authenticated_chunked_inventory_is_bounded_and_supported(http_workspace):
    from werkzeug.test import EnvironBuilder
    client,_=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Chunked inventory','mode':'shared','brief':'Import workloads','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json
    builder=EnvironBuilder(path='/ntt/deals/'+deal['id']+'/intake',method='POST',headers=auth(),data={'file':(workbook(),'inventory.xlsx'),'target':'gcp','role':'sales','revision':str(deal['revision'])})
    environ=builder.get_environ();environ.pop('CONTENT_LENGTH',None);environ['wsgi.input_terminated']=True
    try:
        response=client.open(environ)
        assert response.status_code==200,response.json
        assert response.json['target']=='gcp' and response.json['summary']['workloads']==1
    finally:builder.close()
    # Enforce the total form cap before unbounded parsing when Content-Length is absent.
    builder=EnvironBuilder(path='/ntt/deals/'+deal['id']+'/intake',method='POST',headers=auth(),data={'file':(BytesIO(b'x'*(10*1024*1024+65537)),'large.xlsx'),'target':'aws','role':'sales','revision':str(deal['revision'])})
    environ=builder.get_environ();environ.pop('CONTENT_LENGTH',None);environ['wsgi.input_terminated']=True
    try:
        response=client.open(environ)
        assert response.status_code==413,response.json
        assert response.is_json
    finally:builder.close()


def test_cloud_apply_and_reprice_keep_the_pinned_provider_book(http_workspace):
    client,conn=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Pinned AWS updates','mode':'shared','target':'aws','brief':'2 VMs, backup and no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json;ident=deal['id'];revision=deal['revision'];original=deal['solution']['pricebook'];snapshot=deal['solution']['cloud_snapshot']
    assert original.startswith('cloud/aws/')
    proposal_id=str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute('SELECT workspace_id FROM ntt_deals WHERE id=%s',(ident,));wid=cur.fetchone()[0]
        cur.execute('INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(proposal_id,'a',wid,ident,revision,'sales-a','sales','conversation',versions.canonical({'proposal':{'answers':{'backup_scope':'All application workloads'},'facts':{},'components':[]}})))
    changed=client.post('/ntt/deals/'+ident,headers=auth(),json={'role':'sales','action':'apply','revision':revision,'proposal_id':proposal_id,'use_current_prices':True})
    assert changed.status_code==200,changed.json
    assert changed.json['solution']['pricebook']==original
    assert changed.json['solution']['cloud_snapshot']==snapshot
    repriced=client.post('/ntt/deals/'+ident,headers=auth(),json={'role':'sales','action':'reprice','revision':changed.json['revision']})
    assert repriced.status_code==200,repriced.json
    assert repriced.json['solution']['pricebook']==original
    assert repriced.json['solution']['cloud_snapshot']==snapshot


def test_historical_unsupported_target_is_readable_without_rewriting_it(http_workspace):
    from services.ntt.catalog_legacy import template,PRICEBOOK
    client,conn=http_workspace
    ident=str(uuid.uuid4())
    archived=dict(name='Historical dedicated estate',brief='Historical record only',mode='dedicated',region='Mumbai',term=36,discount=0,answers={},facts={},evidence={},pricebook=PRICEBOOK,**template('dedicated'))
    archived['platform']='vmware'
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM platform_workspaces WHERE org_id='a' AND key='ntt-solutions'");wid=cur.fetchone()[0]
        cur.execute('INSERT INTO ntt_deals(id,org_id,workspace_id,customer_id,solution,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(ident,'a',wid,'acme',versions.canonical(archived),'sales-a'))
    result=client.get('/ntt/deals/'+ident,headers=auth())
    assert result.status_code==200,result.json
    assert result.json['solution']==archived
    assert any(check['level']=='blocking' for check in result.json['checks'])
    assert not result.json['release_state']['quote_ready']
    with conn.cursor() as cur:
        cur.execute('SELECT solution,revision FROM ntt_deals WHERE id=%s',(ident,));saved,revision=cur.fetchone()
        assert saved==archived and revision==1


def test_platform_attestation_authority_is_stored_identity_not_client_metadata(http_workspace):
    from services.ntt.management import attestation_fingerprint
    client,conn=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Governed platform evidence','mode':'shared','brief':'2 VMs, backup and no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json;path='/ntt/deals/'+deal['id'];revision=deal['revision']
    fields={'service_owner':'Customer application team','source':'Customer ownership register approved 2026-10-08'}
    action={'action':'platform_attest','kind':'owner','fields':fields,'revision':revision}
    assert client.post(path,headers=auth(),json={**action,'role':'architect'}).status_code==403
    assert client.post(path,headers=auth(),json={**action,'role':'sales'}).status_code==400
    assert client.post(path,headers=auth('product-token'),json={**action,'role':'product'}).status_code==400
    forged=deepcopy(deal['solution'])
    forged['management']['attestations']={'owner':{'fields':fields,'actor':'architect-a','role':'architect','revision':revision,'scope_fingerprint':attestation_fingerprint(forged),'status':'current'}}
    rejected=client.post(path,headers=auth(),json={'action':'save','role':'sales','revision':revision,'solution':forged})
    assert rejected.status_code==400,rejected.json
    assert 'server-owned' in rejected.json['error']
    assert client.get(path,headers=auth()).json['revision']==revision
    recorded=client.post(path,headers=auth('architect-token'),json={**action,'role':'architect','actor':'admin-a'})
    assert recorded.status_code==200,recorded.json
    evidence=recorded.json['solution']['management']['attestations']['owner']
    assert evidence=={'fields':fields,'actor':'architect-a','role':'architect','revision':revision+1,'scope_fingerprint':attestation_fingerprint(recorded.json['solution']),'status':'current'}
    assert client.get(path,headers=auth()).json['solution']['management']['attestations']['owner']==evidence
    with conn.cursor() as cur:
        cur.execute("SELECT actor,role,revision,detail FROM ntt_events WHERE deal_id=%s AND action='platform_attest'",(deal['id'],))
        actor,role,saved_revision,detail=cur.fetchone()
        assert (actor,role,saved_revision)==('architect-a','architect',revision+1)
        assert detail['solution']['management']['attestations']['owner']==evidence
    entitlement=client.post(path,headers=auth('product-token'),json={'action':'platform_attest','role':'product','revision':revision+1,'kind':'entitlement','fields':{'edition':'OpenShift Platform Plus','contract_reference':'NTT commercial contract C-123'}})
    assert entitlement.status_code==200,entitlement.json
    assert entitlement.json['solution']['management']['licensing']['Primary']['openshift']['status']=='satisfied'
    assert entitlement.json['solution']['management']['attestations']['owner']==evidence
    assert not client.get(path,headers=auth()).json['release_state']['quote_ready']


def test_platform_evidence_resets_review_and_is_bound_to_architecture_scope(http_workspace):
    from services.ntt.management import attestation_fingerprint
    client,conn=http_workspace
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Evidence scope binding','mode':'shared','brief':'2 VMs, backup and no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    deal=created.json;ident=deal['id'];path='/ntt/deals/'+ident
    # Isolate the evidence transition from the independent review-entry validation.
    approvals={role:{'status':'approved','requested_by':'sales-a','actor':role+'-a','note':'Review of preceding evidence'} for role in ('architect','delivery')}
    with conn.cursor() as cur:
        cur.execute("UPDATE ntt_deals SET status='in_review',approvals=%s WHERE id=%s",(versions.canonical(approvals),ident))
    recorded=client.post(path,headers=auth('architect-token'),json={'action':'platform_attest','role':'architect','revision':deal['revision'],'kind':'owner','fields':{'service_owner':'Customer application team','source':'Confirmed service ownership record C-123'}})
    assert recorded.status_code==200,recorded.json
    deal=recorded.json
    assert deal['status']=='in_review'
    assert set(deal['approvals'])==set(approvals)
    assert all(item['status']=='pending' for item in deal['approvals'].values())
    original=deal['solution']['management']['attestations']['owner']
    moved=deepcopy(deal['solution']);moved['nodes'][0]['position']['x']+=20
    adjusted=client.post(path,headers=auth(),json={'action':'save','role':'sales','revision':deal['revision'],'solution':moved})
    assert adjusted.status_code==200,adjusted.json
    assert adjusted.json['solution']['management']['attestations']['owner']==original
    changed=deepcopy(adjusted.json['solution']);changed['facts']['vm_count']=3
    revised=client.post(path,headers=auth(),json={'action':'save','role':'sales','revision':adjusted.json['revision'],'solution':changed})
    assert revised.status_code==200,revised.json
    stale=revised.json['solution']['management']['attestations']['owner']
    assert stale=={**original,'status':'stale'}
    assert stale['scope_fingerprint']!=attestation_fingerprint(revised.json['solution'])
    assert revised.json['status']=='draft' and revised.json['approvals']=={}
    assert any(check['key']=='management-attestation-owner' and check['level']=='blocking' for check in revised.json['checks'])
    persisted=client.get(path,headers=auth()).json
    assert persisted['solution']['management']['attestations']['owner']==stale
