"""Post-release Oracle CPQ delivery with durable retries and exact readback."""
from decimal import Decimal, InvalidOperation
import json
import re
import uuid
from urllib.parse import quote, urlsplit

from services.platform import workspaces as w, versions
from . import release

REQUEST_FIELDS = ('idempotency_key', 'release_id', 'release_digest', 'customer_id', 'pricebook',
                  'currency', 'term_months', 'monthly_total', 'setup_total', 'tax_basis', 'tax_rate_percent', 'monthly_tax', 'setup_tax', 'lines')
RESPONSE_FIELDS = ('quote_id', 'version', 'idempotency_key', 'release_id', 'release_digest', 'customer_id',
                   'pricebook', 'currency', 'term_months', 'monthly_total', 'setup_total',
                   'tax_basis', 'tax_rate_percent', 'monthly_tax', 'setup_tax', 'lines')
LINE_FIELDS = ('external_line_id', 'sku', 'quantity', 'unit', 'unit_price', 'total', 'one_time', 'commitment_months')
PRICING_PRECISION = {'unit_price_decimals': 2, 'line_total_decimals': 2,
                     'rounding': 'half_up', 'line_total_authoritative': True}


class NotConfigured(ValueError):
    pass


def money(value):
    if isinstance(value, bool):
        raise ValueError('A finite decimal amount is required.')
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or result != result.quantize(Decimal('.01')):
            raise ValueError('Nonnegative amounts with at most two decimals are required.')
        return format(result.quantize(Decimal('.01')), 'f')
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError('A finite decimal amount with at most two decimals is required.') from None


def canonical_request(record, key):
    snapshot = record['snapshot']
    if record['digest'] != release.signature(snapshot):
        raise w.Conflict('Release integrity verification failed.')
    p = snapshot['pricing']
    if p.get('complete') is not True or not p.get('lines'):
        raise w.Conflict('An unpriced design cannot be sent to CPQ.')
    lines = []
    for row in p['lines']:
        line = {'external_line_id': row['node'], 'sku': row['sku'], 'quantity': row['quantity'],
                'unit': row['unit'], 'unit_price': money(row['unit_price']), 'total': money(row['total']),
                'one_time': row['one_time'], 'commitment_months': row.get('commitment_months', 0)}
        if type(line['quantity']) is not int or line['quantity'] <= 0 or type(line['one_time']) is not bool:
            raise ValueError('Released line quantities and billing terms are invalid.')
        # The pricing engine rounds the displayed unit rate and extended total
        # separately. Annual subscriptions divided by twelve need not multiply
        # back from the displayed rate; the released line total is authoritative.
        difference = abs(Decimal(line['unit_price']) * line['quantity'] - Decimal(line['total']))
        tolerance = Decimal('.005') * (line['quantity'] + 1)
        if difference >= tolerance:
            raise ValueError('Released line total is inconsistent with its rounded unit price.')
        lines.append(line)
    if len({row['external_line_id'] for row in lines}) != len(lines):
        raise ValueError('Released line identities must be unique.')
    for one_time, field in ((False, 'monthly'), (True, 'setup')):
        total = sum((Decimal(row['total']) for row in lines if row['one_time'] is one_time), Decimal(0))
        if total != Decimal(money(p[field])):
            raise ValueError('Released ' + field + ' total differs from its line totals.')
    tax = snapshot['tax_summary']
    return {'idempotency_key': key, 'release_id': record['id'], 'release_digest': record['digest'],
            'customer_id': snapshot['customer_id'], 'pricebook': p['pricebook'], 'currency': p['currency'],
            'term_months': snapshot['solution']['term'], 'monthly_total': money(p['monthly']),
            'setup_total': money(p['setup']), 'tax_basis': 'exclusive', 'tax_rate_percent': money(tax['gst_percent']),
            'monthly_tax': money(tax['monthly']['gst']), 'setup_tax': money(tax['setup']['gst']),
            'lines': sorted(lines, key=lambda row: row['external_line_id'])}


