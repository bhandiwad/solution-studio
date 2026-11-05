"""Install the RFP tables with the existing NTT tenant isolation and ownership."""
import logging
logging.disable(logging.CRITICAL)
from psycopg2 import sql
from utils.db.connection_pool import db_pool
from services.ntt.rfp import TABLES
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
print('Installed workspace-scoped RFP storage and audit tables.')
