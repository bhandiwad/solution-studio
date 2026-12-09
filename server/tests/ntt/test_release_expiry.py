"""Expiry is a release invariant, including network and transaction boundaries."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json

import pytest

from services.ntt import cpq, release
from services.platform import workspaces as w
from test_release_integrations import approved, cpq_contract, record, response


def clock(monkeypatch):
    current = {'at': datetime(2026, 10, 16, 10, 0, tzinfo=timezone.utc)}
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return current['at'] if tz else current['at'].replace(tzinfo=None)
    monkeypatch.setattr(release, 'datetime', Frozen)
    return current


def specification():
    return {'endpoint': 'https://cpq.example.test/quotes', 'credential': {'ref': 'test'}, 'contract': cpq_contract()}


@pytest.mark.parametrize('value', [None, 0, 366, True, '30', 30.0, 30.5])
def test_release_requires_explicit_validity_even_without_quote_stamp_rule(monkeypatch, value):
    deal, book = approved(monkeypatch)
    assert book['rules'] == []
    if value is None: deal['solution']['facts'].pop('quote_validity_days')
    else: deal['solution']['facts']['quote_validity_days'] = value
    with pytest.raises(ValueError, match='quote validity.*1 to 365'):
        release.prepare(deal, book)


def test_release_expiry_is_derived_from_authoritative_time_without_com008(monkeypatch):
    current = clock(monkeypatch); deal, book = approved(monkeypatch)
    deal['solution']['released_at'] = '2000-01-01T00:00:00+00:00'
    deal['solution']['valid_until'] = '2099-01-01T00:00:00+00:00'
    binding = release.approval_binding(deal['solution'], book)
    for review in deal['approvals'].values(): review.update(binding)
    snapshot = release.prepare(deal, book)
    assert snapshot['released_at'] == current['at'].isoformat()
    assert snapshot['valid_until'] == (current['at'] + timedelta(days=30)).isoformat()


@pytest.mark.parametrize('snapshot', [{}, {'valid_until': None}, {'valid_until': ''}, {'valid_until': 'bad'},
                                    {'valid_until': '2035-01-01'}, {'valid_until': 123}])
def test_old_release_missing_or_malformed_expiry_is_never_indefinite(snapshot):
    assert release.is_expired(snapshot, now=datetime(2026, 10, 16, tzinfo=timezone.utc))


def test_old_unstamped_release_never_calls_cpq(monkeypatch):
    released = record(monkeypatch); released['snapshot'].pop('valid_until')
    released['digest'] = release.signature(released['snapshot']); calls = []
    with pytest.raises(ValueError, match='expired'):
        cpq.deliver(released, 'old-key', specification(), lambda *args: calls.append(args))
    assert not calls


def test_old_reconciled_release_without_stamp_is_not_quote_ready_on_read(monkeypatch):
    from services.ntt import rule_store
    deal, book = approved(monkeypatch); snapshot = release.prepare(deal, book)
    snapshot.pop('valid_until')
    class Cursor:
        def execute(self, *args): pass
        def fetchone(self):
            return ('old-release', deal['revision'], release.signature(snapshot), datetime.now(timezone.utc),
                    'reconciled', {'quote_id': 'existing-external-quote'}, snapshot)
    monkeypatch.setattr(rule_store, 'current', lambda *args: book)
    result = release.summary(Cursor(), 'org', 'workspace', deal)
    assert result['status'] == 'expired' and not result['quote_ready']
    assert result['cpq']['quote_id'] == 'existing-external-quote'


@pytest.mark.parametrize('read_failure', [False, True])
def test_expiry_during_readback_retains_successful_write_ids(monkeypatch, read_failure):
    current = clock(monkeypatch); released = record(monkeypatch)
    expected = cpq.canonical_request(released, 'stable-expiry-key'); calls = []
    expiry = datetime.fromisoformat(released['snapshot']['valid_until'])
    def transport(spec, method, path, body=None):
        calls.append(method)
        if method == 'GET':
            current['at'] = expiry
            if read_failure: raise TimeoutError('Readback timed out')
        return response(expected)
    result = cpq.deliver(released, 'stable-expiry-key', specification(), transport)
    assert calls == ['POST', 'GET']
    assert result['status'] == 'failed' and result['expired'] and not result['quote_ready']
    assert result['quote_id'] == 'CPQ-123' and result['line_ids'] == {'vm-app': 'oracle-line-0'}
    assert 'release_expired' in result['mismatches']
    if read_failure: assert 'readback_unavailable' in result['mismatches']


def test_expiry_during_reconciliation_is_checked_again_before_ready_response(monkeypatch):
    current = clock(monkeypatch); released = record(monkeypatch)
    expected = cpq.canonical_request(released, 'stable-key'); original = cpq.reconcile; calls = []
    def reconcile(*args):
        result = original(*args); calls.append(result)
        if len(calls) == 2: current['at'] = datetime.fromisoformat(released['snapshot']['valid_until'])
        return result
    monkeypatch.setattr(cpq, 'reconcile', reconcile)
    result = cpq.deliver(released, 'stable-key', specification(), lambda *args: response(expected))
    assert len(calls) == 2 and calls[-1]['quote_ready']
    assert not result['quote_ready'] and result['expired'] and result['quote_id'] == 'CPQ-123'


def test_expiry_during_result_transaction_is_persisted_with_external_ids(monkeypatch):
    from services.ntt import service, rule_store
    current = clock(monkeypatch); deal, book = approved(monkeypatch)
    snapshot = release.prepare(deal, book)
    released = {'id': 'release-1', 'deal_id': deal['id'], 'revision': deal['revision'], 'snapshot': snapshot, 'digest': release.signature(snapshot)}
    stored = {}; transactions = []
    class Cursor:
        def execute(self, sql, args=None):
            self.sql = sql
            if sql.startswith('UPDATE ntt_cpq_outbox SET status=%s'):
                stored.update(status=args[0], result=json.loads(args[1]))
        def fetchone(self):
            if self.sql=="SELECT to_regclass('ntt_jobs')": return (None,)
            if self.sql.startswith('SELECT idempotency_key'): return ('stable-key', 'pending', {}, False)
            if self.sql.startswith('SELECT specification'): return (specification(),)
            if 'RETURNING release_id' in self.sql: return ('release-1',)
            raise AssertionError(self.sql)
    @contextmanager
    def transaction(*args):
        transactions.append(True)
        yield Cursor(), True
    monkeypatch.setattr(w, 'transaction', transaction)
    monkeypatch.setattr(service, 'workspace', lambda *args: 'workspace')
    monkeypatch.setattr(service, 'access', lambda *args: ('sales', True))
    monkeypatch.setattr(release, 'load', lambda *args: released)
    monkeypatch.setattr(rule_store, 'current', lambda *args: book)
    def load(*args):
        if len(transactions) == 2: current['at'] = datetime.fromisoformat(snapshot['valid_until'])
        return deal
    monkeypatch.setattr(service, 'load', load)
    result = {'status': 'reconciled', 'quote_ready': True, 'quote_id': 'external-quote', 'line_ids': {'vm-app': 'external-line'}, 'mismatches': []}
    monkeypatch.setattr(cpq, 'deliver', lambda *args: dict(result))
    events = []; monkeypatch.setattr(release, 'integration_event', lambda *args: events.append(args[-1]))
    final = cpq.dispatch('user', 'org', 'release-1', {'role': 'sales'})
    assert stored['status'] == 'failed' and stored['result']['expired'] and not stored['result']['quote_ready']
    assert stored['result']['line_ids'] == result['line_ids'] and events[0]['quote_id'] == 'external-quote'
    assert final['expired'] and not final['quote_ready']
