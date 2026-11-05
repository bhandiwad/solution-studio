TABLES={
 'ntt_deals': '''CREATE TABLE IF NOT EXISTS ntt_deals (
 id UUID PRIMARY KEY, org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL,
 customer_id TEXT NOT NULL, solution JSONB NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 status TEXT NOT NULL DEFAULT 'draft', approvals JSONB NOT NULL DEFAULT '{}',
 created_by TEXT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(org_id,workspace_id,id), FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));''',
 'ntt_events': '''CREATE TABLE IF NOT EXISTS ntt_events (
 id UUID PRIMARY KEY, org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, deal_id UUID NOT NULL,
 revision INTEGER NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL, action TEXT NOT NULL,
 detail JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(org_id,workspace_id,deal_id) REFERENCES ntt_deals(org_id,workspace_id,id));
 CREATE INDEX IF NOT EXISTS ntt_events_deal ON ntt_events(org_id,deal_id,created_at);
 DROP TRIGGER IF EXISTS ntt_events_immutable ON ntt_events;
 CREATE TRIGGER ntt_events_immutable BEFORE UPDATE OR DELETE ON ntt_events FOR EACH ROW EXECUTE FUNCTION platform_version_immutable();''',
 'ntt_members': '''CREATE TABLE IF NOT EXISTS ntt_members (
 org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, user_id TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('sales','architect','product','finance','delivery','business_head','customer','demo-admin')),
 PRIMARY KEY(org_id,workspace_id,user_id), FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));'''
}

TABLES['ntt_members'] += "ALTER TABLE ntt_members DROP CONSTRAINT IF EXISTS ntt_members_role_check; ALTER TABLE ntt_members ADD CONSTRAINT ntt_members_role_check CHECK(role IN ('sales','architect','product','finance','delivery','business_head','customer','demo-admin'));"
TABLES['ntt_members'] += "ALTER TABLE ntt_members ADD COLUMN IF NOT EXISTS customer_id TEXT;"

TABLES['ntt_review_personas'] = '''CREATE TABLE IF NOT EXISTS ntt_review_personas (
 org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, id TEXT NOT NULL,
 name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('sales','architect','product','finance','delivery','business_head')),
 enabled BOOLEAN NOT NULL DEFAULT true, created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,id), UNIQUE(org_id,workspace_id,role),
 FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));'''

TABLES['ntt_rulebooks'] = """CREATE TABLE IF NOT EXISTS ntt_rulebooks (
 org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, version INTEGER NOT NULL,
 rules JSONB NOT NULL, created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,version), FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));
 DROP TRIGGER IF EXISTS ntt_rulebooks_immutable ON ntt_rulebooks;
 CREATE TRIGGER ntt_rulebooks_immutable BEFORE UPDATE OR DELETE ON ntt_rulebooks FOR EACH ROW EXECUTE FUNCTION platform_version_immutable();"""

TABLES['ntt_connections'] = '''CREATE TABLE IF NOT EXISTS ntt_connections (
 org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, kind TEXT NOT NULL,
 revision INTEGER NOT NULL, specification JSONB NOT NULL, created_by TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,kind,revision), FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));
 DROP TRIGGER IF EXISTS ntt_connections_immutable ON ntt_connections;
 CREATE TRIGGER ntt_connections_immutable BEFORE UPDATE OR DELETE ON ntt_connections FOR EACH ROW EXECUTE FUNCTION platform_version_immutable();'''

from .release import RELEASE_TABLES
TABLES.update(RELEASE_TABLES)

from .rfp import TABLES as RFP_TABLES
TABLES.update(RFP_TABLES)

TABLES['ntt_rule_drafts'] = '''CREATE TABLE IF NOT EXISTS ntt_rule_drafts (
 org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, id UUID NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0), base_version INTEGER NOT NULL CHECK(base_version>=0),
 operation TEXT NOT NULL CHECK(operation IN ('upsert','retire')), rule_id TEXT NOT NULL,
 rule JSONB NOT NULL, reason TEXT NOT NULL DEFAULT '', status TEXT NOT NULL CHECK(status IN ('draft','published')),
 published_version INTEGER, created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,id,revision),
 FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));
 CREATE INDEX IF NOT EXISTS ntt_rule_drafts_latest ON ntt_rule_drafts(org_id,workspace_id,id,revision DESC);
 DROP TRIGGER IF EXISTS ntt_rule_drafts_immutable ON ntt_rule_drafts;
 CREATE TRIGGER ntt_rule_drafts_immutable BEFORE UPDATE OR DELETE ON ntt_rule_drafts FOR EACH ROW EXECUTE FUNCTION platform_version_immutable();'''

TABLES['ntt_rule_tests'] = '''CREATE TABLE IF NOT EXISTS ntt_rule_tests (
 id UUID PRIMARY KEY, org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL,
 draft_id UUID NOT NULL, draft_revision INTEGER NOT NULL, report JSONB NOT NULL, inputs JSONB NOT NULL,
 created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(org_id,workspace_id,draft_id,draft_revision) REFERENCES ntt_rule_drafts(org_id,workspace_id,id,revision));
 ALTER TABLE ntt_rule_tests ADD COLUMN IF NOT EXISTS inputs JSONB NOT NULL DEFAULT '[]';
 CREATE INDEX IF NOT EXISTS ntt_rule_tests_draft ON ntt_rule_tests(org_id,workspace_id,draft_id,draft_revision,created_at DESC);
 DROP TRIGGER IF EXISTS ntt_rule_tests_immutable ON ntt_rule_tests;
 CREATE TRIGGER ntt_rule_tests_immutable BEFORE UPDATE OR DELETE ON ntt_rule_tests FOR EACH ROW EXECUTE FUNCTION platform_version_immutable();'''

from .context import TABLES as CONTEXT_TABLES
TABLES.update(CONTEXT_TABLES)
