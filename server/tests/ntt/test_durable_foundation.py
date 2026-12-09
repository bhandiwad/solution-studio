"""Real restricted-role PostgreSQL tests; external transports are explicit fixtures."""
from io import BytesIO
import uuid
import pytest
import psycopg2
from psycopg2 import sql
from services.ntt import data_model,jobs,worker,sync,service,readiness,context
from services.platform import workspaces as w,versions
from test_v04_routes import http_workspace,auth,workbook


@pytest.fixture
def ready(http_workspace):
    client,conn=http_workspace
    with conn.cursor() as cur:
        cur.execute('SELECT current_user');role=cur.fetchone()[0]
        cur.execute('RESET ROLE');data_model.install(cur)
        cur.execute('SELECT current_schema()');schema=cur.fetchone()[0]
        cur.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
        cur.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
        cur.execute('SELECT id FROM platform_workspaces');wid=str(cur.fetchone()[0])
    return client,conn,wid


def enqueue(conn,wid,key=None,kind='review_dispatch',payload=None):
    with conn.cursor() as cur:
        return jobs.enqueue(cur,'a',wid,'architect-a','architect',kind,key or str(uuid.uuid4()),payload or {'deal_id':str(uuid.uuid4()),'revision':1})


def test_queue_idempotency_expiry_fencing_and_dead_letter(ready):
    _,conn,wid=ready;key=str(uuid.uuid4());body={'deal_id':str(uuid.uuid4()),'revision':1}
    ident=enqueue(conn,wid,key,payload=body)
    assert enqueue(conn,wid,key,payload=body)==ident
    with conn.cursor() as cur:
        with pytest.raises(w.Conflict):jobs.enqueue(cur,'a',wid,'architect-a','architect','review_dispatch',key,{'revision':99})
        first=jobs.claim(cur,'a',wid,'architect-a');assert first['id']==ident
        assert jobs.claim(cur,'a',wid,'architect-a') is None
        cur.execute("UPDATE ntt_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",(ident,))
        second=jobs.claim(cur,'a',wid,'architect-a');assert second['claim']!=first['claim']
        assert not jobs.renew(cur,first)
        with pytest.raises(w.Conflict):jobs.finish(cur,first,'architect-a',{'wrong':True})
        assert jobs.finish(cur,second,'architect-a',error='timeout')=='retry'
        cur.execute("UPDATE ntt_jobs SET attempts=max_attempts-1,available_at=clock_timestamp() WHERE id=%s",(ident,))
        last=jobs.claim(cur,'a',wid,'architect-a')
        assert jobs.finish(cur,last,'architect-a',error='timeout')=='dead'
        cur.execute('SELECT count(*) FROM ntt_job_events WHERE job_id=%s',(ident,));assert cur.fetchone()[0]>=6


def test_enqueue_is_atomic_and_completed_progress_does_not_exhaust_retries(ready):
    _,conn,wid=ready
    with conn.cursor() as cur:
        cur.execute('SAVEPOINT pending_operation');ident=jobs.enqueue(cur,'a',wid,'architect-a','architect','rfp_analysis','rollback',{'rfp_id':str(uuid.uuid4())})
        cur.execute('ROLLBACK TO SAVEPOINT pending_operation');cur.execute('SELECT count(*) FROM ntt_jobs WHERE id=%s',(ident,));assert cur.fetchone()[0]==0
    ident=enqueue(conn,wid)
    with conn.cursor() as cur:
        for _ in range(7):
            job=jobs.claim(cur,'a',wid,'architect-a');assert job['id']==ident
            assert jobs.finish(cur,job,'architect-a',{'progress':True},again=True)=='retry'
        final=jobs.claim(cur,'a',wid,'architect-a');assert jobs.finish(cur,final,'architect-a',{'complete':True})=='succeeded'


