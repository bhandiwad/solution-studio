"""Bounded read contracts. Normalisation does not import, approve or price data."""
from decimal import Decimal, InvalidOperation


def text(value, field):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValueError('Missing or invalid connector field: ' + field)
    return value.strip()


def number(value, field):
    if isinstance(value, bool):
        raise ValueError('Invalid connector quantity: ' + field)
    try:
        parsed = Decimal(str(value))
        if not parsed.is_finite() or parsed < 0:
            raise ValueError('Invalid connector quantity: ' + field)
        return str(parsed)
    except (ValueError, InvalidOperation):
        raise ValueError('Invalid connector quantity: ' + field) from None


def preview(kind, payload, *, limit=20):
    if not isinstance(payload, dict):
        raise ValueError('The connector must return a JSON object.')
    if kind == 'servicenow':
        rows = payload.get('result')
    elif kind == 'salesforce':
        rows = payload.get('records')
    elif kind == 'catalog':
        rows = payload.get('items')
    else:
        raise ValueError('A business-data preview is supported for ServiceNow, Salesforce and Catalog.')
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError('The connector must return a page of at most 1,000 records.')
    records = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Connector records must be objects.')
        if kind == 'servicenow':
            ident = text(row.get('sys_id'), 'sys_id')
            record = {'external_id': ident, 'name': text(row.get('name'), 'name'),
                      'object_type': str(row.get('sys_class_name') or 'cmdb_ci'),
                      'source_version': row.get('sys_updated_on'), 'relationships': 'Separate relationship import required'}
            # ServiceNow quantities are not unitless: omit absent values and retain
            # their source units instead of assuming GiB from an arbitrary number.
            for source, target, unit in (('cpu_count', 'cpu_count', 'reported CPU count'), ('ram', 'memory_mb', 'MB')):
                if row.get(source) not in (None, ''):
                    record[target] = {'value': number(row[source], source), 'unit': unit}
        elif kind == 'salesforce':
            ident = text(row.get('Id'), 'Id')
            attributes = row.get('attributes') or {}
            if not isinstance(attributes, dict):
                raise ValueError('Salesforce record attributes must be an object.')
            record = {'external_id': ident, 'name': text(row.get('Name'), 'Name'),
                      'object_type': attributes.get('type', 'unmapped'),
                      'customer_external_id': row.get('AccountId'), 'source_version': row.get('LastModifiedDate')}
            if record['object_type']=='Account':
                record['industry']=text(row['Industry'],'Industry') if row.get('Industry') else ''
        else:
            ident = text(row.get('sku'), 'sku')
            record = {'external_id': ident, 'name': text(row.get('name'), 'name'),
                      'object_type': 'product', 'unit': text(row.get('unit'), 'unit'),
                      'currency': text(row.get('currency'), 'currency'),
                      'price': number(row.get('price'), 'price'), 'floor': number(row.get('floor'), 'floor'),
                      'approval': 'Product and Finance review required'}
            if Decimal(record['floor']) > Decimal(record['price']):
                raise ValueError('Catalog floor exceeds list price.')
        if ident in seen:
            raise ValueError('Duplicate external identity in connector response.')
        seen.add(ident)
        records.append(record)
    partial = bool(payload.get('nextRecordsUrl') or payload.get('next') or kind == 'salesforce' and payload.get('done') is False or len(rows) == 1000)
    return {'schema_version': 1, 'kind': kind, 'count': len(records), 'records': records[:limit],
            'preview_limit': limit, 'partial_page': partial, 'imported': False,
            'status': 'Business schema validated', 'next_action': 'Confirm customer mapping and synchronisation scope'}