def validate_contract(raw):
    if not isinstance(raw, dict) or raw.get('kind') != 'oracle_cpq_v1' or not raw.get('confirmed_by') or not raw.get('confirmed_at') or not raw.get('version'):
        raise NotConfigured('NTT must confirm the Oracle CPQ field mapping and idempotency contract.')
    if raw.get('supports_idempotency') is not True:
        raise NotConfigured('The Oracle CPQ endpoint must guarantee idempotency for the mapped key.')
    precision = raw.get('pricing_precision')
    if (not isinstance(precision, dict) or precision != PRICING_PRECISION
            or precision.get('line_total_authoritative') is not True):
        raise NotConfigured('Confirm the Oracle CPQ precision policy: two-decimal unit prices and line totals, half-up rounding, and authoritative released line totals.')
    for name, fields in (('request_fields', REQUEST_FIELDS), ('response_fields', RESPONSE_FIELDS),
                         ('line_fields', LINE_FIELDS), ('response_line_fields', (*LINE_FIELDS, 'line_id'))):
        mapping = raw.get(name)
        if not isinstance(mapping, dict) or set(mapping) != set(fields):
            raise ValueError('Complete, distinct Oracle CPQ field mappings are required: ' + name)
        if any(not isinstance(v, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,99}', v) for v in mapping.values()):
            raise ValueError('CPQ field mappings must be simple field names.')
        if len(set(mapping.values())) != len(mapping):
            raise ValueError('CPQ field mappings must be distinct.')
    path = raw.get('read_path')
    if not isinstance(path, str) or not path.startswith('/') or path.startswith('//') or path.count('{quote_id}') != 1 or any(ord(c) < 33 or ord(c) > 126 for c in path) or '?' in path or '#' in path:
        raise ValueError('Configure a same-host read path containing one {quote_id} placeholder.')
    if re.search(r'[{}]', path.replace('{quote_id}', '')):
        raise ValueError('Unsupported CPQ read path placeholder.')
    return raw


def _map_request(request, contract):
    body = {contract['request_fields'][key]: value for key, value in request.items() if key != 'lines'}
    body[contract['request_fields']['lines']] = [
        {contract['line_fields'][key]: value for key, value in row.items()} for row in request['lines']]
    return body


def _map_response(response, contract):
    if not isinstance(response, dict):
        raise ValueError('CPQ returned an invalid quote object.')
    try:
        result = {key: response[field] for key, field in contract['response_fields'].items()}
        if not isinstance(result['lines'], list) or len(result['lines']) > 300:
            raise ValueError('CPQ returned an invalid line collection.')
        result['lines'] = [{key: row[field] for key, field in contract['response_line_fields'].items()} for row in result['lines']]
        return result
    except (KeyError, TypeError):
        raise ValueError('The CPQ response does not match the confirmed field mapping.') from None


def reconcile(expected, actual):
    """A CPQ quote is usable only if every released commercial field agrees."""
    problems = []
    if not isinstance(actual, dict):
        raise ValueError('CPQ returned an invalid quote object.')
    for field in ('quote_id', 'version'):
        if not isinstance(actual.get(field), str) or not 1 <= len(actual[field]) <= 200:
            problems.append('missing_' + field)
    for field in ('idempotency_key', 'release_id', 'release_digest', 'customer_id', 'pricebook', 'currency', 'tax_basis'):
        if actual.get(field) != expected[field]:
            problems.append(field)
    if type(actual.get('term_months')) is not int or actual['term_months'] != expected['term_months']:
        problems.append('term_months')
    for field in ('monthly_total', 'setup_total', 'tax_rate_percent', 'monthly_tax', 'setup_tax'):
        try:
            if money(actual.get(field)) != expected[field]:
                problems.append(field)
        except ValueError:
            problems.append(field)
    actual_lines = actual.get('lines')
    if not isinstance(actual_lines, list):
        actual_lines = []
    ids, line_ids, normalized = set(), set(), {}
    for line in actual_lines:
        if not isinstance(line, dict):
            problems.append('invalid_line'); continue
        ident, line_id = line.get('external_line_id'), line.get('line_id')
        if not isinstance(ident, str) or ident in ids or not isinstance(line_id, str) or not line_id or line_id in line_ids:
            problems.append('duplicate_or_missing_line_identity'); continue
        ids.add(ident); line_ids.add(line_id)
        if set(line) != {*LINE_FIELDS, 'line_id'} or type(line.get('quantity')) is not int or type(line.get('one_time')) is not bool or type(line.get('commitment_months')) is not int:
            problems.append('line_contract:' + ident); continue
        item = {field: line.get(field) for field in LINE_FIELDS}
        try:
            item['unit_price'] = money(item['unit_price']); item['total'] = money(item['total'])
        except ValueError:
            problems.append('line_price:' + ident); continue
        normalized[ident] = item
    released = {row['external_line_id']: row for row in expected['lines']}
    if set(normalized) != set(released):
        problems.append('line_set')
    for ident in released.keys() & normalized.keys():
        if normalized[ident] != released[ident]:
            problems.append('line_mismatch:' + ident)
    return {'status': 'mismatch' if problems else 'reconciled', 'quote_ready': not problems,
            'quote_id': actual.get('quote_id'), 'response_version': actual.get('version'),
            'line_ids': {row['external_line_id']: row['line_id'] for row in actual_lines if isinstance(row, dict) and isinstance(row.get('external_line_id'), str) and isinstance(row.get('line_id'), str)},
            'mismatches': sorted(set(problems))}


def _transport(spec, method, path, body=None):
    from services.platform import integrations, adapter_http
    endpoint = spec['endpoint']
    contract = {'url': endpoint, 'address': integrations.destination(endpoint), 'credential': spec['credential']}
    _, raw = adapter_http.request(contract, method, path, body)
    return json.loads(raw)


def _expiry_result(record, result, *, expired=False):
    """Keep external identities and readback evidence even when validity lapses."""
    if expired or release.is_expired(record['snapshot']):
        return {**result, 'status': 'failed', 'quote_ready': False, 'expired': True,
                'mismatches': sorted(set(result.get('mismatches', [])) | {'release_expired'}),
                'message': 'This release has expired or has no valid expiry. Any acknowledged CPQ quote and line IDs are retained; review and release a current revision.'}
    return result


def deliver(record, key, specification, transport=None):
    """Transport boundary: callers must supply a persisted release record."""
    from .release import is_expired
    if is_expired(record['snapshot']):
        raise ValueError('The released quote has expired. Review and release a current revision before CPQ writeback.')
    contract = validate_contract(specification.get('contract'))
    if not specification.get('endpoint') or not specification.get('credential'):
        raise NotConfigured('Oracle CPQ endpoint and credentials are not configured.')
    request = canonical_request(record, key)
    send = transport or _transport
    posted = _map_response(send(specification, 'POST', urlsplit(specification['endpoint']).path or '/', _map_request(request, contract)), contract)
    quote_id = posted.get('quote_id')
    if not isinstance(quote_id, str) or not 1 <= len(quote_id) <= 200:
        raise ValueError('CPQ did not return a quote identity.')
    # Readback, not the mutation acknowledgement, determines quote-ready.
    acknowledgement = reconcile(request, posted)
    try:
        actual = _map_response(send(specification, 'GET', contract['read_path'].replace('{quote_id}', quote(quote_id, safe=''))), contract)
    except Exception:
        return _expiry_result(record, {**acknowledgement, 'status': 'failed', 'quote_ready': False,
                'mapping_version': contract['version'], 'mismatches': ['readback_unavailable'],
                'message': 'CPQ acknowledged the write, but readback failed. Returned quote and line IDs are retained; retry uses the same idempotency key.'})
    expired_after_readback = is_expired(record['snapshot'])
    result = reconcile(request, actual)
    if actual.get('quote_id') != quote_id:
        result.update(status='mismatch', quote_ready=False)
        result['mismatches'].append('quote_identity_changed')
    result['mapping_version'] = contract['version']
    return _expiry_result(record, result, expired=expired_after_readback)


def dispatch(user, org, release_id, payload=None, transport=None):
    from .launch_scope import require
    require('quoting')
    from . import service, rule_store
    payload = payload or {}
    with w.transaction(user, org) as (cur, manager):
        wid = service.workspace(cur, user, org, manager)
        role, _ = service.access(cur, user, org, wid, payload.get('role'))
        if role not in ('sales', 'architect', 'product', 'finance'):
            raise w.Forbidden('Commercial or solution review access is required for CPQ delivery.')
        record = release.load(cur, org, wid, release_id)
        from .production import enabled
        if enabled() and record['snapshot'].get('operating_mode') != 'production':
            raise w.Conflict('This is a planning release. Create and approve a production revision before CPQ delivery.')
        if release.is_expired(record['snapshot']):
            raise w.Conflict('This released quote has expired. Review and release a current revision.')
        deal = service.load(cur, org, wid, record['deal_id'])
        if deal['revision'] != record['revision'] or deal['status'] != 'approved' or not release.binding_matches(deal['solution'], rule_store.current(cur, org, wid), record['snapshot']['binding'], record['snapshot'].get('rulebook')):
            raise w.Conflict('This release was superseded. Complete review and release the current revision.')
        cur.execute('''SELECT idempotency_key,status,result,(lease_until>clock_timestamp()) FROM ntt_cpq_outbox
 WHERE org_id=%s AND workspace_id=%s AND release_id=%s FOR UPDATE''', (org, wid, release_id))
        row = cur.fetchone()
        if not row:
            raise w.Conflict('No committed CPQ outbox entry exists for this release.')
        if row[1] == 'reconciled':
            return _expiry_result(record, row[2])
        if row[1] == 'processing' and row[3]:
            return {'status': 'processing', 'quote_ready': False}
        key = row[0]
        from . import jobs
        durable=jobs.installed(cur)
        pinned=None
        if durable:
            cur.execute('SELECT connection_revision FROM ntt_cpq_outbox WHERE org_id=%s AND workspace_id=%s AND release_id=%s',(org,wid,release_id))
            pinned=cur.fetchone()[0]
        cur.execute('SELECT specification,revision FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s'+(' AND revision=%s' if pinned else ' ORDER BY revision DESC LIMIT 1'),
                    (org,wid,'oracle_cpq',pinned) if pinned else (org,wid,'oracle_cpq'))
        configured=cur.fetchone();spec=configured[0] if configured else {}
        if durable and configured and not pinned:
            cur.execute('UPDATE ntt_cpq_outbox SET connection_revision=%s WHERE org_id=%s AND workspace_id=%s AND release_id=%s',(configured[1],org,wid,release_id))
        claim = str(uuid.uuid4())
        cur.execute("UPDATE ntt_cpq_outbox SET status='processing',claim_id=%s,attempts=attempts+1,lease_until=clock_timestamp()+interval '60 seconds',updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND release_id=%s", (claim, org, wid, release_id))
    # All remote I/O happens after the transaction containing the claim commits.
    try:
        result = deliver(record, key, spec, transport)
    except NotConfigured as exc:
        result = {'status': 'not_configured', 'quote_ready': False, 'message': str(exc)}
    except Exception:
        result = {'status': 'failed', 'quote_ready': False, 'message': 'CPQ writeback or readback failed. Retry uses the same idempotency key.'}
    with w.transaction(user, org) as (cur, manager):
        service.workspace(cur, user, org, manager)
        service.access(cur, user, org, wid, payload.get('role'))
        current = service.load(cur, org, wid, record['deal_id'])
        if current['revision'] != record['revision'] or current['status'] != 'approved' or not release.binding_matches(current['solution'], rule_store.current(cur, org, wid), record['snapshot']['binding'], record['snapshot'].get('rulebook')):
            result = {**result, 'quote_ready': False, 'superseded': True}
        result = _expiry_result(record, result)
        cur.execute('UPDATE ntt_cpq_outbox SET status=%s,result=%s,lease_until=NULL,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND release_id=%s AND claim_id=%s RETURNING release_id',
                    (result['status'], versions.canonical(result), org, wid, release_id, claim))
        if not cur.fetchone():
            raise w.Conflict('CPQ retry ownership changed; refresh the release status.')
        release.integration_event(cur, org, wid, release_id, 'cpq_readback', result)
    return _expiry_result(record, result)
