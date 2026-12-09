"""Read-only billing true-up against a released, approved recurring BoM."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from urllib.parse import urlsplit

from services.platform import workspaces as w
from . import release


class NotConfigured(ValueError):
    pass


def _date(value, field):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError('Invalid billing date: ' + field) from None


def _decimal(value):
    if isinstance(value, bool):
        raise ValueError('Invalid billing amount.')
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number != number.quantize(Decimal('.01')):
            raise ValueError('Invalid billing amount.')
        return number
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('Billing rates must be nonnegative finite decimal amounts.') from None


def _amount(value):
    return format(value.quantize(Decimal('.01'), rounding=ROUND_HALF_UP), 'f')


def validate_contract(raw):
    if not isinstance(raw, dict) or raw.get('kind') != 'billing_read_v1' or not raw.get('version') or not raw.get('confirmed_by') or not raw.get('confirmed_at'):
        raise NotConfigured('NTT must confirm the billing read contract, customer mapping and proration convention.')
    if raw.get('proration') != 'actual_days_exclusive_end':
        raise NotConfigured('Confirm the actual-days, exclusive-period-end billing proration convention.')
    if raw.get('schema') != 'ntt-subscriptions-v1':
        raise NotConfigured('The billing endpoint must expose the confirmed ntt-subscriptions-v1 read contract.')
    return raw


def calculate(record, billing, effective_date):
    if not isinstance(record, dict) or not record.get('id') or release.signature(record.get('snapshot')) != record.get('digest'):
        raise w.Conflict('An immutable released revision is required for billing true-up.')
    snapshot = record['snapshot']; pricing = snapshot['pricing']
    if not pricing.get('complete') or not snapshot.get('approvals') or any(a.get('status') != 'approved' for a in snapshot['approvals'].values()):
        raise w.Conflict('Billing true-up requires a completely priced and approved released design.')
    if not isinstance(billing, dict) or not billing.get('version') or billing.get('customer_id') != snapshot['customer_id'] or billing.get('currency') != pricing['currency']:
        raise ValueError('Billing customer, currency and version must match the released commercial scope.')
    start = _date(billing.get('period_start'), 'period_start'); end = _date(billing.get('period_end'), 'period_end')
    effective = _date(effective_date, 'effective_date')
    days = (end - start).days
    if not 1 <= days <= 366 or not start <= effective < end:
        raise ValueError('The effective date must fall within a valid billing period; period end is exclusive.')
    subscriptions = billing.get('subscriptions'); commitments = billing.get('commitments')
    if not isinstance(subscriptions, list) or not isinstance(commitments, list) or len(subscriptions) > 500 or len(commitments) > 500:
        raise ValueError('Billing must return bounded subscriptions and commitments collections.')
    old, identifiers, warnings, blockers = {}, set(), [], []
    for sub in subscriptions:
        if not isinstance(sub, dict) or sub.get('status') not in ('active', 'expired', 'cancelled'):
            raise ValueError('A subscription must have an explicit billing status.')
        ident = sub.get('id'); external = sub.get('external_line_id')
        if not isinstance(ident, str) or not ident or ident in identifiers or not isinstance(external, str) or not external:
            raise ValueError('Billing subscription and external line identities must be unique and present.')
        identifiers.add(ident)
        expiry = _date(sub.get('expires_at'), 'subscription expiry') if sub.get('expires_at') else None
        if sub['status'] != 'active' or expiry and expiry <= effective:
            continue
        if external in old or type(sub.get('quantity')) is not int or sub['quantity'] < 0:
            raise ValueError('Active billing lines need distinct identities and nonnegative integer quantities.')
        if not isinstance(sub.get('sku'), str) or not isinstance(sub.get('unit'), str):
            raise ValueError('Billing line SKU and unit are required.')
        old[external] = {**sub, 'unit_price': _decimal(sub.get('unit_price')), 'expiry': expiry}
    active_commitments = []
    period_commitments = []
    commit_ids = set()
    for entry in commitments:
        if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or entry['id'] in commit_ids or entry.get('subscription_id') not in identifiers:
            raise ValueError('Commitments must have distinct IDs and refer to an included subscription.')
        commit_ids.add(entry['id'])
        expires = _date(entry.get('expires_at'), 'commitment expiry')
        starts = _date(entry.get('starts_at'), 'commitment start')
        if starts >= expires or type(entry.get('quantity')) is not int or entry['quantity'] < 1:
            raise ValueError('Commitments need a valid term and a positive quantity.')
        if effective < expires and starts < end:
            period_commitments.append({**entry, 'expires_at': expires.isoformat(), 'starts_at': starts.isoformat()})
        if starts <= effective < expires:
            active_commitments.append({**entry, 'expires_at': expires.isoformat()})
    new = {}
    for line in pricing['lines']:
        if line['one_time']:
            continue
        if line['node'] in new:
            raise ValueError('Released recurring line identities must be unique.')
        new[line['node']] = line
    for commitment in period_commitments:
        sub = next((s for s in old.values() if s['id'] == commitment['subscription_id']), None)
        if not sub:
            blockers.append('Active commitment ' + commitment['id'] + ' has no active billing subscription.'); continue
        if effective < _date(commitment['expires_at'], 'commitment expiry') < end:
            blockers.append('Commitment ' + commitment['id'] + ' expires inside this billing period; confirm the post-expiry rate schedule before applying proration.')
        target = new.get(sub['external_line_id'])
        if not target or target['quantity'] < commitment['quantity'] or target['sku'] != sub['sku'] or _decimal(target['unit_price']) != sub['unit_price']:
            blockers.append('Commitment ' + commitment['id'] + ' remains binding until ' + commitment['expires_at'] + '; obtain a billing-approved amendment before applying this reduction or rate change.')
    rows = []; before = Decimal(0); after = Decimal(0); prorated = Decimal(0)
    remaining_days = (end - effective).days
    for ident in sorted(old.keys() | new.keys()):
        previous, proposed = old.get(ident), new.get(ident)
        old_monthly = previous['unit_price'] * previous['quantity'] if previous else Decimal(0)
        new_monthly = _decimal(proposed['total']) if proposed else Decimal(0)
        if previous and proposed and previous['unit'] != proposed['unit']:
            blockers.append('Billing unit differs for ' + ident + '; confirm the conversion before true-up.')
        # Expiry inside the period reduces the as-is baseline over the remaining
        # days. An approved replacement begins on the chosen effective date.
        old_days = min(remaining_days, max(0, (previous['expiry'] - effective).days)) if previous and previous['expiry'] else remaining_days
        amount = (new_monthly * remaining_days - old_monthly * old_days) / days
        before += old_monthly; after += new_monthly; prorated += amount
        rows.append({'external_line_id': ident, 'subscription_id': previous['id'] if previous else None,
                     'before_monthly': _amount(old_monthly), 'after_monthly': _amount(new_monthly),
                     'recurring_delta': _amount(new_monthly - old_monthly), 'prorated_delta': _amount(amount),
                     'expires_at': previous['expiry'].isoformat() if previous and previous['expiry'] else None})
    return {'status': 'blocked' if blockers else 'calculated', 'release_id': record['id'], 'release_digest': record['digest'],
            'billing_version': billing['version'], 'currency': pricing['currency'], 'effective_date': effective.isoformat(),
            'period_start': start.isoformat(), 'period_end': end.isoformat(), 'period_days': days, 'remaining_days': remaining_days,
            'before_monthly': _amount(before), 'after_monthly': _amount(after), 'recurring_delta': _amount(after - before),
            'prorated_delta': _amount(prorated), 'tax_basis': 'exclusive; billing calculates final invoice tax',
            'lines': rows, 'active_commitments': active_commitments, 'period_commitments': period_commitments, 'blockers': blockers, 'warnings': warnings,
            'invoice_written': False}


def preview(user, org, deal_id, payload):
    from .launch_scope import require
    require('billing')
    from . import service
    with w.transaction(user, org) as (cur, manager):
        wid = service.workspace(cur, user, org, manager)
        role, _ = service.access(cur, user, org, wid, payload.get('role'))
        if role not in ('sales', 'architect', 'product', 'finance', 'delivery'):
            raise w.Forbidden('Commercial or delivery access is required for billing true-up.')
        deal = service.load(cur, org, wid, deal_id)
        state = release.summary(cur, org, wid, deal)
        if not state.get('current_revision'):
            raise w.Conflict('Release the current approved revision before calculating billing true-up.')
        record = release.load(cur, org, wid, state['id'])
        cur.execute('SELECT specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s ORDER BY revision DESC LIMIT 1', (org, wid, 'billing'))
        row = cur.fetchone(); spec = row[0] if row else {}
    try:
        validate_contract(spec.get('contract'))
        if not spec.get('endpoint') or not spec.get('credential'):
            raise NotConfigured('The billing read endpoint and credentials are not configured.')
    except NotConfigured as exc:
        return {'status': 'not_configured', 'message': str(exc), 'invoice_written': False}
    from services.platform import integrations, adapter_http
    contract = {'url': spec['endpoint'], 'address': integrations.destination(spec['endpoint']), 'credential': spec['credential']}
    _, raw = adapter_http.request(contract, 'GET', urlsplit(spec['endpoint']).path or '/')
    result = calculate(record, json.loads(raw), payload.get('effective_date'))
    with w.transaction(user, org) as (cur, manager):
        service.workspace(cur, user, org, manager)
        service.access(cur, user, org, wid, payload.get('role'))
        current = service.load(cur, org, wid, deal_id)
        if current['revision'] != record['revision'] or current['status'] != 'approved':
            raise w.Conflict('The design changed during billing read. Release and recalculate the current revision.')
        release.integration_event(cur, org, wid, record['id'], 'billing_delta_read', result)
    return result
