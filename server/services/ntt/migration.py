"""Deterministic migration assessment, separate from target design and quote release.

Inputs are immutable inventory evidence plus explicitly recorded assumptions. This
module performs no network calls, persists nothing, and cannot approve a quote.
"""
from copy import deepcopy
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Literal, TypedDict

from . import cloud_price
from .intake import estate_fingerprint, workload_summary, generic_metadata

VERSION = 'migration-assessment-v1'
SOURCE_TYPES = ('vmware', 'onprem', 'private_cloud', 'aws', 'azure', 'gcp')
TARGETS = ('ntt_shared', 'ntt_dpc', 'aws', 'azure', 'gcp')
NODE_ROLES = ('worker', 'management_host', 'control_plane', 'infra')
CURRENCIES = ('USD', 'EUR', 'INR')
PUBLIC_REFERENCES = {
    'vvf': {'rate': '192.75', 'currency': 'EUR', 'sku': 'VCF-VSP-FND-1Y',
            'url': 'https://www.software-express.de/preislisten/vmware/vmware-24570/'},
    'vcf': {'rate': '362.24', 'currency': 'EUR', 'sku': 'VCF-CLD-FND',
            'url': 'https://www.software-express.de/preislisten/vmware/vmware-24580/'},
}
DEFAULT_TARGET_RATES = {'ove': '2500', 'acm': '1800', 'portworx': '1700', 'aap': '200',
                        'currency': 'USD', 'version': 'user-planning-2026-10-15-v1',
                        'evidence': 'User-supplied approximate annual planning costs; not an approved NTT rate card.'}
CORE_RULE_URL = 'https://ftpdocs.broadcom.com/cadocs/0/VCF_SPD_June2026.pdf'
INTEL_6348_URL = 'https://www.intel.com/content/www/us/en/products/sku/212456/intel-xeon-gold-6348-processor-42m-cache-2-60-ghz/specifications.html'
TCO_CATEGORIES = ('hardware', 'storage', 'network_security', 'backup_dr', 'managed_services', 'guest_licences', 'operations')


class CoreCorrection(TypedDict):
    host_id: str
    physical_cores_per_cpu: int


class Assessment(TypedDict):
    version: str
    settings: dict
    source: dict
    target: dict
    workloads: list[dict]
    readiness: dict
    licensing: dict
    tco: dict
    issues: list[str]
    assumptions: list[str]
    quote_ready: Literal[False]


def _decimal(value, label, *, maximum='1000000000000'):
    try:
        number = Decimal(str(value))
        if isinstance(value, bool) or not number.is_finite() or number < 0 or number > Decimal(maximum):
            raise ValueError()
        return number
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(label + ' must be a finite non-negative number within the supported range.') from None


def _integer(value, label, *, minimum=0, maximum=1000000):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{label} must be a whole number between {minimum} and {maximum}.')
    return value


