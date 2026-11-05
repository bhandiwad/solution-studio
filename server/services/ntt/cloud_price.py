"""Reproducible public cloud cost estimates from reviewed, file-pinned snapshots.

No network client is used here. Public costs never become NTT selling prices,
minimum floors, exchange rates or commitment prices by inference.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path

DATA_DIR = Path(__file__).with_name('data') / 'cloud_prices'
SNAPSHOT_ID = 'public-cloud-2026-10-08-v1'
PROVIDERS = ('aws', 'azure', 'gcp')
DEFAULT_REGIONS = {'aws': 'ap-south-1', 'azure': 'centralindia', 'gcp': 'asia-south1'}


def _number(value, label, maximum=Decimal('1000000000')):
    try:
        if isinstance(value, bool):
            raise ValueError()
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or result > maximum:
            raise ValueError()
        return result
    except (ValueError, InvalidOperation, TypeError):
        raise ValueError(label + ' must be a finite non-negative number within the supported range.') from None


def load_snapshot(snapshot_id=SNAPSHOT_ID):
    manifest = json.loads((DATA_DIR / 'manifest.json').read_text())
    record = manifest['snapshots'].get(snapshot_id)
    if not record:
        raise ValueError('The requested cloud price snapshot is not available. Select an approved pinned version.')
    filename = record['file']
    if Path(filename).name != filename:
        raise ValueError('Invalid cloud pricing snapshot manifest.')
    raw = (DATA_DIR / filename).read_bytes()
    if sha256(raw).hexdigest() != record['sha256']:
        raise ValueError('Cloud price snapshot integrity check failed. Pricing is unavailable.')
    payload = json.loads(raw)
    if payload['version'] != snapshot_id or payload['status'] != 'public_list_cost_only':
        raise ValueError('Cloud price snapshot has an invalid identity or status.')
    seen = set()
    for offer in payload['offers']:
        key = tuple(offer[k] for k in ('provider', 'region', 'sku', 'purchase_option', 'operating_system', 'tenancy'))
        if key in seen or offer['provider'] not in PROVIDERS or offer['currency'] != payload['currency']:
            raise ValueError('Cloud price snapshot has duplicate or unsupported price dimensions.')
        if offer['unit'] != 'instance_hour':
            raise ValueError('Cloud price snapshot contains an unsupported billing unit.')
        _number(offer['rate'], 'Unit rate')
        seen.add(key)
    payload['sha256'] = record['sha256']
    return payload


def lookup_price(provider, region, sku, purchase_option='on_demand', snapshot_id=SNAPSHOT_ID,
                 operating_system='linux', tenancy='shared'):
    snapshot = load_snapshot(snapshot_id)
    return _lookup(snapshot, provider, region, sku, purchase_option, operating_system, tenancy)


def _lookup(snapshot, provider, region, sku, purchase_option, operating_system, tenancy):
    snapshot_id = snapshot['version']
    match = next((o for o in snapshot['offers'] if
                  (o['provider'], o['region'], o['sku'], o['purchase_option'], o['operating_system'], o['tenancy']) ==
                  (provider, region, sku, purchase_option, operating_system, tenancy)), None)
    if match is None:
        return {'status': 'unpriced', 'snapshot_id': snapshot_id, 'snapshot_sha256': snapshot['sha256'],
                'provider': provider, 'region': region, 'sku': sku, 'rate': None,
                'reason': 'No pinned price matches this provider, region, SKU, operating system, tenancy and purchase option.'}
    return {**deepcopy(match), 'status': 'public_cost', 'snapshot_id': snapshot_id,
            'snapshot_sha256': snapshot['sha256'], 'retrieved_at': snapshot['retrieved_at']}


def catalog_items(provider, snapshot_id=SNAPSHOT_ID, region=None):
    if provider not in PROVIDERS:
        raise ValueError('Choose AWS, Azure or GCP for cloud pricing.')
    snapshot = load_snapshot(snapshot_id)
    hours = Decimal(str(snapshot['monthly_hours_assumption']))
    rows = []
    for offer in snapshot['offers']:
        if offer['provider'] != provider or region is not None and offer['region'] != region:
            continue
        monthly = (Decimal(offer['rate']) * hours).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        rows.append({
            'id': 'cloud:' + provider + ':' + offer['region'] + ':' + offer['sku'],
            'sku': offer['sku'], 'name': offer['name'], 'category': 'Compute', 'family': 'compute_vm',
            'cpu': offer['vcpu'], 'memory': offer['ram_gib'], 'tenancy': 'shared',
            'price': None, 'floor': None, 'currency': 'USD', 'unit': 'VM / month',
            'one_time': False, 'reservation_rates': {}, 'pricebook': snapshot_id,
            'spec': str(offer['vcpu']) + ' vCPU / ' + str(offer['ram_gib']) + ' GiB · Linux · ' + offer['region'],
            'provider': provider, 'region': offer['region'], 'regions': [offer['region']],
            'status': 'unpriced', 'provenance': 'pinned_public_cost',
            'public_cost_hourly': offer['rate'], 'public_cost_monthly': str(monthly),
            'public_cost_currency': offer['currency'], 'monthly_hours_assumption': int(hours),
            'snapshot_id': snapshot_id, 'snapshot_sha256': snapshot['sha256'],
            'source_id': offer['source_id'], 'source_url': next(s['url'] for s in snapshot['sources'] if s['provider'] == provider),
            'price_basis': 'Public cloud cost only. NTT selling price, margin floor and commercial approval are not supplied.',
            'requires': [], 'includes': [],
        })
    return rows


def price_lines(lines, snapshot_id=SNAPSHOT_ID, expected_currency='USD'):
    """Price explicit resource-hours; unknown dimensions make the estimate incomplete."""
    if not isinstance(lines, list) or len(lines) > 10000:
        raise ValueError('Provide at most 10,000 cloud cost lines.')
    snapshot = load_snapshot(snapshot_id)
    results, total, complete = [], Decimal(0), bool(lines)
    for index, line in enumerate(lines):
        if not isinstance(line, dict):
            raise ValueError('Each cloud cost line must be an object.')
        quantity = _number(line.get('quantity'), 'Quantity')
        hours = _number(line.get('hours'), 'Hours', Decimal('8784'))
        offer = _lookup(snapshot, line.get('provider'), line.get('region'), line.get('sku'),
                        line.get('purchase_option', 'on_demand'),
                        line.get('operating_system', 'linux'), line.get('tenancy', 'shared'))
        row = {'line_id': str(line.get('line_id', index)), 'quantity': str(quantity), 'hours': str(hours), **offer}
        if offer['status'] != 'public_cost' or offer['currency'] != expected_currency:
            row['total'] = None
            if offer['status'] == 'public_cost':
                row.update(status='unpriced', reason='Currency mismatch; no approved exchange rate is pinned.')
            complete = False
        else:
            cost = (Decimal(offer['rate']) * quantity * hours).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
            row['total'] = str(cost)
            total += cost
        results.append(row)
    return {'snapshot_id': snapshot_id, 'snapshot_sha256': snapshot['sha256'],
            'currency': expected_currency, 'priced_subtotal': str(total.quantize(Decimal('.01'))),
            'complete': complete, 'quote_ready': False, 'status': 'public_cost_estimate',
            'lines': results, 'exclusions': deepcopy(snapshot['exclusions'])}


def map_workload(workload, provider, region, snapshot_id=SNAPSHOT_ID):
    """Select the smallest pinned size that fits known allocated CPU and memory."""
    if provider not in PROVIDERS:
        raise ValueError('Unsupported cloud target.')
    if workload.get('vcpu') is None or workload.get('ram_gib') is None:
        return {'status': 'unmapped', 'reason': 'Confirm workload vCPU and RAM before selecting a size.'}
    guest_os = str(workload.get('guest_os') or '').lower().strip()
    if 'windows' in guest_os or guest_os and not any(name in guest_os for name in ('linux', 'ubuntu', 'debian', 'centos', 'fedora', 'suse', 'rhel', 'rocky', 'alma')):
        return {'status': 'unmapped', 'reason': 'Only Linux infrastructure costs are pinned. Confirm the guest operating system and its commercial mapping; Windows and other guest licences are not included.'}
    cpu = _number(workload['vcpu'], 'vCPU')
    ram = _number(workload['ram_gib'], 'RAM')
    if cpu <= 0 or ram <= 0 or cpu != cpu.to_integral_value():
        return {'status': 'unmapped', 'reason': 'Confirm positive workload vCPU and RAM before selecting a size.'}
    candidates = [row for row in catalog_items(provider, snapshot_id, region)
                  if row['cpu'] >= cpu and row['memory'] >= ram]
    if not candidates:
        return {'status': 'unmapped', 'reason': 'No pinned size in this region fits the workload; Product must approve a mapping.'}
    chosen = min(candidates, key=lambda row: (Decimal(row['public_cost_hourly']), row['cpu'], row['memory'], row['id']))
    return {'status': 'proposed', 'item': chosen,
            'assumptions': ['Public cost assumes Linux infrastructure only; guest operating system subscriptions require separate pricing.',
                            'Sizing uses allocated inventory capacity; confirm measured demand and guest operating system licensing.',
                            'Disk, backup, traffic and managed services require separate mappings.']}
