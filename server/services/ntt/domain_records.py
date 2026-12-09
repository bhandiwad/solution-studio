"""Versioned relational read models, derived atomically from domain writes.

The editor aggregate remains the write boundary. These records are not independently
editable: a design mutation or a commercial calculation creates a new immutable set.
Historical releases use their stored prices, never today's catalog.
"""
from psycopg2.extras import execute_values
from services.platform.versions import canonical
from .rules import signature

SCOPE = 'org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL'
DESIGN = SCOPE + ', deal_id uuid NOT NULL, revision integer NOT NULL'
DESIGN_FK = 'FOREIGN KEY(org_id,workspace_id,deal_id,revision) REFERENCES ntt_design_revisions(org_id,workspace_id,deal_id,revision)'
TABLES = {
 'ntt_inventory_assets': f'''CREATE TABLE IF NOT EXISTS ntt_inventory_assets (
 {DESIGN}, asset_kind text NOT NULL CHECK(asset_kind IN ('host','datastore','licence')), asset_id text NOT NULL,
 name text, physical_cores numeric CHECK(physical_cores>=0 AND physical_cores::text NOT IN ('NaN','Infinity','-Infinity')), sockets numeric CHECK(sockets>=0 AND sockets::text NOT IN ('NaN','Infinity','-Infinity')),
 capacity_gib numeric CHECK(capacity_gib>=0 AND capacity_gib::text NOT IN ('NaN','Infinity','-Infinity')), specification jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,asset_kind,asset_id), {DESIGN_FK});''',
 'ntt_inventory_workloads': f'''CREATE TABLE IF NOT EXISTS ntt_inventory_workloads (
 {DESIGN}, workload_id text NOT NULL, name text NOT NULL, vcpu numeric CHECK(vcpu>=0 AND vcpu::text NOT IN ('NaN','Infinity','-Infinity')),
 memory_gib numeric CHECK(memory_gib>=0 AND memory_gib::text NOT IN ('NaN','Infinity','-Infinity')), disk_gib numeric CHECK(disk_gib>=0 AND disk_gib::text NOT IN ('NaN','Infinity','-Infinity')),
 environment text, site text, guest_os text, specification jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,workload_id), {DESIGN_FK});''',
 'ntt_workload_networks': f'''CREATE TABLE IF NOT EXISTS ntt_workload_networks (
 {DESIGN}, workload_id text NOT NULL, ordinal integer NOT NULL, name text, vlan_id text,
 specification jsonb NOT NULL, PRIMARY KEY(org_id,workspace_id,deal_id,revision,workload_id,ordinal),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision,workload_id) REFERENCES ntt_inventory_workloads(org_id,workspace_id,deal_id,revision,workload_id));''',
 'ntt_workload_storage': f'''CREATE TABLE IF NOT EXISTS ntt_workload_storage (
 {DESIGN}, workload_id text NOT NULL, ordinal integer NOT NULL, datastore_id text,
 allocated_gib numeric CHECK(allocated_gib>=0 AND allocated_gib::text NOT IN ('NaN','Infinity','-Infinity')), specification jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,workload_id,ordinal),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision,workload_id) REFERENCES ntt_inventory_workloads(org_id,workspace_id,deal_id,revision,workload_id));''',
 'ntt_requirements': f'''CREATE TABLE IF NOT EXISTS ntt_requirements (
 {DESIGN}, kind text NOT NULL CHECK(kind IN ('fact','answer','evidence')), key text NOT NULL,
 value jsonb NOT NULL, PRIMARY KEY(org_id,workspace_id,deal_id,revision,kind,key), {DESIGN_FK});''',
 'ntt_catalog_versions': f'''CREATE TABLE IF NOT EXISTS ntt_catalog_versions (
 {SCOPE}, digest text NOT NULL, pricebook text NOT NULL, currency text NOT NULL,
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,digest), FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));''',
 'ntt_catalog_products': f'''CREATE TABLE IF NOT EXISTS ntt_catalog_products (
 {SCOPE}, catalog_digest text NOT NULL, product_id text NOT NULL, sku text NOT NULL, unit text NOT NULL,
 price numeric CHECK(price>=0 AND price::text NOT IN ('NaN','Infinity','-Infinity')), floor numeric CHECK(floor>=0 AND floor::text NOT IN ('NaN','Infinity','-Infinity')), approval_status text NOT NULL,
 specification jsonb NOT NULL, PRIMARY KEY(org_id,workspace_id,catalog_digest,product_id),
 FOREIGN KEY(org_id,workspace_id,catalog_digest) REFERENCES ntt_catalog_versions(org_id,workspace_id,digest));''',
 'ntt_commercial_calculations': f'''CREATE TABLE IF NOT EXISTS ntt_commercial_calculations (
 {DESIGN}, digest text NOT NULL, catalog_digest text NOT NULL, currency text NOT NULL,
 monthly numeric(24,2) NOT NULL CHECK(monthly>=0 AND monthly::text<>'NaN'), setup numeric(24,2) NOT NULL CHECK(setup>=0 AND setup::text<>'NaN'), contract numeric(24,2) NOT NULL CHECK(contract>=0 AND contract::text<>'NaN'),
 complete boolean NOT NULL, snapshot jsonb NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,digest), {DESIGN_FK},
 FOREIGN KEY(org_id,workspace_id,catalog_digest) REFERENCES ntt_catalog_versions(org_id,workspace_id,digest));''',
 'ntt_bom_lines': f'''CREATE TABLE IF NOT EXISTS ntt_bom_lines (
 {DESIGN}, calculation_digest text NOT NULL, resource_id text NOT NULL,
 sku text NOT NULL, quantity numeric NOT NULL CHECK(quantity>0 AND quantity::text NOT IN ('NaN','Infinity','-Infinity')), unit text NOT NULL,
 unit_price numeric(24,2) NOT NULL CHECK(unit_price>=0 AND unit_price::text<>'NaN'), total numeric(24,2) NOT NULL CHECK(total>=0 AND total::text<>'NaN'), one_time boolean NOT NULL,
 specification jsonb NOT NULL, PRIMARY KEY(org_id,workspace_id,deal_id,revision,calculation_digest,resource_id),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision,calculation_digest) REFERENCES ntt_commercial_calculations(org_id,workspace_id,deal_id,revision,digest),
 FOREIGN KEY(org_id,workspace_id,deal_id,revision,resource_id) REFERENCES ntt_design_resources(org_id,workspace_id,deal_id,revision,resource_id));''',
 'ntt_review_tasks': f'''CREATE TABLE IF NOT EXISTS ntt_review_tasks (
 {DESIGN}, role text NOT NULL, status text NOT NULL CHECK(status IN ('pending','on_hold','approved','changes_requested','superseded')), assignee text, decision_actor text,
 decision_at timestamptz, assigned_at timestamptz, detail jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,role), {DESIGN_FK});''',
 'ntt_review_decisions': f'''CREATE TABLE IF NOT EXISTS ntt_review_decisions (
 {DESIGN}, role text NOT NULL, digest text NOT NULL, status text NOT NULL, actor text,
 detail jsonb NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,deal_id,revision,role,digest),
 UNIQUE(org_id,workspace_id,deal_id,role,digest), {DESIGN_FK});''',
 'ntt_quote_lines': f'''CREATE TABLE IF NOT EXISTS ntt_quote_lines (
 {SCOPE}, release_id uuid NOT NULL, resource_id text NOT NULL, sku text NOT NULL, currency text NOT NULL,
 quantity numeric NOT NULL CHECK(quantity>0 AND quantity::text NOT IN ('NaN','Infinity','-Infinity')), unit text NOT NULL, unit_price numeric(24,2) NOT NULL CHECK(unit_price>=0 AND unit_price::text<>'NaN'),
 total numeric(24,2) NOT NULL CHECK(total>=0 AND total::text<>'NaN'), one_time boolean NOT NULL, specification jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,release_id,resource_id),
 FOREIGN KEY(org_id,workspace_id,release_id) REFERENCES ntt_releases(org_id,workspace_id,id));''',
}
IMMUTABLE = tuple(name for name in TABLES if name != 'ntt_review_tasks')

