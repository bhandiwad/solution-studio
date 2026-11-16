"""Real scoped policies with isolated, explicitly provisioned fixture principals."""
import casbin
from services.platform import scoped_access, access_permissions
from utils.auth import enforcer


def create_access_tables(cur):
    cur.execute("CREATE TABLE platform_access_workspaces(org_id varchar(255),workspace_id uuid,application text,personal_building boolean DEFAULT false,PRIMARY KEY(org_id,workspace_id))")
    cur.execute("CREATE TABLE casbin_rule(id serial PRIMARY KEY,ptype text,v0 text,v1 text,v2 text,v3 text,v4 text,v5 text)")


def configure_access(monkeypatch, connection, administrators, members):
    engine = casbin.Enforcer(enforcer._model_path())
    engine.add_named_domain_matching_func('g', lambda actual, expected: actual == expected or expected == '*')
    for policy in scoped_access.scoped_policy_rows() + access_permissions.solution_policy_rows():
        engine.add_policy(*policy)
    for user, org in administrators:
        engine.add_grouping_policy(user, 'fabric_administrator', scoped_access.domain(org))
    for user, org, role in members:
        engine.add_grouping_policy(user, 'fabric_solution_' + role, access_permissions.application_domain(org, 'ntt'))

    def reload_grants():
        with connection.cursor() as cur:
            cur.execute("SELECT v0,v1,v2 FROM casbin_rule WHERE ptype='g'")
            for grant in cur.fetchall():
                engine.add_grouping_policy(*grant)

    monkeypatch.setattr(enforcer, 'get_enforcer', lambda: engine)
    monkeypatch.setattr(enforcer, 'reload_if_stale', lambda: None)
    monkeypatch.setattr(enforcer, 'increment_policy_version', reload_grants)
    return engine
