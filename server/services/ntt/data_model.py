"""Additive domain ledger. Installed transactionally by migrate_ntt_domain.py.

The current deal JSON remains the editing aggregate. These immutable relational
snapshots enforce identity and graph integrity and provide a migration boundary;
they are never a second editable copy of a design.
"""
VERSION = 3
TABLES = {
    'ntt_domain_migrations': '''CREATE TABLE IF NOT EXISTS ntt_domain_migrations (
 version integer PRIMARY KEY CHECK(version>0), applied_at timestamptz NOT NULL DEFAULT clock_timestamp());''',
    'ntt_customer_accounts': '''CREATE TABLE IF NOT EXISTS ntt_customer_accounts (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, id text NOT NULL,
 display_name text NOT NULL, origin text NOT NULL DEFAULT 'legacy',
 industry text NOT NULL DEFAULT '', owner_name text NOT NULL DEFAULT '', revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,id),
 FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));''',
    'ntt_customer_events': '''CREATE TABLE IF NOT EXISTS ntt_customer_events (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, customer_id text NOT NULL,
 revision integer NOT NULL CHECK(revision>0), actor text NOT NULL, profile jsonb NOT NULL,
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,customer_id,revision),
 FOREIGN KEY(org_id,workspace_id,customer_id) REFERENCES ntt_customer_accounts(org_id,workspace_id,id));''',
    'ntt_design_revisions': '''CREATE TABLE IF NOT EXISTS ntt_design_revisions (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, deal_id uuid NOT NULL,
 revision integer NOT NULL CHECK(revision>0), customer_id text NOT NULL,
 schema_version integer NOT NULL DEFAULT 1 CHECK(schema_version=1),
 solution jsonb NOT NULL CHECK(jsonb_typeof(solution)='object' AND solution ? 'nodes' AND solution ? 'edges' AND jsonb_typeof(solution->'nodes')='array' AND jsonb_typeof(solution->'edges')='array'), storage_digest text NOT NULL,
 recorded_by text, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,deal_id,revision),
 FOREIGN KEY(org_id,workspace_id,deal_id) REFERENCES ntt_deals(org_id,workspace_id,id),
 FOREIGN KEY(org_id,workspace_id,customer_id) REFERENCES ntt_customer_accounts(org_id,workspace_id,id));''',
    'ntt_design_resources': '''CREATE TABLE IF NOT EXISTS ntt_design_resources (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, deal_id uuid NOT NULL,
 revision integer NOT NULL, resource_id text NOT NULL, sku text NOT NULL,
 quantity numeric NOT NULL CHECK(quantity>0 AND quantity::text NOT IN ('NaN','Infinity','-Infinity')),
 specification jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,resource_id),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision) REFERENCES ntt_design_revisions(org_id,workspace_id,deal_id,revision));''',
    'ntt_design_relationships': '''CREATE TABLE IF NOT EXISTS ntt_design_relationships (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, deal_id uuid NOT NULL,
 revision integer NOT NULL, relationship_id text NOT NULL, source_id text NOT NULL, target_id text NOT NULL,
 specification jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,relationship_id),
 CHECK(source_id<>target_id),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision,source_id) REFERENCES ntt_design_resources(org_id,workspace_id,deal_id,revision,resource_id),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision,target_id) REFERENCES ntt_design_resources(org_id,workspace_id,deal_id,revision,resource_id));''',
    'ntt_external_references': '''CREATE TABLE IF NOT EXISTS ntt_external_references (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, connection_kind text NOT NULL,
 object_type text NOT NULL, external_id text NOT NULL, customer_id text NOT NULL,
 external_version text, observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,connection_kind,object_type,external_id),
 FOREIGN KEY(org_id,workspace_id,customer_id) REFERENCES ntt_customer_accounts(org_id,workspace_id,id));''',
}
from .domain_records import TABLES as DOMAIN_TABLES, IMMUTABLE as DOMAIN_IMMUTABLE
TABLES.update(DOMAIN_TABLES)
from .jobs import TABLES as JOB_TABLES
from .sync import TABLES as SYNC_TABLES
TABLES.update(JOB_TABLES)
from .worker_access import TABLES as WORKER_TABLES
TABLES.update(WORKER_TABLES)
TABLES.update(SYNC_TABLES)

IMMUTABLE = ('ntt_customer_events', 'ntt_design_revisions', 'ntt_design_resources', 'ntt_design_relationships') + DOMAIN_IMMUTABLE + ('ntt_job_events','ntt_sync_records','ntt_sync_pages')

