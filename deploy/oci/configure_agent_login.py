"""Maintenance-only provisioning of a separate, restricted agent-ledger login."""
import logging
import os
from pathlib import Path
from psycopg2 import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
import psycopg2
from pandita_harness.agent.storage import migrate, check_role

logging.disable(logging.CRITICAL)
password_file = Path('/secrets/agent-runtime-password')
if password_file.stat().st_mode & 0o077:
    raise RuntimeError('Agent password file must be private.')
password = password_file.read_text().strip()
if len(password) < 24:
    raise RuntimeError('A generated agent password is required.')
params = {key: os.environ[value] for key, value in {
    'host': 'POSTGRES_HOST', 'port': 'POSTGRES_PORT', 'dbname': 'POSTGRES_DB',
    'user': 'POSTGRES_USER', 'password': 'POSTGRES_PASSWORD'}.items()}
url = URL.create('postgresql+psycopg2', username=params['user'], password=params['password'],
                 host=params['host'], port=int(params['port']), database=params['dbname'])
engine = create_engine(url, hide_parameters=True)
migrate(engine)
with psycopg2.connect(**params) as conn:
    with conn.cursor() as cur:
        cur.execute("DO $$ BEGIN IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='ntt_agent_runtime') THEN CREATE ROLE ntt_agent_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS; END IF; END $$")
        cur.execute("SELECT rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication FROM pg_roles WHERE rolname='ntt_agent_runtime'")
        if cur.fetchone()[0]:
            raise RuntimeError('Existing agent role is privileged; refusing to repurpose it.')
        cur.execute('ALTER ROLE ntt_agent_runtime LOGIN PASSWORD %s', (password,))
        cur.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO ntt_agent_runtime').format(sql.Identifier(params['dbname'])))
        cur.execute('GRANT USAGE ON SCHEMA agent TO ntt_agent_runtime')
        cur.execute('GRANT SELECT ON agent.schema_version,agent.workspace_policies TO ntt_agent_runtime')
        cur.execute('GRANT SELECT,INSERT,UPDATE ON agent.sessions TO ntt_agent_runtime')
        cur.execute('GRANT SELECT,INSERT ON agent.events,agent.commands TO ntt_agent_runtime')
        cur.execute("SELECT pg_has_role('agentfabric_runtime','ntt_agent_runtime','MEMBER')")
        if cur.fetchone()[0]:
            raise RuntimeError('Application runtime must not inherit the agent-ledger role.')
engine.dispose()
restricted = create_engine(url.set(username='ntt_agent_runtime', password=password), hide_parameters=True)
check_role(restricted)
restricted.dispose()
print('Separate agent-ledger login verified.')