def test_context_upload_survives_api_process_and_worker_rechecks_permissions(ready):
    client,conn,wid=ready
    result=client.post('/ntt/context',headers=auth('architect-token'),data={'role':'architect','scope':'customer','customer_id':'acme','title':'Customer policy','file':(BytesIO(b'All customer data must remain in India. Daily backup is required.'),'policy.txt')})
    assert result.status_code==200,result.json
    ident=result.json['id'];assert result.json['job_id']
    assert worker.run_once('architect-a','a',heartbeat=False)
    parsed=client.get('/ntt/context/'+ident+'?role=architect',headers=auth('architect-token'))
    assert parsed.json['status']=='draft'
    with conn.cursor() as cur:
        cur.execute('SELECT status FROM ntt_jobs');assert cur.fetchone()[0]=='succeeded'
    assert not worker.run_once('architect-a','a',heartbeat=False)
    assert client.get('/ntt/operations?role=architect',headers=auth('other-token')).status_code==404


def configure(conn,wid,kind='servicenow'):
    mapping={'kind':'servicenow_inventory_v1','confirmed_by':'integration-owner','cpu_unit':'vCPU','memory_unit':'MiB','disk_unit':'GiB',
             'fields':{'vcpu':'cpu_count','memory':'ram','disk':'disk_space','guest_os':'os','customer':'company'}}
    spec={'endpoint':'https://cmdb.example.test/api/now/table/cmdb_ci_vm_instance','credential':{'ref':'fixture'},'contract':mapping if kind=='servicenow' else None}
    with conn.cursor() as cur:cur.execute('INSERT INTO ntt_connections(org_id,workspace_id,kind,revision,specification,created_by) VALUES(%s,%s,%s,1,%s,%s)',('a',wid,kind,versions.canonical(spec),'architect-a'))
    return spec


def test_paginated_sync_recovery_customer_mapping_and_design_import(ready):
    client,conn,wid=ready;configure(conn,wid)
    response=client.post('/ntt/connections/sync',headers=auth('architect-token'),json={'kind':'servicenow','revision':1,'request_id':str(uuid.uuid4()),'role':'architect'})
    assert response.status_code==200,response.json
    ident=response.json['job_id'];calls=[]
    def transport(spec,path):
        calls.append(path);second='page=2' in path
        row={'sys_id':'ci-2' if second else 'ci-1','name':'Database' if second else 'Application','cpu_count':'4','ram':'16384','disk_space':'100','os':'RHEL 9','company':{'value':'external-acme'}}
        return {'result':[row],**({} if second else {'next':'/api/now/table/cmdb_ci_vm_instance?page=2'})}
    handler=lambda job:(sync.process(job,transport),True) # Simulate stopping after the first page.
    assert worker.run_once('architect-a','a',handler=handler,heartbeat=False)
    assert not sync.listing('architect-a','a','architect')['snapshots']
    def finish(job):
        result=sync.process(job,transport);return result,not result['complete']
    assert worker.run_once('architect-a','a',handler=finish,heartbeat=False)
    assert len(calls)==2
    assert sync.listing('architect-a','a','architect')['snapshots'][0]['records']==2
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'CMDB expansion','mode':'shared','brief':'Existing customer capacity','request_id':str(uuid.uuid4())}).json
    request={'role':'sales','snapshot_id':ident,'deal_id':created['id'],'revision':created['revision']}
    assert client.post('/ntt/connections/inventory-preview',headers=auth(),json=request).status_code==400
    mapped=client.post('/ntt/connections/customer-mapping',headers=auth('architect-token'),json={'role':'architect','kind':'servicenow','customer_id':'acme','external_id':'external-acme'})
    assert mapped.status_code==200,mapped.json
    preview=client.post('/ntt/connections/inventory-preview',headers=auth(),json=request)
    assert preview.status_code==200,preview.json
    applied=client.post('/ntt/deals/'+created['id'],headers=auth(),json={'role':'sales','revision':created['revision'],'action':'intake_apply','intake_id':preview.json['intake_id']})
    assert applied.status_code==200,applied.json
    deal=applied.json
    assert len(deal['solution']['workloads'])==2 and deal['solution']['facts']['vm_count']==2
    assert deal['solution']['baseline']['mode']=='connector_snapshot'
    with conn.cursor() as cur:
        cur.execute('SELECT vcpu,memory_gib,disk_gib FROM ntt_inventory_workloads WHERE deal_id=%s AND revision=%s',(deal['id'],deal['revision']))
        assert cur.fetchall()==[(4,16,100),(4,16,100)]
        assert all(r['status']=='pass' for r in readiness.integrity(cur,'a',wid))
    assert client.post('/ntt/connections/inventory-preview',headers=auth(),json=request).status_code==409


