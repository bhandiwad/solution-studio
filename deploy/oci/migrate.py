"""Explicit fresh-install preparation before the host's fail-closed release migration."""
import os
from pathlib import Path
import runpy
import sys
import psycopg2

os.environ['DB_SCHEMA_MODE'] = 'auto'
from utils.db.db_utils import initialize_tables, DB_PARAMS
initialize_tables()
with psycopg2.connect(**DB_PARAMS) as connection:
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(42)')
        for name in ('001_scoped_definition_access.sql', '002_service_principals.sql'):
            cursor.execute((Path('/app/services/platform/migrations') / name).read_text())
sys.argv = ['migrate', '--runtime-password-file', '/secrets/database-runtime-password']
runpy.run_module('utils.db.migrate', run_name='__main__')
