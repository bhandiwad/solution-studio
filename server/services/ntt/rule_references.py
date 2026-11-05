"""Reusable references are pinned to published rules and explicit design scope."""
from copy import deepcopy
from datetime import date

SCOPE_FIELDS = {'target', 'profile', 'regions', 'platform_version', 'backup_product',
                'backup_version', 'guest_os', 'max_hosts', 'max_vms'}


def validate(records):
    if not isinstance(records, list) or len(records) > 30:
        raise ValueError('Provide at most 30 scoped reference records.')
    seen = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != {'id', 'source', 'reviewed_on', 'expires_on', 'scope'}:
            raise ValueError('A reference needs an ID, source, review and expiry dates, and scope.')
        for field in ('id', 'source'):
            value = record[field]
            if not isinstance(value, str) or not 3 <= len(value.strip()) <= (1000 if field == 'source' else 100):
                raise ValueError('Reference identity and source must be specific nonempty text.')
            if any(ord(character) < 32 for character in value):
                raise ValueError('Reference text cannot contain control characters.')
        if record['id'] in seen:
            raise ValueError('Reference IDs must be unique within a rule.')
        seen.add(record['id'])
        try:
            reviewed, expires = (date.fromisoformat(record[key]) for key in ('reviewed_on', 'expires_on'))
        except (TypeError, ValueError):
            raise ValueError('Reference dates must be ISO calendar dates.') from None
        if expires < reviewed:
            raise ValueError('Reference expiry cannot precede its review.')
        scope = record['scope']
        if not isinstance(scope, dict) or set(scope) - SCOPE_FIELDS or not {'target', 'regions'} <= set(scope):
            raise ValueError('Reference scope must declare a target and regions.')
        if scope['target'] not in ('openshift_virtualization', 'aws', 'azure', 'gcp'):
            raise ValueError('Choose a supported reference target.')
        for key, value in scope.items():
            if key in ('regions', 'guest_os'):
                if not isinstance(value, list) or not 1 <= len(value) <= 100 or any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in value):
                    raise ValueError('Reference region and guest scopes must be explicit lists.')
            elif key.startswith('max_'):
                if type(value) is not int or not 1 <= value <= 100000:
                    raise ValueError('Reference capacity limits must be positive whole numbers.')
            elif not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise ValueError('Reference version and product scope must be explicit text.')
    return deepcopy(records)


def match(rule, solution, *, as_of=None):
    from .catalog import is_vm
    # Other reference families need their own typed scope (edition, metric,
    # mobility domain, contract, etc.). A region match cannot certify licensing.
    if rule['id'] not in ('OCV-003', 'OCV-009'):
        return None
    today = as_of or date.today()
    meta = solution.get('management', {})
    facts = solution.get('facts', {})
    ids = {node['sku'] for node in solution.get('nodes', [])}
    from .rule_context import Context
    context=Context(solution)
    backup_products = ({'rubrik'} if context.products(ids={'dpc-rubrik'},prefixes=('NTT-BKP-RUBRIK',)).value else set()) | ({'commvault'} if context.predicate('commvault').value else set())
    if context.products(prefixes=('NTT-BKP-OADP',)).value:backup_products.add('oadp')
    if rule['id']=='OCV-009' and len(backup_products)!=1:return None
    actual = {'target': solution.get('platform'), 'profile': meta.get('profile'),
              'platform_version': facts.get('platform_version'),
              'backup_product': next(iter(backup_products)) if len(backup_products)==1 else None,
              'backup_version': facts.get('backup_version')}
    regions = {solution.get('region')}
    if any(node.get('zone') == 'Recovery' for node in solution.get('nodes', [])):
        regions.add(solution.get('recovery_region'))
    workloads = solution.get('workloads', [])
    guests = {str(w.get('guest_os', '')).strip().lower() for w in workloads}
    nodes = solution.get('nodes', [])
    hosts = sum(node['quantity'] for node in nodes if meta.get('nodes', {}).get(node['id'], {}).get('role') in ('worker', 'management_host'))
    vms = sum(node['quantity'] for node in nodes if is_vm(node['sku']) or node.get('id', '').startswith('intake-'))
    if rule['id']=='OCV-003':
        inventory={f'intake-{index+1}' for index in range(len(workloads))}
        guests_in_graph=[node for node in nodes if is_vm(node['sku']) or node.get('id','').startswith('intake-')]
        if not guests_in_graph or any(node.get('recovery_of',node['id']) not in inventory or node['quantity']!=1 for node in guests_in_graph):return None
    for record in rule.get('reference_records', []):
        try:
            validate([record])
            if not date.fromisoformat(record['reviewed_on']) <= today <= date.fromisoformat(record['expires_on']):
                continue
        except (ValueError, TypeError):
            continue
        scope = record['scope']
        if not regions or None in regions or not regions <= set(scope['regions']):
            continue
        if any(actual.get(key) != value for key, value in scope.items() if key in actual):
            continue
        if meta.get('profile') == 'ntt_dpc' and scope.get('profile') != 'ntt_dpc':
            continue
        if 'max_hosts' in scope and hosts > scope['max_hosts'] or 'max_vms' in scope and vms > scope['max_vms']:
            continue
        if 'guest_os' in scope and (not workloads or '' in guests or not guests <= {v.strip().lower() for v in scope['guest_os']}):
            continue
        # Compatibility evidence must identify the versions it actually certifies.
        if rule['id'] == 'OCV-003' and not {'platform_version', 'guest_os'} <= set(scope):
            continue
        if rule['id'] == 'OCV-009' and not {'platform_version', 'backup_product', 'backup_version'} <= set(scope):
            continue
        return {'id': record['id'], 'source': record['source'], 'scope': deepcopy(scope),
                'reviewed_on': record['reviewed_on'], 'expires_on': record['expires_on']}
    return None
