"""Non-interactive operations grants are separate from human business roles."""
from services.platform import workspaces as w

TABLES = {'ntt_worker_principals': '''CREATE TABLE IF NOT EXISTS ntt_worker_principals (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, user_id text NOT NULL,
 enabled boolean NOT NULL DEFAULT true, created_by text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,user_id),
 FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));'''}


def is_worker(user):
    # AgentFabric service-principal IDs use the reserved svc: namespace.
    return isinstance(user,str) and user.startswith('svc:')


def authorize(cur,user,org,wid):
    from . import service
    if not is_worker(user):
        # Explicit operator CLI execution remains available for recovery.
        role,admin=service.access(cur,user,org,wid)
        if admin or role=='architect':return
        raise w.Forbidden('Operations access is required.')
    cur.execute("SELECT to_regclass('ntt_worker_principals')")
    if not cur.fetchone()[0]:raise w.Forbidden('Provision the dedicated operations identity.')
    cur.execute('''SELECT 1 FROM ntt_worker_principals p
      JOIN platform_service_accounts s ON (s.org_id,s.workspace_id,s.user_id)=(p.org_id,p.workspace_id,p.user_id)
      JOIN platform_workspace_members m ON (m.org_id,m.workspace_id,m.user_id)=(p.org_id,p.workspace_id,p.user_id)
      WHERE p.org_id=%s AND p.workspace_id=%s AND p.user_id=%s AND p.enabled AND s.enabled AND m.enabled''',(org,wid,user))
    if not cur.fetchone():raise w.Forbidden('Operations identity is not enabled for this workspace.')