def test_invalid_pagination_and_cpu_units_are_rejected():
    from services.ntt.cmdb_contract import validate
    for destination in ('https://attacker.example.test/page','//attacker.example.test/page','http://cmdb.example.test/page'):
        with pytest.raises(ValueError):sync.path_for('https://cmdb.example.test/start',destination)
    with pytest.raises(ValueError):sync.page('salesforce',{'records':[],'done':False},'/query')
    with pytest.raises(ValueError):validate({'kind':'servicenow_inventory_v1','confirmed_by':'owner','cpu_unit':'threads','fields':{}})


def test_sync_connection_change_cannot_publish_an_old_snapshot(ready):
    _,conn,wid=ready;spec=configure(conn,wid,'salesforce')
    ident=enqueue(conn,wid,kind='connector_sync',payload={'kind':'salesforce','connection_revision':1})
    with conn.cursor() as cur:job=jobs.claim(cur,'a',wid,'architect-a')
    def transport(*_):
        with conn.cursor() as cur:cur.execute('INSERT INTO ntt_connections(org_id,workspace_id,kind,revision,specification,created_by) VALUES(%s,%s,%s,2,%s,%s)',('a',wid,'salesforce',versions.canonical(spec),'architect-a'))
        return {'records':[{'Id':'account-a','Name':'Customer A'}],'done':True}
    with pytest.raises(ValueError,match='changed'):sync.process(job,transport)
    with conn.cursor() as cur:
        cur.execute('SELECT count(*) FROM ntt_sync_records WHERE run_id=%s',(ident,));assert cur.fetchone()[0]==0


def test_relational_bom_is_immutable_and_migration_is_idempotent(ready):
    client,conn,wid=ready
    created=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':'acme','name':'Priced DPC','mode':'dedicated','brief':'10 VMs, backup and no DR','request_id':str(uuid.uuid4())})
    assert created.status_code==200,created.json
    with conn.cursor() as cur:
        cur.execute('SELECT count(*) FROM ntt_bom_lines');assert cur.fetchone()[0]>0
        cur.execute('SELECT count(*) FROM ntt_commercial_calculations');assert cur.fetchone()[0]>0
        cur.execute('SAVEPOINT immutable_bom')
        with pytest.raises(psycopg2.Error):cur.execute('UPDATE ntt_bom_lines SET total=1')
        cur.execute('ROLLBACK TO SAVEPOINT immutable_bom')
        cur.execute('SELECT count(*) FROM ntt_quote_lines');assert cur.fetchone()[0]==0
        assert all(r['status']=='pass' for r in readiness.integrity(cur,'a',wid))


def test_rfp_upload_is_persisted_before_extraction_and_queued_for_analysis(ready):
    from docx import Document
    client,conn,wid=ready
    document=Document();document.add_paragraph('Request for proposal: migrate ten Linux virtual machines with daily backup to a dedicated private cloud in India.')
    data=BytesIO();document.save(data);data.seek(0)
    uploaded=client.post('/ntt/rfps',headers=auth(),data={'role':'sales','customer_id':'acme','file':(data,'private-cloud.docx')})
    assert uploaded.status_code==200,uploaded.json
    ident=uploaded.json['id']
    assert not uploaded.json['assessment']['complete']
    assert worker.run_once('architect-a','a',heartbeat=False)
    with conn.cursor() as cur:
        cur.execute('SELECT document FROM ntt_rfps WHERE id=%s',(ident,));parsed=cur.fetchone()[0]
        assert parsed['units'] and not parsed.get('parse_pending')
        cur.execute("SELECT status FROM ntt_jobs WHERE kind='rfp_parse'");assert cur.fetchone()[0]=='succeeded'
        cur.execute("SELECT status FROM ntt_jobs WHERE kind='rfp_analysis'");assert cur.fetchone()[0]=='queued'