CAPTURE = '''
CREATE OR REPLACE FUNCTION ntt_populate_inventory(NEW ntt_design_revisions) RETURNS void LANGUAGE plpgsql AS $$
DECLARE item jsonb; member jsonb; ord bigint; pair record; section text; source_items jsonb;
BEGIN
 FOREACH section IN ARRAY ARRAY['host','datastore','licence'] LOOP
  source_items=CASE section WHEN 'host' THEN NEW.solution->'migration'->'source_estate'->'hosts'
   WHEN 'datastore' THEN NEW.solution->'intake'->'storage_inventory'->'datastores'
   ELSE NEW.solution->'intake'->'license_inventory'->'licenses' END;
  FOR member,ord IN SELECT value,ordinality FROM jsonb_array_elements(COALESCE(source_items,'[]')) WITH ORDINALITY LOOP
   INSERT INTO ntt_inventory_assets VALUES(NEW.org_id,NEW.workspace_id,NEW.deal_id,NEW.revision,section,
    COALESCE(member->>'id',section||'-'||ord),member->>'name',(member->>'physical_cores')::numeric,
    (member->>'sockets')::numeric,(member->>'capacity_gib')::numeric,member) ON CONFLICT DO NOTHING;
  END LOOP;
 END LOOP;
 FOR item IN SELECT value FROM jsonb_array_elements(COALESCE(NEW.solution->'workloads','[]')) LOOP
  INSERT INTO ntt_inventory_workloads VALUES(NEW.org_id,NEW.workspace_id,NEW.deal_id,NEW.revision,
   item->>'id',item->>'name',(item->>'vcpu')::numeric,(item->>'ram_gib')::numeric,(item->>'disk_gib')::numeric,
   item->>'environment',item->>'site',item->>'guest_os',item) ON CONFLICT DO NOTHING;
  FOR member,ord IN SELECT value,ordinality FROM jsonb_array_elements(COALESCE(item->'networks','[]')) WITH ORDINALITY LOOP
   INSERT INTO ntt_workload_networks VALUES(NEW.org_id,NEW.workspace_id,NEW.deal_id,NEW.revision,item->>'id',ord,member->>'name',member->>'vlan_id',member) ON CONFLICT DO NOTHING;
  END LOOP;
  FOR member,ord IN SELECT value,ordinality FROM jsonb_array_elements(COALESCE(item->'storage','[]')) WITH ORDINALITY LOOP
   INSERT INTO ntt_workload_storage VALUES(NEW.org_id,NEW.workspace_id,NEW.deal_id,NEW.revision,item->>'id',ord,member->>'datastore_id',(member->>'allocated_gib')::numeric,member) ON CONFLICT DO NOTHING;
  END LOOP;
 END LOOP;
 FOREACH section IN ARRAY ARRAY['facts','answers','evidence'] LOOP
  FOR pair IN SELECT key,value FROM jsonb_each(COALESCE(NEW.solution->section,'{}')) LOOP
   INSERT INTO ntt_requirements VALUES(NEW.org_id,NEW.workspace_id,NEW.deal_id,NEW.revision,
    CASE section WHEN 'facts' THEN 'fact' WHEN 'answers' THEN 'answer' ELSE 'evidence' END,pair.key,pair.value) ON CONFLICT DO NOTHING;
  END LOOP;
 END LOOP;
 RETURN;
END $$;
CREATE OR REPLACE FUNCTION ntt_capture_inventory() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN PERFORM ntt_populate_inventory(NEW); RETURN NEW; END $$;
DROP TRIGGER IF EXISTS ntt_inventory_projection ON ntt_design_revisions;
CREATE TRIGGER ntt_inventory_projection AFTER INSERT ON ntt_design_revisions FOR EACH ROW EXECUTE FUNCTION ntt_capture_inventory();

CREATE OR REPLACE FUNCTION ntt_capture_reviews() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item record; rev integer;
BEGIN
 UPDATE ntt_review_tasks SET status='superseded' WHERE org_id=NEW.org_id AND workspace_id=NEW.workspace_id AND deal_id=NEW.id AND revision<>NEW.revision AND status IN ('pending','on_hold');
 FOR item IN SELECT key,value FROM jsonb_each(NEW.approvals) LOOP
  INSERT INTO ntt_review_tasks VALUES(NEW.org_id,NEW.workspace_id,NEW.id,NEW.revision,item.key,
   CASE WHEN item.value->>'status'='pending' AND NEW.status<>'in_review' THEN 'on_hold' ELSE item.value->>'status' END,
   item.value->'assignment'->>'user_id',item.value->>'actor',(item.value->>'decided_at')::timestamptz,
   (item.value->'assignment'->>'at')::timestamptz,item.value)
  ON CONFLICT(org_id,workspace_id,deal_id,revision,role) DO UPDATE SET status=EXCLUDED.status,
   assignee=EXCLUDED.assignee,decision_actor=EXCLUDED.decision_actor,decision_at=EXCLUDED.decision_at,
   assigned_at=EXCLUDED.assigned_at,detail=EXCLUDED.detail;
  IF item.value->>'status' IN ('approved','changes_requested') THEN
   INSERT INTO ntt_review_decisions(org_id,workspace_id,deal_id,revision,role,digest,status,actor,detail)
    VALUES(NEW.org_id,NEW.workspace_id,NEW.id,NEW.revision,item.key,encode(sha256(convert_to(item.value::text,'UTF8')),'hex'),item.value->>'status',item.value->>'actor',item.value)
    ON CONFLICT DO NOTHING;
  END IF;
 END LOOP;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ntt_z_review_projection ON ntt_deals;
CREATE TRIGGER ntt_z_review_projection AFTER INSERT OR UPDATE ON ntt_deals FOR EACH ROW EXECUTE FUNCTION ntt_capture_reviews();

CREATE OR REPLACE FUNCTION ntt_capture_quote() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item jsonb;
BEGIN
 FOR item IN SELECT value FROM jsonb_array_elements(NEW.snapshot->'pricing'->'lines') LOOP
  INSERT INTO ntt_quote_lines VALUES(NEW.org_id,NEW.workspace_id,NEW.id,item->>'node',item->>'sku',NEW.snapshot->'pricing'->>'currency',
   (item->>'quantity')::numeric,item->>'unit',(item->>'unit_price')::numeric,(item->>'total')::numeric,(item->>'one_time')::boolean,item);
 END LOOP;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ntt_quote_projection ON ntt_releases;
CREATE TRIGGER ntt_quote_projection AFTER INSERT ON ntt_releases FOR EACH ROW EXECUTE FUNCTION ntt_capture_quote();
'''


