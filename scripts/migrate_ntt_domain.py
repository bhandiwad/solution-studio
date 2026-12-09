"""Add relational revision integrity and backfill current deals in one transaction.

Run inside the configured AgentFabric host after taking a database backup.
No source deal contents, approvals, historical events or released quotes change.
"""
from utils.db.connection_pool import db_pool
from services.ntt.data_model import install

if __name__ == '__main__':
    with db_pool.get_admin_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT tableowner FROM pg_tables WHERE schemaname=current_schema() AND tablename='ntt_deals'")
            row = cur.fetchone()
            if not row:
                raise RuntimeError('Install the NTT workspace schema before this migration.')
            install(cur, owner=row[0])
        conn.commit()
    print('Domain revision ledger installed and current opportunities reconciled.')