def _text(value, label, *, maximum=1000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError(label + ' must be non-empty text without control characters.')
    return value.strip()


def _money(value):
    return None if value is None else str(value.quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


def _currency(value):
    if value not in CURRENCIES:
        raise ValueError('Choose USD, EUR or INR as the cost currency.')
    return value


def _verified_estate(source):
    if (not isinstance(source, dict) or source.get('schema_version') != 'source-estate-v1'
            or source.get('source_type') not in SOURCE_TYPES
            or source.get('fingerprint') != estate_fingerprint(source)):
        raise ValueError('The immutable source inventory has changed or is invalid. Import a new baseline.')
    return deepcopy(source)


def manual_estate(source_type, workloads, hosts=None, clusters=None, *, evidence='User-entered source inventory'):
    """Create a new baseline from structured inputs; vCPU never becomes host cores."""
    if source_type not in SOURCE_TYPES:
        raise ValueError('Unsupported source platform.')
    if not isinstance(workloads, list) or not 1 <= len(workloads) <= 10000:
        raise ValueError('Provide between 1 and 10,000 source workloads.')
    evidence = _text(evidence, 'Source evidence')
    result, seen = [], set()
    allowed = {'name', 'vcpu', 'ram_gib', 'disk_gib', 'guest_os', 'power_state', 'site', 'cluster_label',
               'source_host_label', 'provider_sku', 'region', 'purchase_option', 'operating_system', 'tenancy'}
    for index, row in enumerate(workloads):
        if not isinstance(row, dict):
            raise ValueError('Each source workload must be an object.')
        item = {key: row.get(key) for key in allowed}
        item['name'] = _text(item['name'], 'Workload name', maximum=250)
        item['id'] = _text(row.get('id') or f'manual-workload-{index + 1}', 'Workload id', maximum=250)
        if item['id'] in seen:
            raise ValueError('Source workload ids must be unique.')
        seen.add(item['id'])
        for key in ('vcpu', 'ram_gib', 'disk_gib'):
            if item[key] is not None:
                value = _decimal(item[key], key, maximum='100000000')
                if key != 'disk_gib' and value <= 0 or key == 'vcpu' and value != value.to_integral_value():
                    raise ValueError('Source workload CPU and RAM must be positive; vCPU must be whole.')
                item[key] = int(value) if value == value.to_integral_value() else float(value)
        for key in allowed - {'vcpu', 'ram_gib', 'disk_gib', 'name'}:
            if item[key] is not None:
                item[key] = _text(item[key], key, maximum=250)
        item.update(generic_metadata(row))
        result.append(item)
    inventories = {}
    for kind, entries, fields in (
        ('hosts', hosts or [], ('name', 'site', 'cluster_label', 'cpu_model', 'sockets', 'cores_per_socket', 'physical_cores', 'threads', 'ram_gib', 'model')),
        ('clusters', clusters or [], ('name', 'site', 'host_count', 'sockets', 'physical_cores', 'threads')),
    ):
        if not isinstance(entries, list) or len(entries) > 10000:
            raise ValueError('Physical inventory must be a list of at most 10,000 records.')
        records, seen = [], set()
        for index, row in enumerate(entries):
            if not isinstance(row, dict):
                raise ValueError('Each physical inventory row must be an object.')
            record = {key: row.get(key) for key in fields}
            record['id'] = _text(row.get('id') or f'manual-{kind}-{index + 1}', 'Inventory id', maximum=250)
            if record['id'] in seen:
                raise ValueError('Physical inventory ids must be unique.')
            seen.add(record['id'])
            for key, value in record.items():
                if value is None:
                    continue
                if key in ('sockets', 'cores_per_socket', 'physical_cores', 'threads', 'host_count'):
                    _integer(value, key, minimum=1)
                elif key == 'ram_gib':
                    record[key] = float(_decimal(value, key))
                else:
                    record[key] = _text(value, key, maximum=250)
            records.append(record)
        inventories[kind] = records
    payload = {'schema_version': 'source-estate-v1', 'source_type': source_type,
               'input_format': 'manual', 'source_sha256': None, 'evidence': evidence,
               'workloads': result, **inventories, 'summary': workload_summary(result), 'issues': []}
    payload['fingerprint'] = estate_fingerprint(payload)
    return payload


def from_solution(solution, source_type='onprem', *, evidence='Current solution workload requirements; physical source inventory not supplied'):
    """Capture workload requirements, without reinterpreting target hosts as source assets."""
    rows = solution.get('workloads') or []
    if not rows:
        from .catalog import items_for, is_vm
        catalog = items_for(solution.get('pricebook'))
        rows = []
        for node in solution.get('nodes', []):
            if node.get('zone') == 'Recovery' or not is_vm(node.get('sku')) or solution.get('management', {}).get('nodes', {}).get(node['id'], {}).get('generated'):
                continue
            item = catalog.get(node['sku'], {})
            quantity = _integer(node.get('quantity'), 'VM quantity', minimum=1, maximum=10000)
            if len(rows) + quantity > 10000:
                raise ValueError('The source inventory exceeds 10,000 workloads.')
            for index in range(quantity):
                rows.append({'id': f"{node['id']}-{index + 1}",
                             'name': node.get('label', 'Workload') + (f' {index + 1}' if quantity > 1 else ''),
                             'vcpu': item.get('cpu'), 'ram_gib': item.get('memory'), 'disk_gib': None,
                             'guest_os': None, 'power_state': None, 'site': solution.get('primary_region')})
    return manual_estate(source_type, rows, evidence=evidence)


def confirm_core_counts(source_estate, corrections, *, actor, role, confirmed_at):
    source = _verified_estate(source_estate)
    if role not in ('architect', 'product', 'business_head', 'demo_admin'):
        raise PermissionError('An architect or authorized product owner must confirm source physical cores.')
    actor = _text(actor, 'Confirming actor', maximum=250)
    confirmed_at = _text(confirmed_at, 'Confirmation timestamp', maximum=80)
    if not isinstance(corrections, list) or not corrections or len(corrections) > len(source['hosts']):
        raise ValueError('Provide source host core corrections.')
    hosts = {host['id']: host for host in source['hosts']}
    records, seen = [], set()
    for correction in corrections:
        if not isinstance(correction, dict) or set(correction) != {'host_id', 'physical_cores_per_cpu'}:
            raise ValueError('Each correction requires only host_id and physical_cores_per_cpu.')
        ident = correction['host_id']
        if ident not in hosts or ident in seen:
            raise ValueError('Corrections must identify unique hosts in this source inventory.')
        seen.add(ident)
        cores = _integer(correction['physical_cores_per_cpu'], 'Physical cores per CPU', minimum=1, maximum=1024)
        sockets = _integer(hosts[ident].get('sockets'), 'Source CPU sockets', minimum=1, maximum=256)
        records.append({'host_id': ident, 'physical_cores_per_cpu': cores,
                        'physical_cores': sockets * cores, 'original_cores_per_socket': hosts[ident].get('cores_per_socket'),
                        'original_physical_cores': hosts[ident].get('physical_cores')})
    return {'kind': 'source_core_confirmation', 'source_fingerprint': source['fingerprint'],
            'actor': actor, 'role': role, 'confirmed_at': confirmed_at, 'corrections': records}


def _core_inventory(source, confirmations, *, planning=False):
    imported = source.get('input_format') == 'rvtools'
    records = confirmations if isinstance(confirmations, list) else [confirmations] if confirmations else []
    corrected, stale = {}, []
    for record in records:
        if not isinstance(record, dict) or record.get('kind') != 'source_core_confirmation':
            continue
        if record.get('source_fingerprint') != source['fingerprint']:
            stale.append('A core confirmation belongs to a different source inventory and was ignored.')
            continue
        if not record.get('actor') or not record.get('confirmed_at') or record.get('role') not in ('architect', 'product', 'business_head', 'demo_admin'):
            raise ValueError('Source core confirmation is missing its server-recorded authority.')
        for correction in record.get('corrections', []):
            corrected[correction['host_id']] = correction
    hosts, discrepancies = [], list(stale)
    host_names = Counter((host.get('site'), host.get('name')) for host in source['hosts'])
    for host in source['hosts']:
        row = deepcopy(host)
        sockets, per_socket, reported = (host.get(k) for k in ('sockets', 'cores_per_socket', 'physical_cores'))
        proposed = 28 if not imported and re.search(r'\b6348\b', str(host.get('cpu_model'))) and not re.search(r'6348H', str(host.get('cpu_model')), re.I) else None
        issues = []
        duplicate = host_names[(host.get('site'), host.get('name'))] > 1
        if duplicate:
            issues.append('Duplicate host in the same source site; resolve inventory duplication before pricing.')
        if sockets and per_socket and reported is not None and sockets * per_socket != reported:
            issues.append('Host socket/core arithmetic disagrees with its reported core total.')
        if proposed and per_socket is not None and per_socket != proposed:
            issues.append('The reported physical-core count does not match the Xeon Gold 6348 CPU model (28 physical cores per CPU); confirm the installed CPU model and enabled core count.')
        resolved = per_socket if not issues else None
        if imported and not duplicate and sockets and reported and reported % sockets == 0:
            resolved = reported // sockets
            issues = []
        status = 'reported' if resolved is not None and sockets else 'discrepancy' if issues else 'unknown'
        # Model-name discrepancies do not erase an internally consistent numeric
        # inventory for an estimate. Never repair duplicates or core arithmetic.
        if (planning and issues and not duplicate and sockets and per_socket
                and reported == sockets * per_socket
                and all('CPU model' in issue for issue in issues)):
            resolved, status = per_socket, 'assumed_reported'
        if host['id'] in corrected and not duplicate and not imported:
            resolved = _integer(corrected[host['id']]['physical_cores_per_cpu'], 'Confirmed physical cores', minimum=1, maximum=1024)
            status = 'confirmed' if sockets else 'unknown'
        row.update(status=status, issues=issues, proposed_cores_per_socket=proposed,
                   proposed_physical_cores=sockets * proposed if sockets and proposed else None,
                   resolved_cores_per_socket=resolved,
                   resolved_physical_cores=sockets * resolved if sockets and resolved else None,
                   billable_cores=sockets * max(resolved, 16) if sockets and resolved else None,
                   correction_evidence=INTEL_6348_URL if proposed else None)
        hosts.append(row)
        discrepancies.extend(f"{host.get('name')}: {issue}" for issue in issues)
    reported = sum(h['physical_cores'] for h in hosts) if hosts and all(h.get('physical_cores') is not None for h in hosts) else None
    cluster_total = sum(c['physical_cores'] for c in source['clusters']) if source['clusters'] and all(c.get('physical_cores') is not None for c in source['clusters']) else None
    cluster_conflict = reported is not None and cluster_total is not None and reported != cluster_total
    if cluster_conflict:
        discrepancies.append(f'Host inventory reports {reported} cores; cluster inventory reports {cluster_total}. Original values are retained.')
    complete = bool(hosts) and all(h['billable_cores'] is not None for h in hosts)
    if cluster_conflict and not imported and not all(h['status'] == 'confirmed' for h in hosts):
        complete = False
    value = sum(h['billable_cores'] for h in hosts) if complete else None
    proposed_total = sum(h['proposed_physical_cores'] for h in hosts) if hosts and all(h['proposed_physical_cores'] is not None for h in hosts) else None
    return hosts, discrepancies, {'status': 'assumed_reported' if complete and any(h['status'] == 'assumed_reported' for h in hosts) else 'confirmed' if complete and any(h['status'] == 'confirmed' for h in hosts) else 'reported' if complete else 'unknown',
                                 'value': value, 'reported_value': reported, 'cluster_reported_value': cluster_total,
                                 'proposed_value': proposed_total, 'metric': 'physical_core', 'minimum_per_socket': 16,
                                 'evidence_url': CORE_RULE_URL, 'host_count': len(hosts),
                                 'sockets': sum(h['sockets'] for h in hosts) if hosts and all(h.get('sockets') for h in hosts) else None}


def _exchange(amount, currency, settings):
    reporting = settings['reporting_currency']
    if amount is None:
        return None, 'Cost or quantity is unknown.'
    if currency == reporting:
        return amount, None
    fx = settings.get('fx')
    if not isinstance(fx, dict) or fx.get('from_currency') != currency or fx.get('to_currency') != reporting:
        return None, f'Provide a dated {currency}→{reporting} exchange rate and evidence.'
    for key in ('as_of', 'version', 'evidence'):
        _text(fx.get(key), 'FX ' + key)
    rate = _decimal(fx.get('rate'), 'Exchange rate', maximum='1000000')
    if rate <= 0:
        raise ValueError('Exchange rate must be positive.')
    return amount * rate, None


def _node_counts(solution, settings):
    if solution is not None:
        counts = {zone: dict.fromkeys(NODE_ROLES, 0) for zone in ('primary', 'dr')}
        metadata = solution.get('management', {}).get('nodes', {})
        found = False
        for node in solution.get('nodes', []):
            role = metadata.get(node['id'], {}).get('role')
            if role in NODE_ROLES:
                found = True
                zone = 'dr' if node.get('zone') == 'Recovery' else 'primary'
                counts[zone][role] += _integer(node.get('quantity', 1), 'Platform node quantity', minimum=1)
        return counts if found else None, 'solution_graph'
    counts = settings.get('node_counts')
    if counts is None:
        return None, 'not_supplied'
    if not isinstance(counts, dict) or set(counts) != {'primary', 'dr'}:
        raise ValueError('Explicit node counts must include primary and dr scopes.')
    for zone, roles in counts.items():
        if not isinstance(roles, dict) or set(roles) != set(NODE_ROLES):
            raise ValueError('Each node scope needs worker, control_plane and infra counts.')
        for role, count in roles.items():
            _integer(count, zone + ' ' + role, maximum=10000)
    return deepcopy(counts), 'explicit_planning_assumption'


def _dpc_licensing(selected, solution, settings):
    counts, basis = _node_counts(solution, settings)
    rates = {**DEFAULT_TARGET_RATES, **settings.get('target_rates', {})}
    _currency(rates.get('currency'))
    _text(rates.get('evidence'), 'Target price evidence')
    _text(rates.get('version'), 'Target price version')
    nodes = sum(roles['worker'] + roles['management_host'] for roles in counts.values()) if counts else None
    canonical = (solution or {}).get('management', {}).get('licensing', {})
    canonical_dpc = (solution or {}).get('management', {}).get('profile') == 'ntt_dpc'
    if solution is not None and not canonical_dpc:
        nodes = None
    lines, total, complete = [], Decimal(0), nodes is not None
    for product in ('ove', 'acm', 'portworx', 'aap'):
        quantity = len(selected) if product == 'aap' else nodes
        rate = _decimal(rates.get(product), product + ' annual rate') if rates.get(product) is not None else None
        if canonical_dpc:
            key = 'openshift' if product == 'ove' else product
            plans = [zone.get(key) for zone in canonical.values()]
            if not plans or any(not isinstance(plan, dict) for plan in plans):
                quantity = None
            else:
                quantity = sum(_integer(plan.get('quantity'), product + ' licensed quantity') for plan in plans)
                plan_rates = {_decimal(plan.get('annual_unit_price'), product + ' canonical rate') for plan in plans}
                if len(plan_rates) != 1 or any(plan.get('currency') != rates['currency'] for plan in plans) or rate not in plan_rates:
                    raise ValueError('Target software rates must match the candidate DPC catalog and licence plans. Update the governed pricebook before reassessment.')
        amount = rate * quantity if rate is not None and quantity is not None else None
        converted, issue = _exchange(amount, rates['currency'], settings)
        if converted is None:
            complete = False
        else:
            total += converted
        lines.append({'product': product, 'quantity': quantity, 'unit': 'guest_vm_year' if product == 'aap' else 'platform_node_year',
                      'rate': _money(rate), 'native_currency': rates['currency'], 'native_annual': _money(amount),
                      'annual': _money(converted), 'currency': settings['reporting_currency'], 'issue': issue,
                      'evidence': rates['evidence'], 'version': rates['version'], 'status': 'assumed' if converted is not None else 'unpriced'})
    return {'status': 'planning_estimate' if complete else 'incomplete', 'node_counts': counts,
            'node_count_basis': basis, 'licensed_nodes': nodes, 'aap_guest_vms': next(line['quantity'] for line in lines if line['product'] == 'aap'),
            'annual': _money(total) if complete else None, 'priced_subtotal': _money(total), 'lines': lines,
            'currency': settings['reporting_currency'], 'assumptions': [
                'OVE, ACM and Portworx planning rates apply to every physical worker and management host in primary and DR; logical control-plane and infra VMs are included.',
                'AAP counts instantiated guest VMs, including DR guests; logical platform control-plane and infra nodes are excluded.',
                'These are configurable user estimates. Confirm currency, edition, support, billing units and commercial entitlement scope.']}


def _cloud_estimate(workloads, provider, settings, *, source=False):
    snapshot_id = settings.get('snapshot_id', cloud_price.SNAPSHOT_ID)
    snapshot = cloud_price.load_snapshot(snapshot_id)
    lines, mappings = [], []
    for workload in workloads:
        region = workload.get('region') if source else settings.get('region', cloud_price.DEFAULT_REGIONS[provider])
        if source:
            item = {'sku': workload.get('provider_sku'), 'region': region}
            status = 'reported' if item['sku'] and region else 'unmapped'
            mapping = {'status': status, 'item': item, 'reason': 'Source cloud SKU and region must come from inventory or billing.'}
        else:
            mapping = cloud_price.map_workload(workload, provider, region, snapshot_id)
            item = mapping.get('item', {})
        mappings.append({'workload_id': workload['id'], **mapping})
        lines.append({'line_id': workload['id'], 'provider': provider, 'region': item.get('region'),
                      'sku': item.get('sku'), 'quantity': 1, 'hours': snapshot['monthly_hours_assumption'] * 12,
                      'operating_system': workload.get('operating_system') or ('unknown' if source else 'linux'),
                      'purchase_option': workload.get('purchase_option') or ('unknown' if source else 'on_demand'),
                      'tenancy': workload.get('tenancy') or ('unknown' if source else 'shared')})
    estimate = cloud_price.price_lines(lines, snapshot_id)
    native = Decimal(estimate['priced_subtotal']) if estimate['complete'] else None
    amount, issue = _exchange(native, estimate['currency'], settings)
    return {**estimate, 'mappings': mappings, 'annual': _money(amount), 'native_currency': estimate['currency'],
            'currency': settings['reporting_currency'], 'issue': issue, 'cost_scope': 'compute_only',
            'assumptions': ['Annual runtime assumes 12 × pinned monthly hours for every selected VM; inventory power state is not a billing schedule.']}


def _source_rate(product, settings):
    custom = settings.get('source_rates', {}).get(product)
    if custom is not None:
        if not isinstance(custom, dict):
            raise ValueError('Source rate must contain rate, currency, evidence, version and as_of.')
        for key in ('evidence', 'version', 'as_of'):
            _text(custom.get(key), 'Source price ' + key)
        rate = _decimal(custom.get('rate'), 'Source annual core rate')
        return {**deepcopy(custom), 'rate': str(rate), 'currency': _currency(custom.get('currency')), 'status': 'user_estimate'}
    native = PUBLIC_REFERENCES[product]
    fx=settings.get('fx') or {}
    conversion=_decimal(fx['rate'],'Reference-price exchange rate') if fx.get('from_currency')=='EUR' and fx.get('to_currency')=='USD' else Decimal('1.10')
    return {**native, 'rate':str(Decimal(native['rate']) * conversion), 'currency':'USD',
            'native_rate':native['rate'], 'native_currency':native['currency'], 'conversion_rate':str(conversion),
            'status': 'planning_reference', 'as_of': '2026-10-15',
            'version': 'usd-planning-2026-10-17-v1', 'unit': 'physical_core_year', 'term_months': 12,
            'region': 'Germany', 'tax': 'excluding_vat', 'evidence': f'Indicative reseller reference converted to USD at {conversion} USD/EUR; editable planning estimate, not official MSRP or an NTT price.'}


def _licensing_scenarios(source, cores, target, settings):
    if source['source_type'] != 'vmware':
        return []
    product = settings.get('source_product', 'unknown')
    if product not in ('unknown', 'renewals', 'imported', 'vvf', 'vcf'):
        raise ValueError('Choose imported licences or an explicit VVF/VCF renewal comparison.')
    from .source_licensing import uses_imported, scenario, baseline, annotate_renewals, renewal_retention
    if uses_imported(source, settings):
        return [scenario(source, settings, target, lambda amount, currency: _exchange(amount, currency, settings)[0])]
    retained, _, _ = renewal_retention(cores, settings)
    scenarios = []
    for edition in baseline(source, settings)['effective_products']:
        reference = _source_rate(edition, settings)
        native_rate = Decimal(reference['rate'])
        annual_native = native_rate * cores['value'] if cores['value'] is not None else None
        annual, fx_issue = _exchange(annual_native, reference['currency'], settings)
        retained_native = native_rate * retained if retained is not None else None
        retained_annual, retained_issue = _exchange(retained_native, reference['currency'], settings)
        target_annual = Decimal(target['annual']) if target.get('annual') is not None else None
        issues = []
        if annual is None:
            issues.append(fx_issue)
        if retained_annual is None:
            issues.append('Confirm retained licensed cores and renewal/commitment scope; moving VMs does not automatically release host licences.' if retained is None else retained_issue)
        if target_annual is None:
            issues.append('Target software licence cost is incomplete.')
        savings = annual - retained_annual - target_annual if all(v is not None for v in (annual, retained_annual, target_annual)) else None
        scenarios.append({'product': edition, 'status': 'planning_estimate' if savings is not None else 'incomplete',
                          'reference': reference, 'licensed_cores': cores['value'], 'retained_licensed_cores': retained,
                          'native_source_annual': _money(annual_native), 'native_currency': reference['currency'],
                          'source_annual': _money(annual), 'retained_annual': _money(retained_annual),
                          'target_annual': _money(target_annual), 'savings_annual': _money(savings),
                          'savings_percent': _money(savings / annual * 100) if savings is not None and annual > 0 else None,
                          'currency': settings['reporting_currency'], 'issues': issues,
                          'scope': 'software_licensing_only', 'quote_ready': False})
    return annotate_renewals(scenarios, source, settings, lambda amount, currency: _exchange(amount, currency, settings)[0])


def _readiness(selected_ids, source, solution, settings):
    from .migration_readiness import assess_workloads
    return assess_workloads(selected_ids, source, solution, settings)


def _tco(settings, scenarios):
    costs = settings.get('cost_inputs', {})
    if not isinstance(costs, dict):
        raise ValueError('TCO cost inputs must be an object.')
    years = _integer(settings.get('years', 3), 'Comparison years', minimum=1, maximum=10)
    missing, subtotals, lines = [], {}, []
    for side in ('source', 'target'):
        if not isinstance(costs.get(side, {}), dict):
            raise ValueError('Source and target TCO costs must be objects keyed by cost category.')
        subtotal = Decimal(0)
        for category in TCO_CATEGORIES:
            row = costs.get(side, {}).get(category)
            amount = None
            if row is not None:
                if not isinstance(row, dict):
                    raise ValueError('Each TCO line needs annual, currency and evidence.')
                _text(row.get('evidence'), 'TCO evidence')
                amount, issue = _exchange(_decimal(row.get('annual'), category), _currency(row.get('currency')), settings)
            else:
                issue = 'Cost not supplied.'
            if amount is None:
                missing.append(side + '.' + category)
            else:
                subtotal += amount
            lines.append({'side': side, 'category': category, 'annual': _money(amount), 'issue': issue,
                          'evidence': row.get('evidence') if row else None})
        subtotals[side] = subtotal
    migration = costs.get('migration')
    migration_amount = None
    if migration is not None:
        if not isinstance(migration, dict):
            raise ValueError('Migration cost needs one_time, currency and evidence.')
        _text(migration.get('evidence'), 'Migration cost evidence')
        migration_amount, _ = _exchange(_decimal(migration.get('one_time'), 'Migration cost'), _currency(migration.get('currency')), settings)
    if migration_amount is None:
        missing.append('migration.one_time')
    results = []
    for scenario in scenarios:
        complete = not missing and scenario['status'] == 'planning_estimate'
        before = (subtotals['source'] + Decimal(scenario['source_annual'])) * years if complete else None
        after = (subtotals['target'] + Decimal(scenario['target_annual']) + Decimal(scenario['retained_annual'])) * years + migration_amount if complete else None
        net = before - after if complete else None
        annual_savings = subtotals['source'] + Decimal(scenario['source_annual']) - subtotals['target'] - Decimal(scenario['target_annual']) - Decimal(scenario['retained_annual']) if complete else None
        results.append({'product': scenario['product'], 'source_total': _money(before), 'target_total': _money(after),
                        'savings': _money(net), 'roi_percent': _money(net / migration_amount * 100) if complete and migration_amount > 0 else None,
                        'payback_months': _money(migration_amount / annual_savings * 12) if complete and annual_savings > 0 else None,
                        'status': 'planning_estimate' if complete else 'incomplete'})
    if not scenarios:
        missing.append('comparable_source_and_target_baseline')
    return {'status': 'planning_estimate' if results and all(r['status'] == 'planning_estimate' for r in results) else 'incomplete',
            'years': years, 'currency': settings['reporting_currency'], 'missing_inputs': missing,
            'source_priced_subtotal': _money(subtotals['source']), 'target_priced_subtotal': _money(subtotals['target']),
            'migration_one_time': _money(migration_amount), 'lines': lines, 'scenarios': results,
            'note': 'Undiscounted cash-flow scenario. Unknown costs are not zero; explicit zero costs require evidence. No tax or inflation is inferred.'}


def assess(source_estate, target_solution=None, settings=None, confirmations=None) -> Assessment:
    source = _verified_estate(source_estate)
    if settings is not None and not isinstance(settings, dict):
        raise ValueError('Migration settings must be an object.')
    settings = deepcopy(settings or {})
    if 'use_planning_defaults' in settings and type(settings['use_planning_defaults']) is not bool:
        raise ValueError('Planning defaults must be enabled or disabled explicitly.')
    if settings.get('comparison_scope', 'full_tco') not in ('full_tco', 'platform_licensing'):
        raise ValueError('Choose platform licensing or full TCO as the comparison scope.')
    settings.setdefault('reporting_currency', 'USD')
    settings.setdefault('source_product', 'unknown')
    settings.setdefault('source_vcenter_separate', False)
    if settings['source_product'] not in ('unknown', 'renewals', 'imported', 'vvf', 'vcf'):
        raise ValueError('Choose imported licences or an explicit VVF/VCF renewal comparison.')
    if 'source_inventory_evidence' in settings:
        _text(settings['source_inventory_evidence'], 'Source licence quantity evidence')
    if 'source_vcenter_separate' in settings and type(settings['source_vcenter_separate']) is not bool:
        raise ValueError('Separate vCenter maintenance must be true or false.')
    if settings.get('source_retention') is not None and settings['source_retention'] not in ('all', 'none'):
        raise ValueError('Choose whether all imported source licences are retained or retired.')
    settings.setdefault('include_powered_off', True)
    settings.setdefault('target_rates', deepcopy(DEFAULT_TARGET_RATES))
    _currency(settings['reporting_currency'])
    target = settings.get('target', 'ntt_dpc')
    if target not in TARGETS:
        raise ValueError('Choose NTT shared, NTT DPC, AWS, Azure or GCP. VMware is a source only.')
    settings['target'] = target
    if 'management_host_count' in settings:
        _integer(settings['management_host_count'], 'Management host count', minimum=2, maximum=32)
    for key in ('source_rates', 'target_rates'):
        if not isinstance(settings.get(key, {}), dict):
            raise ValueError(key + ' must be an object.')
    settings['target_rates'] = {**DEFAULT_TARGET_RATES, **settings['target_rates']}
    for field in ('include_powered_off', 'consolidate_clusters'):
        if field in settings and type(settings[field]) is not bool:
            raise ValueError(field + ' must be true or false.')
    known_ids = {workload['id'] for workload in source['workloads']}
    selected_ids = settings.get('selected_workload_ids')
    if selected_ids is None:
        selected_ids = [w['id'] for w in source['workloads'] if settings.get('include_powered_off', True) or str(w.get('power_state')).lower() != 'poweredoff']
    if (not isinstance(selected_ids, list) or not selected_ids or any(not isinstance(i, str) for i in selected_ids)
            or len(selected_ids) != len(set(selected_ids)) or not set(selected_ids) <= known_ids):
        raise ValueError('Select unique workloads present in the source inventory.')
    selected = [w for w in source['workloads'] if w['id'] in set(selected_ids)]
    settings['selected_workload_ids'] = selected_ids
    hosts, discrepancies, cores = _core_inventory(source, confirmations, planning=settings.get('use_planning_defaults') is True)
    if target_solution is not None:
        expected = 'openshift_virtualization' if target.startswith('ntt_') else target
        if target_solution.get('platform', 'openshift_virtualization') != expected:
            raise ValueError('The candidate target platform does not match the migration assessment target.')
    target_cost = _dpc_licensing(selected, target_solution, settings) if target == 'ntt_dpc' else {
        'status': 'incomplete', 'annual': None, 'currency': settings['reporting_currency'], 'lines': [],
        'assumptions': ['NTT shared pricing requires an approved catalog and exact service scope.'] if target == 'ntt_shared' else []}
    cloud_estimate = _cloud_estimate(selected, target, settings) if target in cloud_price.PROVIDERS else None
    source_cloud = _cloud_estimate(source['workloads'], source['source_type'], settings, source=True) if source['source_type'] in cloud_price.PROVIDERS else None
    scenarios = _licensing_scenarios(source, cores, target_cost, settings)
    workloads = _readiness(set(selected_ids), source, target_solution, settings)
    scoped = [w for w in workloads if w['in_scope']]
    issues = list(discrepancies)
    platform_findings = [dict(zone=zone, **finding) for zone, finding in (target_solution or {}).get('management', {}).get('management_placement', {}).items()
                         if finding.get('status') != 'satisfied']
    issues.extend(finding.get('finding', 'Platform management topology needs review.') for finding in platform_findings)
    if cores['value'] is None and source['source_type'] == 'vmware':
        issues.append('Source physical cores need inventory reconciliation before a VMware licence total can be calculated.')
    if len(selected) != len(source['workloads']):
        issues.append('Partial migration: remaining workloads and host licences remain in the source estate; confirm retirement and commitment terms.')
    from .migration_readiness import summarize
    from .migration_economics import licensing_benefit
    licensing_only = settings.get('comparison_scope') == 'platform_licensing'
    comparison_assumptions = []
    if settings.get('use_planning_defaults'):
        from .migration_economics import calculate
        tco = calculate(source, target_solution, settings, cores, licensing_only=licensing_only)
        scenarios = tco.pop('_licensing_scenarios')
        target_cost = tco.pop('_target_licensing') or target_cost
        comparison_assumptions = tco['assumptions']
    elif not licensing_only:
        tco = _tco(settings, scenarios)
    if cores.get('status') == 'assumed_reported':
        note = f"Planning uses {cores['value']} reported physical cores; socket/core arithmetic and cluster totals agree, but CPU model labels differ. Confirm installed hardware before a renewal commitment."
        for scenario in scenarios:
            scenario.setdefault('assumptions', []).append(note)
    if licensing_only:
        tco = {'status': 'not_requested', 'mode': 'platform_licensing', 'currency': settings['reporting_currency'],
               'missing_inputs': [], 'scenarios': [], 'note': 'Only platform licensing is compared. Non-licensing costs are assumed comparable and remain in the BoM.'}
    benefit = licensing_benefit(scenarios, target_cost, settings, comparison_assumptions)
    from .source_licensing import baseline
    source_inventory_bom = next((row['source_inventory_bom'] for row in scenarios if 'source_inventory_bom' in row), None)
    return {'version': VERSION, 'quote_ready': False, 'settings': settings,
            'source': {'source_type': source['source_type'], 'fingerprint': source['fingerprint'], 'summary': source['summary'],
                       'selected_summary': workload_summary(selected), 'hosts': hosts, 'clusters': source['clusters'],
                       'storage_inventory': deepcopy(source.get('storage_inventory')),
                       'license_inventory': deepcopy(source.get('license_inventory')),
                       'discrepancies': discrepancies, 'core_count': cores, 'cloud_estimate': source_cloud},
            'target': {'target': target, 'node_counts': target_cost.get('node_counts'), 'licensing': target_cost, 'cloud_estimate': cloud_estimate},
            'workloads': workloads, 'readiness': summarize(workloads, platform_findings),
            'licensing': {'scenarios': scenarios, 'target': target_cost, 'currency': settings['reporting_currency'], 'benefit': benefit,
                          'baseline': baseline(source, settings), 'source_inventory_bom': deepcopy(source_inventory_bom)},
            'tco': tco, 'issues': issues,
            'assumptions': ['Inventory allocations are not utilization measurements or proof of migration compatibility.',
                            'Imported licences describe the source estate. Explicit VVF/VCF renewal comparisons are alternatives, never target SKUs.',
                            'Public references and user estimates do not establish approved prices, contract release or quote readiness.']}