def installed(cur):
    cur.execute("SELECT to_regclass('ntt_commercial_calculations')")
    return bool(cur.fetchone()[0])


def commercial(cur, org, wid, deal, revision, solution, *, pricing=None):
    from .catalog import items_for, currency_for
    from .domain import price
    if not installed(cur):
        return
    pricing = pricing or price(solution)
    items = items_for(solution.get('pricebook'))
    selected = {n['sku']: items[n['sku']] for n in solution['nodes'] if n['sku'] in items}
    catalog_digest = signature(selected)
    cur.execute('INSERT INTO ntt_catalog_versions(org_id,workspace_id,digest,pricebook,currency) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                (org,wid,catalog_digest,pricing['pricebook'],currency_for(solution.get('pricebook'))))
    if selected:
        execute_values(cur, 'INSERT INTO ntt_catalog_products VALUES %s ON CONFLICT DO NOTHING',
            [(org,wid,catalog_digest,key,item['sku'],item['unit'],item.get('price'),item.get('floor'),item.get('price_status',item.get('status','unknown')),canonical(item)) for key,item in selected.items()])
    digest = signature({'pricing':pricing,'catalog':catalog_digest})
    cur.execute('INSERT INTO ntt_commercial_calculations(org_id,workspace_id,deal_id,revision,digest,catalog_digest,currency,monthly,setup,contract,complete,snapshot) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING digest',
                (org,wid,deal,revision,digest,catalog_digest,pricing['currency'],pricing['monthly'],pricing['setup'],pricing['contract'],pricing['complete'],canonical(pricing)))
    if cur.fetchone() and pricing['lines']:
        execute_values(cur, 'INSERT INTO ntt_bom_lines VALUES %s', [(org,wid,deal,revision,digest,line['node'],line['sku'],line['quantity'],line['unit'],line['unit_price'],line['total'],line['one_time'],canonical(line)) for line in pricing['lines']])
    return digest
