"""Roles, launch scope and monitoring at the real scoped database boundary."""
from io import BytesIO
import uuid
import pytest
from psycopg2 import sql
from services.ntt import service,tracking,worker,worker_access,jobs,readiness,monitoring,launch_scope,release,cpq
from services.platform import workspaces as w,versions
from test_v04_routes import http_workspace,auth
from test_durable_foundation import ready,enqueue


def provision(conn,wid):
    user='svc:'+str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute('SELECT current_user');role=cur.fetchone()[0]
        cur.execute('RESET ROLE')
        cur.execute('CREATE TABLE platform_service_accounts(org_id text,workspace_id uuid,user_id text,enabled boolean)')
        cur.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE ON platform_service_accounts TO {}').format(sql.Identifier(role)))
        cur.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
        cur.execute("INSERT INTO users VALUES(%s,'a','Operations','worker@service.invalid')",(user,))
        cur.execute("INSERT INTO platform_service_accounts VALUES('a',%s,%s,true)",(wid,user))
        cur.execute("INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES('a',%s,%s,true)",(wid,user))
        cur.execute("INSERT INTO ntt_worker_principals(org_id,workspace_id,user_id,created_by) VALUES('a',%s,%s,'admin-a')",(wid,user))
        from services.platform.access_permissions import application_domain
        cur.execute("INSERT INTO casbin_rule(ptype,v0,v1,v2) VALUES('g',%s,'fabric_solution_operator',%s)",(user,application_domain('a','ntt')))
    from utils.auth.enforcer import increment_policy_version
    increment_policy_version()
    return user


def test_worker_has_no_human_role_and_original_actor_is_preserved(ready):
    client,conn,wid=ready;user=provision(conn,wid)
    with conn.cursor() as cur:
        with pytest.raises(w.Forbidden):service.access(cur,user,'a',wid,'architect')
        # Even a legacy architect membership must not make automation assignable.
        cur.execute("INSERT INTO ntt_members(org_id,workspace_id,user_id,role) VALUES('a',%s,%s,'architect')",(wid,user))
        assert user not in {p['user_id'] for p in tracking.roster(cur,'a',wid)}
    uploaded=client.post('/ntt/context',headers=auth('architect-token'),data={'role':'architect','scope':'customer','customer_id':'acme','file':(BytesIO(b'Keep this customer data in India.'),'context.txt')})
    assert uploaded.status_code==200
    assert worker.run_once(user,'a',heartbeat=False)
    with conn.cursor() as cur:
        cur.execute('SELECT actor,status FROM ntt_jobs');assert cur.fetchone()==('architect-a','succeeded')
        cur.execute('UPDATE ntt_worker_principals SET enabled=false WHERE user_id=%s',(user,))
    with pytest.raises((w.Forbidden,w.NotFound)):worker.run_once(user,'a',heartbeat=False)


@pytest.mark.parametrize('table',['platform_service_accounts','platform_workspace_members'])
def test_disabling_service_or_membership_revokes_worker(ready,table):
    _,conn,wid=ready;user=provision(conn,wid)
    with conn.cursor() as cur:
        cur.execute(sql.SQL('UPDATE {} SET enabled=false WHERE user_id=%s').format(sql.Identifier(table)),(user,))
    with pytest.raises((w.Forbidden,w.NotFound)):worker.run_once(user,'a',heartbeat=False)
    with pytest.raises((w.Forbidden,w.NotFound)):worker.run_once(user,'b',heartbeat=False)


def test_long_running_job_renews_worker_heartbeat(ready):
    _,conn,wid=ready;enqueue(conn,wid)
    with conn.cursor() as cur:
        job=jobs.claim(cur,'a',wid,'architect-a')
        cur.execute("UPDATE ntt_worker_heartbeats SET last_seen=clock_timestamp()-interval '3 minutes'")
        assert not monitoring.snapshot(cur,'a',wid)['worker']['alive']
        assert jobs.renew(cur,job)
        assert monitoring.snapshot(cur,'a',wid)['worker']['alive']
        cur.execute("UPDATE ntt_jobs SET lease_until=clock_timestamp()-interval '1 second'")
        assert not jobs.renew(cur,job)


