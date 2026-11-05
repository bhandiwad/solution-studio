"""Add customer account bindings; deliberately do not infer or grant account access."""
def main():
    from utils.db.connection_pool import db_pool
    with db_pool.get_admin_connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(1234567890)')
            cur.execute('ALTER TABLE ntt_members ADD COLUMN IF NOT EXISTS customer_id TEXT')
        conn.commit()
    print('Customer scope column installed. Existing customer roles require explicit account provisioning.')


if __name__=='__main__':main()
