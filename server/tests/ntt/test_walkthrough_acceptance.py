"""Opt-in, committed PostgreSQL acceptance: inventory -> reviewed release -> CPQ.

All pricing, calculators, checks, role transitions and release code are real.
Only platform authentication, database routing, Temporal transport and secret
storage are isolated test dependencies. No live tenant rows are changed.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, timedelta
import importlib.util
import json
import os
from pathlib import Path
import uuid

import psycopg2
from psycopg2 import sql
import pytest
from scoped_access_fixture import create_access_tables, configure_access

from services.platform import versions, workspaces as w
from services.platform.schema import TABLES
from services.ntt import service, rule_store, release, cpq, connectors
from services.ntt.builder import imported_rules
from services.ntt.design import SERVER_FIELDS
from services.ntt.review_tasks import owner


ROLES = ('sales', 'architect', 'product', 'delivery', 'finance', 'business_head', 'customer')
ORG = 'synthetic-walkthrough'
TABLE_NAMES = ('platform_versions', 'platform_workspaces', 'platform_workspace_members',
               'platform_workspace_events', 'platform_governance_policies', 'ntt_deals', 'ntt_events', 'ntt_members',
               'ntt_rulebooks', 'ntt_rule_drafts', 'ntt_rule_tests', 'ntt_connections',
               'ntt_releases', 'ntt_cpq_outbox', 'ntt_integration_events', 'ntt_review_personas', 'ntt_rfps', 'ntt_rfp_events', 'ntt_context_documents', 'ntt_context_versions', 'ntt_context_events')


def fixture_module(name):
    configured = os.environ.get('NTT_WALKTHROUGH_FIXTURES')
    directory = Path(configured) if configured else Path(__file__).resolve().parents[3] / 'scripts' / 'fixtures'
    path = directory / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def isolated_workspace(monkeypatch):
    """Real commits allow a separate CPQ connection to verify release ordering."""
    settings = {key: os.environ[value] for key, value in {
        'dbname': 'POSTGRES_DB', 'user': 'POSTGRES_USER', 'password': 'POSTGRES_PASSWORD',
        'host': 'POSTGRES_HOST', 'port': 'POSTGRES_PORT'}.items()}
    suffix = uuid.uuid4().hex[:12]
    schema, db_role = 'ntt_acceptance_' + suffix, 'ntt_acceptance_role_' + suffix
    admin = psycopg2.connect(**settings)
    admin.autocommit = True
    created = False
    try:
        with admin.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
            created = True
            cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            cur.execute('CREATE TABLE organizations(id VARCHAR(255) PRIMARY KEY)')
            cur.execute('INSERT INTO organizations VALUES(%s)', (ORG,))
            cur.execute('CREATE TABLE users(id TEXT PRIMARY KEY,org_id TEXT,name TEXT,email TEXT)')
            for role in ('admin', *ROLES):
                cur.execute('INSERT INTO users VALUES(%s,%s,%s,%s)',
                            ('fixture-' + role, ORG, 'Synthetic ' + role + ' reviewer', role + '@example.test'))
            for table in TABLE_NAMES:
                cur.execute(TABLES[table])
                cur.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY').format(sql.Identifier(table)))
                cur.execute(sql.SQL('ALTER TABLE {} FORCE ROW LEVEL SECURITY').format(sql.Identifier(table)))
                cur.execute(sql.SQL("CREATE POLICY tenant ON {} USING(org_id=current_setting('myapp.current_org_id',true)) WITH CHECK(org_id=current_setting('myapp.current_org_id',true))").format(sql.Identifier(table)))
            create_access_tables(cur)
            from services.ntt.data_model import install
            cur.execute('BEGIN')
            install(cur)
            cur.execute('COMMIT')
            cur.execute(sql.SQL('CREATE ROLE {} NOLOGIN NOSUPERUSER NOBYPASSRLS').format(sql.Identifier(db_role)))
            cur.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(sql.Identifier(schema), sql.Identifier(db_role)))
            cur.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(schema), sql.Identifier(db_role)))
            cur.execute(sql.SQL('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}').format(sql.Identifier(schema), sql.Identifier(db_role)))

        class Pool:
            @contextmanager
            def get_connection(self):
                conn = psycopg2.connect(**settings)
                try:
                    with conn.cursor() as cur:
                        cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
                        cur.execute(sql.SQL('SET ROLE {}').format(sql.Identifier(db_role)))
                    yield conn
                finally:
                    conn.close()

        def scope(cur, connection, user, **kwargs):
            cur.execute('SELECT org_id FROM users WHERE id=%s', (user,))
            row = cur.fetchone()
            org = row[0] if row else ''
            cur.execute("SELECT set_config('myapp.current_org_id',%s,true)", (org,))
            return org

        monkeypatch.setattr(versions, 'db_pool', Pool())
        monkeypatch.setattr(versions, 'set_rls_context', scope)
        monkeypatch.setattr(w, 'enforce_with_reload',
                            lambda user, org, resource, action: org == ORG and user.startswith('fixture-') and (action == 'read' or user == 'fixture-admin'))
        configure_access(monkeypatch, admin, [('fixture-admin', ORG)],
                         [('fixture-' + role, ORG, 'reader' if role == 'customer' else 'operator') for role in ROLES])
        # The external Temporal worker cannot access the isolated schema. Review
        # transitions remain real and the report retains dispatch_pending.
        from services.ntt import workflow
        def isolated_temporal(*args, **kwargs):
            raise RuntimeError('Temporal worker excluded from isolated backend acceptance')
        monkeypatch.setattr(workflow, 'dispatch', isolated_temporal)
        wid = service.bootstrap('fixture-admin', ORG)['workspace_id']
        with w.transaction('fixture-admin', ORG, manage=True) as (cur, _):
            for role in ROLES:
                cur.execute('INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES(%s,%s,%s,true)', (ORG, wid, 'fixture-' + role))
                cur.execute('INSERT INTO ntt_members(org_id,workspace_id,user_id,role) VALUES(%s,%s,%s,%s)', (ORG, wid, 'fixture-' + role, role))
            baseline = imported_rules()
            policies = deepcopy(baseline)
            for rule in policies:
                rule.update(owner='Synthetic ' + owner(rule) + ' policy reviewer',
                            review_due=(date.today() + timedelta(days=30)).isoformat(),
                            review_note='Synthetic validation policy review only; no live NTT or vendor contract approval is asserted.')
            assert all(old['definition'] == new['definition'] for old, new in zip(baseline, policies))
            book = rule_store.publish(cur, ORG, wid, 'fixture-admin', 'architect', policies,
                                      'Isolated synthetic policy ownership; all imported definitions retained.')
        yield {'workspace_id': wid, 'schema': schema, 'book': book}
    finally:
        admin.rollback()
        with admin.cursor() as cur:
            cur.execute('ROLLBACK')
            cur.execute('RESET ROLE')
            if created and os.environ.get('NTT_KEEP_ACCEPTANCE_SCHEMA')=='1':
                # Only used against a disposable database for pg_dump/restore qualification.
                print('Preserved isolated acceptance schema:',schema)
            elif created:
                cur.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))
                cur.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(db_role)))
        admin.close()


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST') != '1', reason='Full isolated walkthrough is opt-in')
@pytest.mark.parametrize('operating_mode',['planning','production'])
def test_clean_rvtools_through_real_release_and_durable_cpq(isolated_workspace, monkeypatch, tmp_path,operating_mode):
    if operating_mode=='production':
        from services.ntt.catalog import DPC_BY_ID
        from services.ntt.dpc import PRICEBOOK
        rates=[]
        for item in DPC_BY_ID.values():
            if item.get('price') is None:continue
            basis='one_time' if item['one_time'] else 'annual' if item.get('annual_price') is not None else 'monthly'
            price=item.get('annual_price',item['price']) if basis=='annual' else item['price']
            rates.append({'id':item['id'],'sku':item['sku'],'unit':item['unit'],'basis':basis,'price':round(price,2),'floor':round(price*.85,2),'cost':round(price*.6,2)})
        approved=tmp_path/'synthetic-approved-rates.json'
        approved.write_text(json.dumps({'base_pricebook':PRICEBOOK,'version':'isolated-production-contract','currency':'USD',
            'approval':{'actor':'fixture-finance','reference':'Synthetic test contract only; not NTT commercial data','valid_from':date.today().isoformat(),'valid_until':(date.today()+timedelta(days=30)).isoformat()},'rates':rates}))
        # Replace the walkthrough persona with an individually provisioned role.
        with w.transaction('fixture-admin',ORG,manage=True) as (cur,_):
            cur.execute("UPDATE ntt_members SET role='architect' WHERE org_id=%s AND user_id='fixture-admin'",(ORG,))
        monkeypatch.setenv('NTT_APPROVED_PRICEBOOK_FILE',str(approved))
        monkeypatch.setenv('NTT_OPERATING_MODE','production')
        monkeypatch.setenv('NTT_LAUNCH_SCOPE','assessment,quoting')
    workload = fixture_module('ntt_walkthrough_workloads')
    infrastructure = fixture_module('ntt_walkthrough_infrastructure')
    commercial = fixture_module('ntt_walkthrough_commercial')
    simulator_module = fixture_module('ntt_cpq_simulator')
    artifact_dir = Path(os.environ.get('NTT_WALKTHROUGH_ARTIFACTS', str(tmp_path / 'acceptance')))
    artifact_dir.mkdir(parents=True, exist_ok=True)
    report = {'mode': 'isolated_backend_acceptance', 'synthetic': True, 'status': 'running',
              'browser_verified': False, 'oracle_connected': False, 'temporal_worker_verified': False,
              'policy_definition_count': len(isolated_workspace['book']['rules']), 'checkpoints': [],
              'evidence': [], 'approvals': [], 'quote_ready': False}
    deal = None

    def persist():
        (artifact_dir / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
        if deal:
            (artifact_dir / 'deal.json').write_text(json.dumps(deal, indent=2, ensure_ascii=False))

    def checkpoint(stage):
        with w.transaction('fixture-sales', ORG) as (cur, _):
            cur.execute('SELECT solution FROM ntt_design_revisions WHERE org_id=%s AND workspace_id=%s AND deal_id=%s AND revision=%s',
                        (ORG, isolated_workspace['workspace_id'], deal['id'], deal['revision']))
            assert cur.fetchone()[0] == deal['solution']
        report['checkpoints'].append({'stage': stage, 'revision': deal['revision'], 'status': deal['status'],
            'workloads': len(deal['solution'].get('workloads', [])), 'nodes': len(deal['solution']['nodes']),
            'monthly': deal['pricing']['monthly'], 'setup': deal['pricing']['setup'],
            'pricing_complete': deal['pricing']['complete'], 'currency': deal['pricing']['currency'],
            'blocking': [task for task in deal['review_work']['items'] if task['blocking'] and task['status'] == 'open']})
        persist()

    def mutate(role, action, **fields):
        nonlocal deal
        deal = service.mutate('fixture-' + role, ORG, deal['id'],
                              {'role': role, 'action': action, 'revision': deal['revision'], **fields})
        return deal

    try:
        path = Path(os.environ.get('NTT_WALKTHROUGH_WORKBOOK', str(workload.WORKBOOK)))
        parsed = workload.parse_workbook(path)
        report['source_sha256'] = parsed['source_sha256']
        report['source_summary'] = parsed['summary']
        deal = service.create('fixture-sales', ORG, {'role': 'sales', 'customer_id': 'acme',
            'name': 'Synthetic clean-24 acceptance', 'mode': 'dedicated',
            'brief': 'Rehost the imported 24 RHEL 9 VMs in Mumbai on NTT-managed dedicated OpenShift Virtualization, daily backup, no DR.',
            'entry_intent': 'migration', 'migration_target': 'ntt_dpc', 'request_id': str(uuid.uuid4())})
        checkpoint('created')
        with pytest.raises(w.Forbidden):
            service.mutate('fixture-sales', ORG, deal['id'], {'role': 'finance', 'revision': deal['revision'], 'action': 'approve', 'note': 'Role impersonation must fail.'})
        preview = service.intake_preview('fixture-sales', ORG, deal['id'], path.read_bytes(), path.name,
                                         'sales', 'openshift_virtualization', deal['revision'])
        mutate('sales', 'intake_apply', intake_id=preview['intake_id'])
        checkpoint('intake_applied')
        source = deepcopy(deal['solution']['migration']['source_estate'])
        assessment = service.migration_preview('fixture-sales', ORG, deal['id'],
            {'role': 'sales', 'revision': deal['revision'], 'options': workload.assessment_options()})
        mutate('sales', 'migration_apply', assessment_id=assessment['assessment_id'])
        checkpoint('migration_applied')
        mutate('architect', 'architecture', target='openshift_virtualization', live_migration=True, rwx=True)
        for helper in (workload, commercial, infrastructure):
            proposed = helper.enrich(deal['solution'])
            # Submit only editable proposal content. The normal save compiler
            # regenerates derived data; source inventory cannot be client-written.
            for key in SERVER_FIELDS:
                if key in deal['solution']: proposed[key] = deepcopy(deal['solution'][key])
                else: proposed.pop(key, None)
            mutate('architect', 'save', solution=proposed)
            assert deal['solution']['migration']['source_estate'] == source
            checkpoint('saved_' + helper.__name__)

        # Confirm the exact previewed planning defaults before evidence binding.
        plan = deal['review_plan']
        if plan['assumptions']:
            from services.ntt.conversation import apply_proposal
            proposed = apply_proposal(deal['solution'], plan['proposal'])
            for key in SERVER_FIELDS:
                if key in deal['solution']: proposed[key] = deepcopy(deal['solution'][key])
                else: proposed.pop(key, None)
            report['confirmed_planning_assumptions'] = plan['assumptions']
            mutate('architect', 'save', solution=proposed)

        refs = 'Synthetic clean24 scoped review; validation fixture only, not NTT or vendor certification.'
        facts = deal['solution']['facts']
        attestations = [
            ('recovery_objectives', {'rpo_minutes': facts['rpo_minutes'], 'rto_minutes': facts['rto_minutes'], 'source': refs + ' Backup-only recovery objectives.'}, 'architect'),
            ('owner', {'service_owner': 'Synthetic NTT operations owner', 'source': refs + ' Agreed platform/guest RACI.'}, 'architect'),
            ('guest_support', {'certified_guest_source': refs + ' RHEL 9 guest support scope.'}, 'delivery'),
            ('backup_support', {'platform_version': 'OpenShift 4.18', 'backup_support_source': refs + ' Rubrik backup support scope.'}, 'delivery'),
            ('entitlement', {'edition': 'OpenShift Virtualization Engine', 'contract_reference': refs + ' Target OVE subscription scope.'}, 'product'),
        ]
        for kind, fields, role in attestations:
            mutate(role, 'platform_attest', kind=kind, fields=fields)
        checkpoint('platform_evidence')

        # A scoped review can resolve only declared human obligations. Missing
        # facts, failed math, catalogue prices and applicability are never waived.
        for _ in range(len(deal['rule_results']) + 1):
            eligible = [row for row in deal['rule_results']
                if row.get('gate_status', row['status']) == 'unknown'
                and row.get('applicability', {}).get('status') == 'applicable'
                and (row.get('review_ready') or row.get('automation', {}).get('mode') in ('manual', 'reference', 'customer_confirmation')
                     or row['status'] == 'satisfied' and row['kind'] in service.ENGINEERING)
                and not any(issue.get('kind') == 'policy' for issue in row.get('assurance', {}).get('issues', []))]
            if not eligible: break
            row = eligible[0]
            obligations = row.get('reviewable_missing', [])
            note = ('Synthetic clean24 evidence ' + row['id'] + ': ' + '; '.join(obligations) + '. '
                    'Test-only external review declaration for this exact fixture; not a real NTT contract or vendor certificate.')[:1000]
            previous = deal['revision']
            mutate(owner(row), 'attest', rule_id=row['id'], evidence_status='satisfied',
                   valid_until=(date.today() + timedelta(days=30)).isoformat(), note=note)
            report['evidence'].append({'rule_id': row['id'], 'role': owner(row), 'actor': 'fixture-' + owner(row),
                                       'obligations': obligations, 'before_revision': previous, 'revision': deal['revision'], 'note': note})
        else:
            raise AssertionError('Evidence did not converge; stale or unresolved obligations must be investigated.')
        checkpoint('scoped_rule_evidence')
        unresolved = [task for task in deal['review_work']['items'] if task['blocking'] and task['status'] == 'open']
        assert not unresolved, 'Real validation remains blocked; see ' + str(artifact_dir / 'report.json')
        assert deal['pricing']['complete'], 'Unpriced lines cannot be released.'

        mutate('sales', 'submit', review_token=deal['review_plan']['token'], confirm_defaults=True)
        checkpoint('submitted')
        submitted_revision=deal['revision'];dispatched=[]
        from services.ntt import worker,workflow
        monkeypatch.setattr(workflow,'dispatch',lambda user,org,ident,revision:dispatched.append((ident,revision)))
        for role in tuple(deal['pending']):
            assert role in ('architect', 'product', 'delivery', 'finance'), 'No exception approval path is permitted.'
            mutate(role, 'approve', note='Independent synthetic ' + role + ' review of the exact fixture, calculated scope and disclosed assumptions.')
            report['approvals'].append({'role': role, 'actor': 'fixture-' + role, 'revision': deal['revision']})
            if len(report['approvals'])==1:
                assert worker.run_once('fixture-architect',ORG,heartbeat=False)
                assert dispatched==[(deal['id'],submitted_revision)], 'A partial approval must not cancel durable workflow dispatch.'
        assert deal['status'] == 'approved'
        with w.transaction('fixture-sales',ORG) as (cur,_):
            cur.execute('SELECT count(*) FROM ntt_review_decisions WHERE deal_id=%s',(deal['id'],))
            assert cur.fetchone()[0]==len(report['approvals']), 'Copied approvals must not duplicate decision history.'
        checkpoint('approved')

        # Real service release commits first. With no connector it must remain
        # unready, proving an exported/approved estimate is not a CPQ quote.
        deal = service.release_deal('fixture-sales', ORG, deal['id'], {'role': 'sales', 'revision': deal['revision']})
        assert deal['release_state']['status'] == 'not_configured'
        assert deal['release_state']['quote_ready'] is False
        release_id = deal['release_state']['id']
        checkpoint('released_cpq_unconfigured')

        class LocalSecrets:
            def store_secret(self, key, value):
                assert value == 'synthetic-local-transport-no-external-credential'
                (artifact_dir / (key + '.fixture')).write_text(value)
                return 'synthetic-local-fixture:' + key
        import utils.secrets
        monkeypatch.setattr(utils.secrets, 'get_secrets_backend', lambda: LocalSecrets())
        connectors.manage('fixture-admin', ORG, simulator_module.connection_payload())
        simulator = simulator_module.SQLiteCPQSimulator(artifact_dir / 'cpq.sqlite3')
        calls = [];destinations=[]
        def transport(spec, method, path, body=None):
            # This separate database connection can observe the release only
            # after the actual service transaction has committed.
            with w.transaction('fixture-sales', ORG) as (cur, _):
                record = release.load(cur, ORG, isolated_workspace['workspace_id'], release_id)
                assert record['revision'] == deal['revision']
                cur.execute('SELECT status FROM ntt_cpq_outbox WHERE release_id=%s', (release_id,))
                assert cur.fetchone()[0] == 'processing'
            calls.append(method)
            destinations.append(spec['endpoint'])
            response=simulator(spec, method, path, body)
            if operating_mode=='planning' and calls==['POST']:
                # A connector edit after an uncertain write must not redirect retry.
                with w.transaction('fixture-sales',ORG) as (cur,_):
                    cur.execute("INSERT INTO ntt_connections(org_id,workspace_id,kind,revision,specification,created_by) SELECT org_id,workspace_id,kind,revision+1,jsonb_set(specification,'{endpoint}',to_jsonb('https://changed-cpq.example.test/quotes'::text)),created_by FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind='oracle_cpq' ORDER BY revision DESC LIMIT 1",(ORG,isolated_workspace['workspace_id']))
                raise ConnectionError('Synthetic lost acknowledgement after committed CPQ write')
            return response
        from services.ntt import worker,jobs
        monkeypatch.setattr(cpq,'_transport',transport)
        # Route this worker to the committed CPQ operation, leaving Temporal jobs
        # visible but out of the isolated transport test.
        with w.transaction('fixture-sales',ORG) as (cur,_):
            cur.execute("UPDATE ntt_jobs SET available_at=clock_timestamp()+interval '1 day' WHERE org_id=%s AND kind<>'cpq_delivery'",(ORG,))
        assert worker.run_once('fixture-architect',ORG,heartbeat=False)
        if operating_mode=='planning':
            with w.transaction('fixture-sales',ORG) as (cur,_):
                cur.execute("SELECT status FROM ntt_jobs WHERE kind='cpq_delivery'");assert cur.fetchone()[0]=='retry'
                cur.execute("UPDATE ntt_jobs SET available_at=clock_timestamp() WHERE kind='cpq_delivery'")
            # A fresh worker iteration recovers the uncertain write with the same key.
            assert worker.run_once('fixture-architect',ORG,heartbeat=False)
        with w.transaction('fixture-sales',ORG) as (cur,_):
            cur.execute('SELECT result FROM ntt_cpq_outbox WHERE release_id=%s',(release_id,));result=cur.fetchone()[0]
        assert result['status'] == 'reconciled' and result['quote_ready'] is True
        expected_calls=['POST','POST','GET'] if operating_mode=='planning' else ['POST','GET']
        assert calls == expected_calls
        assert len(set(destinations))==1, "CPQ retries must retain the original destination."
        assert cpq.dispatch('fixture-sales', ORG, release_id, {'role': 'sales'}, transport=transport) == result
        assert calls == expected_calls, 'An already reconciled release must not duplicate CPQ writes.'
        persisted = simulator_module.SQLiteCPQSimulator(artifact_dir / 'cpq.sqlite3').inventory()
        assert len(persisted['quotes']) == 1
        assert len(persisted['quotes'][0]['line_ids']) == len(deal['pricing']['lines'])
        deal = service.detail('fixture-sales', ORG, deal['id'], 'sales')
        assert deal['release_state']['quote_ready'] is True
        assert deal['solution']['migration']['source_estate'] == source
        assert all(row['actor'] != 'fixture-sales' for row in deal['approvals'].values())
        checkpoint('cpq_reconciled')
        report.update(status='passed', quote_ready=True, release=deal['release_state'], cpq=result,
                      simulator=persisted, source_inventory_preserved=True,
                      note='Backend acceptance passed in an isolated tenant/schema with synthetic test evidence and local CPQ transport. This does not establish a real Oracle integration or browser walkthrough.')
        with w.transaction('fixture-sales', ORG) as (cur, _):
            from services.ntt.readiness import integrity
            assert all(c['status']=='pass' for c in integrity(cur,ORG,isolated_workspace['workspace_id']))
            cur.execute('SELECT count(*) FROM ntt_quote_lines WHERE release_id=%s',(release_id,));assert cur.fetchone()[0]==len(deal['pricing']['lines'])
            cur.execute("SELECT status FROM ntt_jobs WHERE kind='cpq_delivery' AND payload->>'release_id'=%s",(release_id,));assert cur.fetchone()[0]=='succeeded'
            cur.execute('SELECT revision,actor,role,action,detail,created_at FROM ntt_events WHERE deal_id=%s ORDER BY created_at', (deal['id'],))
            audit = [{'revision': row[0], 'actor': row[1], 'role': row[2], 'action': row[3], 'detail': row[4], 'at': row[5].isoformat()} for row in cur.fetchall()]
            cur.execute('SELECT snapshot FROM ntt_releases WHERE id=%s', (release_id,))
            (artifact_dir / 'release.json').write_text(json.dumps(cur.fetchone()[0], indent=2, ensure_ascii=False))
        (artifact_dir / 'audit.json').write_text(json.dumps(audit, indent=2, ensure_ascii=False))
    except Exception as exc:
        report.update(status='blocked', error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        persist()