def test_readiness_scope_keeps_out_of_scope_incidents_visible(ready,monkeypatch):
    _,conn,wid=ready;monkeypatch.setenv('NTT_LAUNCH_SCOPE','assessment')
    ident=enqueue(conn,wid,kind='cpq_delivery',payload={'release_id':str(uuid.uuid4())})
    with conn.cursor() as cur:
        job=jobs.claim(cur,'a',wid,'architect-a');jobs.finish(cur,job,'architect-a',error='not_configured',permanent=True)
    r=readiness.report('architect-a','a');checks={c['id']:c for c in r['checks']}
    assert checks['oracle_cpq_configuration']['status']=='not_required'
    assert checks['dead_letter_queue']['status']=='warning'
    assert r['operations']['failed_jobs']==1 and r['operations']['alerts'][0]['id']==ident
    assert checks['enterprise_identity_configuration']['status']=='fail'
    monkeypatch.setenv('NTT_LAUNCH_SCOPE','assessment,quoting')
    checks={c['id']:c for c in readiness.report('architect-a','a')['checks']}
    assert checks['oracle_cpq_configuration']['status']=='fail'
    assert checks['dead_letter_queue']['status']=='fail'
    assert checks['billing_configuration']['status']=='not_required'


def test_scope_cannot_be_changed_by_client_and_blocks_production_quote(monkeypatch):
    monkeypatch.setenv('NTT_OPERATING_MODE','production');monkeypatch.setenv('NTT_LAUNCH_SCOPE','assessment')
    with pytest.raises(w.Forbidden):release.commit(None,None,None,None,None,None,None,None)
    with pytest.raises(w.Forbidden):cpq.dispatch('a','a','x',{'scope':'quoting'})
    monkeypatch.setenv('NTT_LAUNCH_SCOPE','quoting,cmdb')
    assert launch_scope.configured()['required_connectors']==['oracle_cpq','servicenow']
    launch_scope.require('quoting')
    for value in ('','quoting,unknown','assessment,assessment'):
        monkeypatch.setenv('NTT_LAUNCH_SCOPE',value)
        with pytest.raises(ValueError):launch_scope.configured()


def test_monitoring_authority_delay_metrics_and_no_payload_leak(ready):
    client,conn,wid=ready;ident=enqueue(conn,wid)
    with conn.cursor() as cur:
        cur.execute("UPDATE ntt_jobs SET available_at=clock_timestamp()-interval '6 minutes',payload=payload||'{\"secret\":\"DO_NOT_EXPORT\"}'::jsonb WHERE id=%s",(ident,))
    r=client.get('/ntt/monitoring?role=architect',headers=auth('architect-token'))
    assert r.status_code==200 and r.json['oldest_overdue_seconds']>=360
    assert 'DO_NOT_EXPORT' not in str(r.json)
    assert any(a['id']==ident and a['owner']=='Architect A' for a in r.json['alerts'])
    metrics=monitoring.metrics(r.json);assert 'ntt_operations_worker_alive 0' in metrics and 'DO_NOT_EXPORT' not in metrics
    assert client.get('/ntt/monitoring?role=architect',headers=auth()).status_code==403
    assert client.get('/ntt/monitoring?role=architect',headers=auth('other-token')).status_code==404


def test_revoked_original_actor_cannot_be_replaced_by_worker_authority(ready):
    client,conn,wid=ready;user=provision(conn,wid)
    uploaded=client.post('/ntt/context',headers=auth('architect-token'),data={'role':'architect','scope':'customer','customer_id':'acme','file':(BytesIO(b'Never bypass the original document owner.'),'policy.txt')})
    with conn.cursor() as cur:cur.execute("DELETE FROM ntt_members WHERE user_id='architect-a'")
    assert worker.run_once(user,'a',heartbeat=False)
    with conn.cursor() as cur:
        cur.execute('SELECT actor,status,error_code FROM ntt_jobs');assert cur.fetchone()==('architect-a','dead','Forbidden')
        cur.execute('SELECT status FROM ntt_context_documents WHERE id=%s',(uploaded.json['id'],));assert cur.fetchone()[0]=='processing'


def test_recovery_keeps_current_scope_and_original_actor(ready):
    _,conn,wid=ready;user=provision(conn,wid)
    ident=enqueue(conn,wid)
    seen=[]
    assert worker.run_once(user,'a',handler=lambda job:(seen.append((job['actor'],job['role'])) or {'done':True},False),heartbeat=False)
    assert seen==[('architect-a','architect')]
    with conn.cursor() as cur:
        cur.execute('SELECT status FROM ntt_jobs WHERE id=%s',(ident,));assert cur.fetchone()[0]=='succeeded'