def test_crm_account_adoption_is_explicit_atomic_and_idempotent(ready):
    client,conn,wid=ready;configure(conn,wid,'salesforce')
    ident=enqueue(conn,wid,kind='connector_sync',payload={'kind':'salesforce','connection_revision':1})
    def handler(job):
        result=sync.process(job,lambda *_:{'records':[{'Id':'account-crm','Name':'Customer from CRM','Industry':'Banking','attributes':{'type':'Account'}}],'done':True})
        return result,False
    assert worker.run_once('architect-a','a',handler=handler,heartbeat=False)
    preview=client.get('/ntt/connections/accounts?role=sales',headers=auth())
    assert preview.status_code==200 and preview.json['accounts'][0]['customer_id'] is None
    payload={'role':'sales','snapshot_id':ident,'external_id':'account-crm'}
    adopted=client.post('/ntt/connections/accounts',headers=auth(),json=payload)
    assert adopted.status_code==200 and adopted.json['imported']
    again=client.post('/ntt/connections/accounts',headers=auth(),json=payload)
    assert again.json=={'customer_id':adopted.json['customer_id'],'imported':False}
    with conn.cursor() as cur:
        cur.execute("SELECT display_name,industry,origin FROM ntt_customer_accounts WHERE id=%s",(adopted.json['customer_id'],))
        assert cur.fetchone()==('Customer from CRM','Banking','salesforce')
        cur.execute('SELECT count(*) FROM ntt_customer_events WHERE customer_id=%s',(adopted.json['customer_id'],));assert cur.fetchone()[0]==1
    assert client.post('/ntt/connections/accounts',headers=auth('other-token'),json=payload).status_code==404
    assert client.post('/ntt/connections/accounts',headers=auth(),json={**payload,'snapshot_id':str(uuid.uuid4())}).status_code==409


def test_rfp_worker_waits_for_previous_analysis_without_exhausting_attempts(ready):
    from docx import Document
    client,conn,wid=ready;document=Document();document.add_paragraph('Provide ten virtual machines with daily backup in India.')
    data=BytesIO();document.save(data);data.seek(0)
    uploaded=client.post('/ntt/rfps',headers=auth(),data={'role':'sales','file':(data,'cloud.docx')})
    assert uploaded.status_code==200,uploaded.json
    assert worker.run_once('architect-a','a',heartbeat=False)
    with conn.cursor() as cur:
        cur.execute("UPDATE ntt_rfps SET lease_until=clock_timestamp()+interval '10 minutes',lease_id=%s,status='analysing' WHERE id=%s",(str(uuid.uuid4()),uploaded.json['id']))
    assert worker.run_once('architect-a','a',heartbeat=False)
    with conn.cursor() as cur:
        cur.execute("SELECT status,attempts,available_at>clock_timestamp()+interval '9 minutes' FROM ntt_jobs WHERE kind='rfp_analysis'")
        assert cur.fetchone()==('retry',1,True)


def test_upgrade_recovery_preserves_original_actor_and_is_idempotent(ready):
    from services.ntt import recovery
    _,conn,wid=ready;ident=str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute("INSERT INTO ntt_context_documents(id,org_id,workspace_id,scope,title,created_by) VALUES(%s,'a',%s,'organisation','Legacy pending upload','architect-a')",(ident,wid))
        cur.execute("INSERT INTO ntt_context_versions(org_id,workspace_id,document_id,version,filename,sha256,content,created_by) VALUES('a',%s,%s,1,'pending.txt','hash',%s,'architect-a')",(wid,ident,b'Data must stay in India.'))
    assert len(recovery.recover('architect-a','a')['queued'])==1
    assert recovery.recover('architect-a','a')['queued']==[]
    assert worker.run_once('architect-a','a',heartbeat=False)
    with conn.cursor() as cur:
        cur.execute('SELECT actor,status FROM ntt_jobs');assert cur.fetchone()==('architect-a','succeeded')
