"""Source-only licence inventory pricing, independent of target catalogue SKUs."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import re

from .source_license_prices import LEGACY_PRICES, VERSION


def product_for(name):
    name = str(name or '').lower()
    if 'vsphere foundation' in name or re.search(r'\bvvf\b', name):
        return 'vvf'
    if 'cloud foundation' in name or re.search(r'\bvcf\b', name):
        return 'vcf'
    if 'vcenter' in name and 'standard' in name:
        return 'vcenter_standard'
    if 'vsphere' in name and 'enterprise plus' in name:
        return 'vsphere_enterprise_plus'
    if 'vsphere' in name and 'standard' in name:
        return 'vsphere_standard'
    if 'vsan' in name:
        return 'vsan'
    return 'unmapped'


def baseline(source, settings):
    """Resolve the comparison without rewriting the installed inventory or user choice."""
    requested = settings.get('source_product', 'unknown')
    rows = source.get('license_inventory', {}).get('licenses', [])
    products = [product_for(row.get('name')) for row in rows]
    legacy = source.get('source_type') == 'vmware' and set(products) == {'vsphere_enterprise_plus', 'vcenter_standard'} and all(
        product in ('vsphere_enterprise_plus', 'vcenter_standard') and
        re.sub(r'[^a-z]', '', str(row.get('metric') or '').lower()) in (
            {'cpupackage', 'cpu', 'processor', 'socket'} if product == 'vsphere_enterprise_plus' else {'server', 'instance'})
        for row, product in zip(rows, products))
    imported = requested == 'imported' or requested == 'unknown' and bool(rows)
    from .source_license_allocation import reconcile
    overlapping = len(set(products) & {'vvf', 'vcf'}) > 1 and reconcile(source)['status'] != 'reported_disjoint'
    automatic_renewal = requested == 'unknown' and overlapping and settings.get('use_planning_defaults') is True
    kind = 'legacy_renewal' if legacy else 'renewal_comparison' if automatic_renewal else 'imported_inventory' if imported else 'renewal_comparison'
    effective = [requested] if requested in ('vvf', 'vcf') else ['imported'] if kind == 'imported_inventory' else ['vvf', 'vcf']
    return {'kind': kind, 'requested_product': requested, 'effective_products': effective,
            'note': ('Overlapping VVF and VCF records are retained as source evidence. Compare separate renewal scenarios on the same reported physical cores; the products are never added together.' if automatic_renewal else
                     'Installed per-CPU vSphere Enterprise Plus and vCenter remain inventory context. Future costs compare VVF or VCF annual per-core renewals; the alternatives are not added together. Historical purchase and support values are excluded.'
                     if legacy else 'Price the reported installed entitlement scope; inventory is not a customer invoice.' if imported else
                     'VVF and VCF are alternative forward-looking renewal comparisons, not an assertion of current contract spend.')}


def uses_imported(source, settings):
    return baseline(source, settings)['kind'] == 'imported_inventory'


def annotate_renewals(scenarios, source, settings, exchange):
    basis = baseline(source, settings)
    inventory = None
    if basis['kind'] == 'legacy_renewal':
        inventory = {**build_bom(source, settings, exchange), 'purpose': 'source_evidence', 'included_in_future_costs': False}
    for row in scenarios:
        row.update(basis='forward_renewal', label=row['product'].upper() + ' renewal comparison')
        row.setdefault('assumptions', []).append(basis['note'])
        if inventory is not None:
            row['source_inventory_bom'] = deepcopy(inventory)
    return scenarios


def renewal_retention(cores, settings, *, planning=False, partial=False):
    from .migration import _integer, _text
    specified = settings.get('retained_licensed_cores')
    if specified is not None:
        _integer(specified, 'Retained licensed cores')
        if 0 < specified < 16:
            raise ValueError('Retained licensed cores must be zero or at least 16, the minimum per retained CPU.')
        retention = settings.get('source_retention')
        if (retention == 'none' and specified != 0 or
                retention == 'all' and cores['value'] is not None and specified != cores['value']):
            raise ValueError('Source retirement and retained licensed cores disagree. Choose one consistent retained licence scope.')
    if settings.get('source_retention') is not None:
        evidence = _text(settings.get('retention_evidence'), 'Retirement evidence')
        value = cores['value'] if settings['source_retention'] == 'all' else 0
        provenance = 'manual'
    elif specified is not None:
        value = specified
        evidence = _text(settings.get('retention_evidence'), 'Retirement evidence')
        provenance = 'manual'
    else:
        value = (cores['value'] if partial else 0) if planning else None
        provenance = 'default'
        evidence = ('Partial migration conservatively retains all source host subscriptions; no host release inferred.' if partial else
                    'Full-scope planning assumes source hosts retire at renewal; contract release and timing are not confirmed.') if planning else 'Source retirement scope requires evidence.'
    if cores['value'] is not None and value is not None and value > cores['value']:
        raise ValueError('Retained licensed cores cannot exceed the source baseline.')
    return value, provenance, evidence


def build_bom(source, settings, exchange):
    """Price reported entitlements; never infer contract quantity from VM counts."""
    from .migration import _money, _source_rate, _text
    from .source_license_allocation import reconcile
    rows = source.get('license_inventory', {}).get('licenses', [])
    products = [product_for(row.get('name')) for row in rows]
    bundles = set(products) & {'vvf', 'vcf'}
    evidence = settings.get('source_inventory_evidence')
    if evidence is not None:
        evidence = _text(evidence, 'Source licence quantity evidence')
    issues, lines = [], []
    assumptions = [
        'Imported total entitlements are assumed maintained quantities; used capacity is shown separately. RVTools is not an invoice.',
        'Perpetual purchase values are historical references and are excluded from recurring savings.',
        'Historical support estimates are not available current renewal offers. Replace with contracted costs.',
        'Full migration assumes retirement at renewal; partial migration conservatively retains all source licence costs.',
    ]
    if not rows:
        issues.append('No source licences were imported. Import vLicense or choose an explicit VVF/VCF renewal scenario.')
    mixed = len(bundles) > 1 or bool(bundles and any(p.startswith('vsphere_') for p in products))
    duplicate = any(count > 1 for product, count in Counter(products).items() if product != 'unmapped')
    allocation = reconcile(source)
    if ((mixed and allocation['status'] != 'reported_disjoint') or duplicate) and not evidence:
        issues.append('Confirm that the imported licence quantities are separately maintained: multiple products or records may cover the same hosts. Add quantity evidence or choose one renewal comparison.')
    if allocation['status'] == 'reported_disjoint':
        assumptions.append(allocation['evidence'])
    if bundles and settings.get('source_vcenter_separate') and not evidence:
        issues.append('Provide quantity evidence for vCenter maintenance outside the imported bundle.')
    if evidence:
        assumptions.append('User-confirmed maintained licence quantities: ' + evidence)
    for index, (row, product) in enumerate(zip(rows, products)):
        metric = re.sub(r'[^a-z]', '', str(row.get('metric') or '').lower())
        total, used = row.get('total'), row.get('used')
        quantity = Decimal(str(total)) if type(total) in (int, float) else None
        if quantity is not None and (not quantity.is_finite() or quantity < 0 or quantity != quantity.to_integral_value()):
            quantity = None
        item_issues = []
        reference = {'version': VERSION, 'as_of': '2026-10-16', 'evidence': 'No matching source price reference.'}
        annual_rate = replacement_rate = None
        annual_currency = replacement_currency = None
        replacement_reference = None
        basis, unit = 'unpriced', row.get('metric') or 'unknown'
        included_in = None
        if product in bundles and metric in ('cpucore', 'core', 'cores', 'physicalcore'):
            reference = _source_rate(product, {**settings, 'source_rates': {}})
            annual_rate, annual_currency = Decimal(reference['rate']), reference['currency']
            basis, unit = 'subscription', 'physical core'
        elif product in LEGACY_PRICES and metric in ({'cpupackage', 'cpu', 'processor', 'socket'} if product.startswith('vsphere_') else {'server', 'instance'}):
            price = LEGACY_PRICES[product]
            annual_rate, annual_currency = Decimal(price['annual_rate']), price['annual_currency']
            replacement_rate, replacement_currency = Decimal(price['replacement_rate']), price['replacement_currency']
            reference, replacement_reference = deepcopy(price['reference']), deepcopy(price['replacement_reference'])
            basis, unit = 'legacy_support', 'CPU licence (up to 32 cores)' if product.startswith('vsphere_') else 'server instance'
        # Bundle components are visible; their rights are not a second subscription.
        if bundles and ((product == 'vcenter_standard' and metric in ('server', 'instance') and not settings.get('source_vcenter_separate')) or (product == 'vsan' and 'vcf' in bundles and
                ('includ' in str(row.get('notes', '')).lower() or 'percore' in str(row.get('total_text', '')).lower().replace(' ', '')))):
            basis, included_in = 'included', '/'.join(sorted(bundles)) if product == 'vcenter_standard' else 'vcf'
            annual_rate = replacement_rate = Decimal(0)
            annual_currency = replacement_currency = settings['reporting_currency']
            reference = {'version': VERSION, 'as_of': '2026-10-16',
                'url': 'https://knowledge.broadcom.com/external/article/319282',
                'evidence': 'Assumed covered by the imported bundle; validate entitlement scope. No additional charge.'}
        elif basis == 'unpriced':
            item_issues.append('Product or licence metric has no matching price reference; do not substitute VVF/VCF automatically.')
        if quantity is None and basis != 'included':
            item_issues.append('A whole-number total entitlement quantity is required.')
        if quantity is not None and type(used) in (int, float) and Decimal(str(used)) > quantity:
            item_issues.append('Reported used capacity exceeds total entitlements; reconcile this licence quantity.')
        annual = exchange(annual_rate * quantity, annual_currency) if annual_rate is not None and quantity is not None else None
        replacement = exchange(replacement_rate * quantity, replacement_currency) if replacement_rate is not None and quantity is not None else None
        if basis == 'included':
            annual = replacement = Decimal(0)
        if annual is None and not item_issues:
            item_issues.append('A reporting-currency exchange rate is required.')
        if item_issues:
            issues.extend(f"{row.get('name', 'Source licence')}: {message}" for message in item_issues)
        lines.append({'id': f'license-{index + 1}', 'product': product, 'label': row.get('name', 'Unknown licence'),
            'reported_metric': row.get('metric'), 'reported_total': total, 'reported_used': used,
            'reported_total_text': row.get('total_text'), 'expiry': row.get('expiry'),
            'source_sheet': row.get('source_sheet'), 'source_row': row.get('source_row'),
            'quantity': int(quantity) if quantity is not None else None, 'unit': unit, 'cost_basis': basis,
            'annual_rate': str(annual_rate) if annual_rate is not None else None, 'annual_rate_currency': annual_currency,
            'annual': _money(annual), 'replacement_rate': str(replacement_rate) if replacement_rate is not None else None,
            'replacement_currency': replacement_currency, 'replacement_value': _money(replacement),
            'status': 'incomplete' if item_issues else 'included' if basis == 'included' else 'planning_estimate',
            'issues': item_issues, 'reference': reference, 'replacement_reference': replacement_reference,
            'included_in': included_in})
    subtotal = sum((Decimal(line['annual']) for line in lines if line['annual'] is not None), Decimal(0))
    legacy = [line for line in lines if line['cost_basis'] == 'legacy_support']
    replacement = sum((Decimal(line['replacement_value']) for line in legacy if line['replacement_value'] is not None), Decimal(0))
    return {'version': VERSION, 'status': 'incomplete' if issues else 'planning_estimate',
        'currency': settings['reporting_currency'], 'annual': _money(subtotal) if not issues else None,
        'priced_subtotal': _money(subtotal),
        'replacement_value': _money(replacement) if all(line['replacement_value'] is not None for line in legacy) else None,
        'lines': lines, 'issues': issues, 'assumptions': assumptions, 'allocation': allocation}


def scenario(source, settings, target, exchange, *, planning=False):
    from .migration import _money, _integer, _text
    bom = build_bom(source, settings, exchange)
    annual = Decimal(bom['annual']) if bom['annual'] is not None else None
    destination = Decimal(target['annual']) if target and target.get('annual') is not None else None
    partial = len(settings.get('selected_workload_ids', [])) != len(source['workloads'])
    retention = settings.get('source_retention')
    if retention is not None:
        _text(settings.get('retention_evidence'), 'Source licence retirement evidence')
        retained = annual if retention == 'all' else Decimal(0)
        bom['assumptions'].append('Explicit source licence retirement: ' + retention + '. ' + settings['retention_evidence'])
    elif settings.get('retained_licensed_cores') is not None:
        cores = _integer(settings['retained_licensed_cores'], 'Retained licensed cores')
        _text(settings.get('retention_evidence'), 'Source licence retirement evidence')
        retained = annual if cores else Decimal(0)
        bom['assumptions'].append('An existing retained-core commitment conservatively retains all imported licence costs; zero cores assumes complete source retirement. ' + settings['retention_evidence'])
    else:
        retained = annual if partial else Decimal(0) if planning else None
    issues = list(bom['issues'])
    if retained is None:
        issues.append('Confirm source retirement or use the disclosed planning retirement assumption.')
    if destination is None:
        issues.append('Target software licence cost is incomplete.')
    savings = annual - destination - retained if all(v is not None for v in (annual, destination, retained)) else None
    return {'product': 'imported', 'label': 'Reported VCF + VVF mix' if bom['allocation']['status'] == 'reported_disjoint' else 'Imported licences', 'source_bom': bom,
        'status': 'planning_estimate' if savings is not None else 'incomplete',
        'source_annual': _money(annual), 'target_annual': _money(destination), 'retained_annual': _money(retained),
        'savings_annual': _money(savings), 'savings_percent': _money(savings / annual * 100) if savings is not None and annual > 0 else None,
        'currency': settings['reporting_currency'], 'issues': issues, 'assumptions': bom['assumptions'],
        'scope': 'software_licensing_only', 'quote_ready': False}
