"""Run only against a disposable PostgreSQL database (PLATFORM_DB_TEST=1)."""
import os
import uuid
from copy import deepcopy
import json
import pytest
import psycopg2
from psycopg2 import sql
from services.ntt import data_model

pytestmark=pytest.mark.skipif(os.getenv('PLATFORM_DB_TEST')!='1',reason='Disposable database opt-in required')


@pytest.fixture
def ledger():
    connection=psycopg2.connect(host=os.environ['POSTGRES_HOST'],port=os.environ['POSTGRES_PORT'],dbname=os.environ['POSTGRES_DB'],user=os.environ['POSTGRES_USER'],password=os.environ['POSTGRES_PASSWORD'])
    schema='ntt_ledger_'+uuid.uuid4().hex[:12]
    role='ntt_ledger_role_'+uuid.uuid4().hex[:12]
    with connection.cursor() as cur:
        cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
        cur.execute('CREATE TABLE platform_workspaces(org_id varchar(255),id uuid,PRIMARY KEY(org_id,id))')
        cur.execute("CREATE FUNCTION platform_version_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'immutable'; END $$")
        from services.ntt.schema import TABLES
        cur.execute(TABLES['ntt_deals'])
        from services.ntt.release import RELEASE_TABLES
        for ddl in RELEASE_TABLES.values():cur.execute(ddl)
        cur.execute(sql.SQL('CREATE ROLE {} NOLOGIN NOSUPERUSER NOBYPASSRLS').format(sql.Identifier(role)))
    connection.commit()
    try:
        yield connection,role
    finally:
        connection.rollback()
        with connection.cursor() as cur:
            cur.execute('RESET ROLE')
            cur.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
            cur.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
        connection.commit();connection.close()


def seed(cur):
    wid,deal=str(uuid.uuid4()),str(uuid.uuid4())
    from services.ntt.domain import new_solution
    solution={**new_solution('Existing design','shared','2 VMs, backup, no DR'), 'name':'Existing design','nodes':[{'id':'app','label':'App','sku':'vm-m','quantity':10,'zone':'Primary'},{'id':'db','label':'DB','sku':'vm-m','quantity':1,'zone':'Primary'}],
              'edges':[{'id':'app-db','source':'app','target':'db'}]}
    cur.execute('INSERT INTO platform_workspaces VALUES(%s,%s)',('tenant-a',wid))
    cur.execute('INSERT INTO ntt_deals(id,org_id,workspace_id,customer_id,solution,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(deal,'tenant-a',wid,'customer-a',json.dumps(solution),'sales-a'))
    return wid,deal,solution


def test_backfill_immutable_revision_graph_and_tenant_boundaries(ledger):
    conn,role=ledger
    with conn.cursor() as cur:
        wid,deal,solution=seed(cur)
        data_model.install(cur)
        data_model.install(cur)  # Retry is idempotent, including backfill.
        cur.execute('SELECT count(*) FROM ntt_design_revisions');assert cur.fetchone()[0]==1
        cur.execute('SELECT count(*) FROM ntt_design_resources');assert cur.fetchone()[0]==2
        cur.execute('SELECT solution FROM ntt_deals');assert cur.fetchone()[0]==solution
        changed=deepcopy(solution);changed['nodes'][0]['quantity']=12
        cur.execute('UPDATE ntt_deals SET solution=%s,revision=2 WHERE id=%s',(json.dumps(changed),deal))
        cur.execute('SELECT solution FROM ntt_design_revisions ORDER BY revision')
        assert [r[0] for r in cur.fetchall()]==[solution,changed]
    conn.commit()
    for statement,args in [
        ('UPDATE ntt_design_resources SET quantity=999',()),
        ('UPDATE ntt_deals SET solution=%s WHERE id=%s',(json.dumps(solution),deal)),
        ('UPDATE ntt_deals SET customer_id=%s WHERE id=%s',('customer-b',deal)),
    ]:
        with pytest.raises(psycopg2.Error):
            with conn.cursor() as cur:cur.execute(statement,args)
        conn.rollback()
    invalid=deepcopy(changed);invalid['edges'][0]['target']='missing'
    with pytest.raises(psycopg2.IntegrityError):
        with conn.cursor() as cur:cur.execute('UPDATE ntt_deals SET solution=%s,revision=3 WHERE id=%s',(json.dumps(invalid),deal))
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute('SELECT revision FROM ntt_deals');assert cur.fetchone()[0]==2
        cur.execute('SELECT current_schema()');schema=cur.fetchone()[0]
        cur.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
        cur.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
        cur.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
        cur.execute("SELECT set_config('myapp.current_org_id','tenant-b',true)")
        for table in ('ntt_customer_accounts','ntt_design_revisions','ntt_design_resources','ntt_design_relationships'):
            cur.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table)))
            assert cur.fetchone()[0]==0
        cur.execute("SELECT set_config('myapp.current_org_id','tenant-a',true)")
        cur.execute('SELECT count(*) FROM ntt_design_revisions');assert cur.fetchone()[0]==2
    conn.rollback()


def test_invalid_legacy_graph_aborts_entire_migration_without_altering_deal(ledger):
    conn,_=ledger
    with conn.cursor() as cur:
        _,deal,solution=seed(cur)
        solution['edges'][0]['target']='missing'
        cur.execute('UPDATE ntt_deals SET solution=%s WHERE id=%s',(json.dumps(solution),deal))
    conn.commit()
    with pytest.raises(psycopg2.IntegrityError):
        with conn.cursor() as cur:data_model.install(cur)
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('ntt_design_revisions')");assert cur.fetchone()[0] is None
        cur.execute('SELECT solution FROM ntt_deals');assert cur.fetchone()[0]==solution
