"""Operator-provisioned approved rate overlay; never accepts client/model prices."""
from copy import deepcopy
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
import math
import os
from pathlib import Path


def validate(payload, base):
    if not isinstance(payload, dict) or payload.get('base_pricebook') != 'NTT-DPC-PLANNING-2026-10-15':
        raise ValueError('Approved catalog must identify its supported base pricebook.')
    if not isinstance(payload.get('version'), str) or not 1 <= len(payload['version']) <= 100:
        raise ValueError('Approved catalog requires a version.')
    approval = payload.get('approval')
    if not isinstance(approval, dict) or not all(isinstance(approval.get(k), str) and approval[k].strip() for k in ('actor', 'reference', 'valid_from', 'valid_until')):
        raise ValueError('Approved catalog requires attributable, dated commercial evidence.')
    if date.fromisoformat(approval['valid_until']) < date.fromisoformat(approval['valid_from']):
        raise ValueError('Invalid catalog validity interval.')
    if payload.get('currency') != 'USD':
        raise ValueError('DPC rate overlay must retain USD; foreign rates require approved conversion.')
    rates = payload.get('rates')
    if not isinstance(rates, list) or not 1 <= len(rates) <= 500:
        raise ValueError('Provide 1–500 approved rates.')
    result = deepcopy(base)
    seen = set()
    for rate in rates:
        if not isinstance(rate, dict) or rate.get('id') not in base or rate['id'] in seen:
            raise ValueError('Approved rates require unique registered product identities.')
        seen.add(rate['id'])
        item = result[rate['id']]
        if rate.get('sku') != item['sku'] or rate.get('unit') != item['unit']:
            raise ValueError('Approved SKU and unit must match the configured product.')
        annual = rate.get('basis') == 'annual'
        if rate.get('basis') not in ('annual', 'monthly', 'one_time') or (rate['basis']=='one_time') != item['one_time']:
            raise ValueError('Rate billing basis does not match the product.')
        amounts = {}
        for field in ('price', 'floor', 'cost'):
            value = rate.get(field)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError('Approved prices, costs and floors must be nonnegative finite amounts.')
            number = Decimal(str(value))
            if number != number.quantize(Decimal('.01')):
                raise ValueError('Approved rate precision must be at most two decimals.')
            amounts[field] = value
        if amounts['floor'] > amounts['price']:
            raise ValueError('An approved floor cannot exceed the approved list rate.')
        item.update(price=amounts['price']/12 if annual else amounts['price'],
                    floor=amounts['floor']/12 if annual else amounts['floor'],
                    cost_price=amounts['cost']/12 if annual else amounts['cost'], cost_status='approved', cost_currency='USD', cost_basis=rate['basis'],
                    status='approved', price_status='approved', requires_approval=False,
                    commercial_approval=deepcopy(approval), approved_catalog_version=payload['version'],
                    provenance='approved_catalog', reservation_rates={})
        for field in ('annual_price', 'annual_floor'):
            item.pop(field, None)
        if annual:
            item.update(annual_price=amounts['price'], annual_floor=amounts['floor'])
    return result


@lru_cache(maxsize=4)
def _load(path, stamp, size):
    if size > 2_000_000:
        raise ValueError('Approved catalog exceeds the input limit.')
    return json.loads(Path(path).read_text())


@lru_cache(maxsize=4)
def _validated(path, stamp, size):
    from .catalog import DPC_BY_ID
    return validate(_load(path,stamp,size),DPC_BY_ID)


def apply(base):
    path = os.environ.get('NTT_APPROVED_PRICEBOOK_FILE')
    if not path:
        return base
    stat = Path(path).stat()
    from .catalog import DPC_BY_ID
    if base is DPC_BY_ID:
        return _validated(path,stat.st_mtime_ns,stat.st_size)
    return validate(_load(path, stat.st_mtime_ns, stat.st_size), base)
