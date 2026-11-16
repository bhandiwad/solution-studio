"""Install context storage and the shared harness ledger without changing deals."""
import logging
logging.disable(logging.CRITICAL)
import os
from psycopg2 import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from utils.db.connection_pool import db_pool
from services.ntt.context import TABLES
from pandita_harness.agent.storage import migrate

with db_pool.get_admin_connection() as conn:
    with conn.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(1234567890)')
        cur.execute("SELECT tableowner FROM pg_tables WHERE schemaname=current_schema() AND tablename='ntt_deals'")
        owner=cur.fetchone()[0]
        for name,ddl in TABLES.items():
            cur.execute(ddl)
            table=sql.Identifier(name)
            cur.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY').format(table))
            cur.execute(sql.SQL('ALTER TABLE {} FORCE ROW LEVEL SECURITY').format(table))
            cur.execute(sql.SQL('DROP POLICY IF EXISTS tenant ON {}').format(table))
            cur.execute(sql.SQL("CREATE POLICY tenant ON {} USING(org_id=current_setting('myapp.current_org_id',true)) WITH CHECK(org_id=current_setting('myapp.current_org_id',true))").format(table))
            cur.execute(sql.SQL('ALTER TABLE {} OWNER TO {}').format(table,sql.Identifier(owner)))
    conn.commit()
url=URL.create('postgresql+psycopg2',username=os.environ['POSTGRES_USER'],password=os.environ['POSTGRES_PASSWORD'],host=os.environ['POSTGRES_HOST'],port=int(os.environ['POSTGRES_PORT']),database=os.environ['POSTGRES_DB'])
engine=create_engine(url,hide_parameters=True)
migrate(engine)
with db_pool.get_admin_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("DO $$ BEGIN IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='ntt_agent_runtime') THEN CREATE ROLE ntt_agent_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS; END IF; END $$")
        cur.execute('GRANT USAGE ON SCHEMA agent TO ntt_agent_runtime')
        cur.execute('GRANT SELECT ON agent.schema_version,agent.workspace_policies TO ntt_agent_runtime')
        cur.execute('GRANT SELECT,INSERT,UPDATE ON agent.sessions TO ntt_agent_runtime')
        cur.execute('GRANT SELECT,INSERT ON agent.events,agent.commands TO ntt_agent_runtime')
        cur.execute(sql.SQL('GRANT ntt_agent_runtime TO {}').format(sql.Identifier(os.environ['POSTGRES_USER'])))
    conn.commit()
engine.dispose()
print('Context tables and tenant-isolated harness ledger installed. No opportunity state changed.')
