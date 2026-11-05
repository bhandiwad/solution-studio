"""Durable, explicitly synthetic CPQ transport for the validation harness only.

Pass this transport to services.ntt.cpq.dispatch after the normal release commit.
No production adapter is replaced, no Oracle endpoint is contacted, and the UI
connector remains an ordinary unconnected HTTPS integration without this fixture.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

VERSION = 'synthetic-cpq-fixture-2026-10-16-v1'
ENDPOINT = 'https://synthetic-cpq.invalid/quotes'


def contract():
    from services.ntt import cpq
    return {
        'kind': 'oracle_cpq_v1', 'version': VERSION,
        'confirmed_by': 'synthetic-validation-harness', 'confirmed_at': '2026-10-16',
        'supports_idempotency': True, 'read_path': '/quotes/{quote_id}',
        'pricing_precision': deepcopy(cpq.PRICING_PRECISION),
        'request_fields': {key: key for key in cpq.REQUEST_FIELDS},
        'response_fields': {key: key for key in cpq.RESPONSE_FIELDS},
        'line_fields': {key: key for key in cpq.LINE_FIELDS},
        'response_line_fields': {key: key for key in (*cpq.LINE_FIELDS, 'line_id')},
    }


def connection_payload(revision=0, role='architect'):
    """Save through connectors.manage so admin identity/confirmation is real."""
    return {'kind': 'oracle_cpq', 'revision': revision, 'role': role, 'endpoint': ENDPOINT,
            'owner': 'Synthetic local CPQ validation fixture',
            'mapping_notes': 'Synthetic SQLite fixture transport. Not connected to Oracle CPQ. Only the validation harness supplies the local transport; UI remote sends are not connected.',
            'token': 'synthetic-local-transport-no-external-credential',
            'contract': contract(), 'confirm_contract': True}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class SQLiteCPQSimulator:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._database() as database:
            database.execute('''CREATE TABLE IF NOT EXISTS synthetic_cpq_quotes (
                idempotency_key TEXT PRIMARY KEY, quote_id TEXT NOT NULL UNIQUE,
                release_id TEXT NOT NULL, release_digest TEXT NOT NULL,
                request_json TEXT NOT NULL, response_json TEXT NOT NULL,
                simulator_version TEXT NOT NULL, created_at TEXT NOT NULL)''')

    def _database(self):
        return sqlite3.connect(str(self.path), timeout=15)

    def __call__(self, specification, method, path, body=None):
        configured = specification.get('contract', {})
        if specification.get('endpoint') != ENDPOINT or configured.get('version') != VERSION:
            raise ValueError('The local transport accepts only the explicitly synthetic CPQ fixture contract.')
        if method == 'POST' and path == '/quotes':
            return self._create(configured, body)
        if method == 'GET' and path.startswith('/quotes/'):
            ident = path[len('/quotes/'):]
            with self._database() as database:
                row = database.execute('SELECT response_json FROM synthetic_cpq_quotes WHERE quote_id=?', (ident,)).fetchone()
            if row is None: raise ValueError('Synthetic CPQ quote not found.')
            return json.loads(row[0])
        raise ValueError('Unsupported synthetic CPQ transport request.')

    def _create(self, configured, body):
        from services.ntt.cpq import REQUEST_FIELDS, LINE_FIELDS
        if not isinstance(body, dict) or set(body) != set(configured['request_fields'].values()):
            raise ValueError('Synthetic CPQ request does not match the saved field mapping.')
        request = {key: body[configured['request_fields'][key]] for key in REQUEST_FIELDS}
        if not isinstance(request['lines'], list) or not request['lines']:
            raise ValueError('Synthetic CPQ requires released quote lines.')
        request['lines'] = [{key: row[configured['line_fields'][key]] for key in LINE_FIELDS} for row in request['lines']]
        key = request['idempotency_key']
        if not isinstance(key, str) or not key or len(key) > 300:
            raise ValueError('A bounded idempotency key is required.')
        payload = canonical(request)
        quote_id = 'SIM-NTT-' + hashlib.sha256(key.encode()).hexdigest()[:16].upper()
        response = {'quote_id': quote_id, 'version': '1', **deepcopy(request)}
        response['lines'] = [{**row, 'line_id': 'SIM-LINE-' + hashlib.sha256((key + ':' + row['external_line_id']).encode()).hexdigest()[:16].upper()}
                             for row in request['lines']]
        external = {configured['response_fields'][field]: value for field, value in response.items() if field != 'lines'}
        external[configured['response_fields']['lines']] = [
            {configured['response_line_fields'][field]: value for field, value in row.items()} for row in response['lines']]
        with self._database() as database:
            database.execute('BEGIN IMMEDIATE')
            existing = database.execute('SELECT request_json,response_json FROM synthetic_cpq_quotes WHERE idempotency_key=?', (key,)).fetchone()
            if existing:
                if existing[0] != payload:
                    raise ValueError('The idempotency key already belongs to a different immutable released quote.')
                return json.loads(existing[1])
            database.execute('INSERT INTO synthetic_cpq_quotes VALUES(?,?,?,?,?,?,?,?)',
                             (key, quote_id, request['release_id'], request['release_digest'], payload,
                              canonical(external), VERSION, datetime.now(timezone.utc).isoformat()))
        return external

    def inventory(self):
        """No credentials are persisted; report durable quote/line identities."""
        with self._database() as database:
            rows = database.execute('SELECT quote_id,release_id,release_digest,response_json,created_at FROM synthetic_cpq_quotes ORDER BY created_at').fetchall()
        return {'mode': 'synthetic_local_fixture', 'version': VERSION, 'database': str(self.path),
                'quotes': [{'quote_id': row[0], 'release_id': row[1], 'release_digest': row[2],
                            'line_ids': [line['line_id'] for line in json.loads(row[3])['lines']], 'created_at': row[4]}
                           for row in rows]}