CAPTURE_SQL = '''
CREATE OR REPLACE FUNCTION ntt_capture_design_revision() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE component jsonb; relationship jsonb; previous_digest text; incoming_digest text;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF NEW.customer_id IS DISTINCT FROM OLD.customer_id THEN
   RAISE EXCEPTION 'An opportunity cannot be reassigned to another customer';
  END IF;
  IF NEW.revision<OLD.revision OR (NEW.solution IS DISTINCT FROM OLD.solution AND NEW.revision<=OLD.revision) THEN
   RAISE EXCEPTION 'Design changes require a newer revision';
  END IF;
 END IF;
 INSERT INTO ntt_customer_accounts(org_id,workspace_id,id,display_name)
 VALUES(NEW.org_id,NEW.workspace_id,NEW.customer_id,NEW.customer_id) ON CONFLICT DO NOTHING;
 incoming_digest=encode(sha256(convert_to(NEW.solution::text,'UTF8')),'hex');
 SELECT storage_digest INTO previous_digest FROM ntt_design_revisions
 WHERE org_id=NEW.org_id AND workspace_id=NEW.workspace_id AND deal_id=NEW.id AND revision=NEW.revision;
 IF FOUND THEN
  IF previous_digest<>incoming_digest THEN RAISE EXCEPTION 'Revision content is immutable'; END IF;
  RETURN NEW;
 END IF;
 INSERT INTO ntt_design_revisions(org_id,workspace_id,deal_id,revision,customer_id,solution,storage_digest,recorded_by)
 VALUES(NEW.org_id,NEW.workspace_id,NEW.id,NEW.revision,NEW.customer_id,NEW.solution,incoming_digest,
        NULLIF(current_setting('myapp.current_user_id',true),''));
 FOR component IN SELECT value FROM jsonb_array_elements(NEW.solution->'nodes') LOOP
  INSERT INTO ntt_design_resources(org_id,workspace_id,deal_id,revision,resource_id,sku,quantity,specification)
  VALUES(NEW.org_id,NEW.workspace_id,NEW.id,NEW.revision,component->>'id',component->>'sku',(component->>'quantity')::numeric,component);
 END LOOP;
 FOR relationship IN SELECT value FROM jsonb_array_elements(NEW.solution->'edges') LOOP
  INSERT INTO ntt_design_relationships(org_id,workspace_id,deal_id,revision,relationship_id,source_id,target_id,specification)
  VALUES(NEW.org_id,NEW.workspace_id,NEW.id,NEW.revision,relationship->>'id',relationship->>'source',relationship->>'target',relationship);
 END LOOP;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ntt_capture_design_revision ON ntt_deals;
CREATE TRIGGER ntt_capture_design_revision AFTER INSERT OR UPDATE ON ntt_deals
 FOR EACH ROW EXECUTE FUNCTION ntt_capture_design_revision();
'''


def install(cur, *, owner=None):
    """Caller must own an isolated/admin transaction; no commits or external calls."""
    from psycopg2 import sql
    cur.execute('SELECT pg_advisory_xact_lock(681140401)')
    for name, ddl in TABLES.items():
        cur.execute(ddl)
        table = sql.Identifier(name)
        if name != 'ntt_domain_migrations':
            cur.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY').format(table))
            cur.execute(sql.SQL('ALTER TABLE {} FORCE ROW LEVEL SECURITY').format(table))
            cur.execute(sql.SQL('DROP POLICY IF EXISTS tenant ON {}').format(table))
            cur.execute(sql.SQL("CREATE POLICY tenant ON {} USING(org_id=current_setting('myapp.current_org_id',true)) WITH CHECK(org_id=current_setting('myapp.current_org_id',true))").format(table))
        if owner:
            cur.execute(sql.SQL('ALTER TABLE {} OWNER TO {}').format(table, sql.Identifier(owner)))
        if name in IMMUTABLE:
            trigger = sql.Identifier(name + '_immutable')
            cur.execute(sql.SQL('DROP TRIGGER IF EXISTS {} ON {}').format(trigger, table))
            cur.execute(sql.SQL('CREATE TRIGGER {} BEFORE UPDATE OR DELETE ON {} FOR EACH ROW EXECUTE FUNCTION platform_version_immutable()').format(trigger, table))
    cur.execute("ALTER TABLE ntt_customer_accounts ADD COLUMN IF NOT EXISTS industry text NOT NULL DEFAULT ''; ALTER TABLE ntt_customer_accounts ADD COLUMN IF NOT EXISTS owner_name text NOT NULL DEFAULT ''; ALTER TABLE ntt_customer_accounts ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 1;")
    from . import domain_records
    cur.execute("ALTER TABLE ntt_cpq_outbox ADD COLUMN IF NOT EXISTS connection_revision integer")
    cur.execute(domain_records.CAPTURE)
    cur.execute(CAPTURE_SQL)
    # Backfill the current saved revision only. Historical events remain original
    # evidence; never fabricate complete snapshots for incomplete historical events.
    cur.execute('UPDATE ntt_deals SET revision=revision')
    cur.execute('SELECT count(*) FROM ntt_deals d LEFT JOIN ntt_design_revisions r ON (r.org_id,r.workspace_id,r.deal_id,r.revision)=(d.org_id,d.workspace_id,d.id,d.revision) WHERE r.deal_id IS NULL')
    if cur.fetchone()[0]:
        raise ValueError('Domain migration did not capture every saved opportunity.')
    cur.execute('SELECT ntt_populate_inventory(r) FROM ntt_design_revisions r')
    cur.execute('''INSERT INTO ntt_quote_lines
      SELECT r.org_id,r.workspace_id,r.id,l->>'node',l->>'sku',r.snapshot->'pricing'->>'currency',
       (l->>'quantity')::numeric,l->>'unit',(l->>'unit_price')::numeric,(l->>'total')::numeric,(l->>'one_time')::boolean,l
      FROM ntt_releases r CROSS JOIN LATERAL jsonb_array_elements(r.snapshot->'pricing'->'lines') l ON CONFLICT DO NOTHING''')
    cur.execute('SELECT org_id,workspace_id,id,revision,solution FROM ntt_deals')
    for org,wid,deal,revision,solution in cur.fetchall():
        domain_records.commercial(cur,org,wid,deal,revision,solution)
    for version in range(1,VERSION+1):
        cur.execute('INSERT INTO ntt_domain_migrations(version) VALUES(%s) ON CONFLICT DO NOTHING', (version,))
