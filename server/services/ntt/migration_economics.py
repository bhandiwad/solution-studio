"""Versioned, opt-in annualized planning economics; never a quote or an approval."""
from copy import deepcopy
from decimal import Decimal
import re

VERSION = 'migration-economics-2026-10-15-v1'
DEFAULTS = {
    'source_host_annual': 6600, 'source_vm_annual': 180,
    'storage_tb_annual': 240, 'network_vm_annual': 360,
    'backup_tb_annual': 180, 'operations_vm_annual': 600,
    'migration_vm_one_time': 350, 'migration_tb_one_time': 150,
    'migration_fixed_one_time': 5000, 'usd_per_eur': '1.10', 'inr_per_usd': 84,
}
PLATFORM_IDS = {'dpc-ove', 'dpc-acm', 'dpc-portworx', 'dpc-aap'}


def _planning_licences(source, solution, settings, cores, exchange, record):
    """The same conversion policy prices the headline and every subscription line."""
    from .migration import _decimal, _integer, _text, _money, _source_rate, _dpc_licensing
    currency = settings['reporting_currency']
    selected = set(settings['selected_workload_ids'])
    selected_rows = [w for w in source['workloads'] if w['id'] in selected]
    target = None
    if settings['target'] == 'ntt_dpc':
        target = _dpc_licensing(selected_rows, solution, {**settings, 'reporting_currency': 'USD'})
        target['currency'] = currency
        for line in target['lines']:
            value = exchange(Decimal(line['native_annual']), line['native_currency']) if line['native_annual'] is not None else None
            line.update(annual=_money(value), currency=currency,
                        issue=None if value is not None else 'Target subscription quantity is unknown.')
        subtotal = sum((Decimal(line['annual']) for line in target['lines'] if line['annual'] is not None), Decimal(0))
        complete = all(line['annual'] is not None for line in target['lines'])
        target.update(annual=_money(subtotal) if complete else None, priced_subtotal=_money(subtotal),
                      status='planning_estimate' if complete else 'incomplete')
    target_annual = Decimal(target['annual']) if target and target['annual'] is not None else None
    from .source_licensing import uses_imported, scenario, baseline, annotate_renewals, renewal_retention
    if source['source_type'] == 'vmware' and uses_imported(source, settings):
        result = scenario(source, settings, target, exchange, planning=True)
        record('source.imported_licences', 'Imported source licences',
               Decimal(result['source_annual']) if result['source_annual'] is not None else None,
               currency + '/year', 'Imported total entitlements × matched annual support or subscription reference',
               'catalog', 'Historical perpetual support is a planning reference, not a current renewal offer. Purchase value is excluded.')
        return [result], target
    partial = len(selected) != len(source['workloads'])
    retained, provenance, retention_evidence = renewal_retention(cores, settings, planning=True, partial=partial)
    record('source.retained_licensed_cores', 'Retained source licensed cores', Decimal(retained) if retained is not None else None,
           'physical cores', 'Explicit retained cores, else all source cores for partial migration and zero for planned full retirement',
           provenance, retention_evidence)
    if source['source_type'] != 'vmware':
        return [], target
    editions = baseline(source, settings)['effective_products']
    scenarios = []
    for product in editions:
        reference = _source_rate(product, settings)
        if reference.get('conversion_rate'):
            record('fx.reference.'+product, 'Reference price conversion', Decimal(reference['conversion_rate']), 'USD/EUR', 'Published EUR unit price × planning conversion rate', 'default', reference['evidence'], reference['version'])
        native = Decimal(reference['rate']) * cores['value'] if cores['value'] is not None else None
        annual = exchange(native, reference['currency'])
        retained_annual = exchange(Decimal(reference['rate']) * retained, reference['currency']) if retained is not None else None
        savings = annual - retained_annual - target_annual if all(v is not None for v in (annual, retained_annual, target_annual)) else None
        issues = []
        if annual is None: issues.append('Source physical cores need evidence before calculating the subscription baseline.')
        if retained_annual is None: issues.append('Retained source subscription scope is unknown.')
        if target_annual is None: issues.append('Target platform subscription pricing is incomplete.')
        scenarios.append({'product': product, 'status': 'planning_estimate' if savings is not None else 'incomplete',
            'reference': reference, 'licensed_cores': cores['value'], 'retained_licensed_cores': retained,
            'native_source_annual': _money(native), 'native_currency': reference['currency'],
            'source_annual': _money(annual), 'retained_annual': _money(retained_annual), 'target_annual': _money(target_annual),
            'savings_annual': _money(savings), 'savings_percent': _money(savings / annual * 100) if savings is not None and annual > 0 else None,
            'currency': currency, 'issues': issues, 'scope': 'software_licensing_only', 'quote_ready': False,
            'assumptions': [f'Retained source physical cores: {retained if retained is not None else "unknown"}. ' + retention_evidence,
                            'Target uses undiscounted subscription catalog rates. Requested discounts belong to the quote.']})
    return annotate_renewals(scenarios, source, settings, exchange), target


def licensing_benefit(scenarios, target, settings, assumptions=()):
    """Project published annual licence amounts; equal infrastructure is not free infrastructure."""
    from .migration import _money
    currency = settings['reporting_currency']
    applicable = settings['target'] == 'ntt_dpc' and bool(scenarios)
    note = ('Storage, hardware, network, backup, managed services, operations, guest licences and security appliances '
            'are assumed comparable on both sides for this comparison. Their costs are excluded, not zero; the BoM and quote remain unchanged.')
    references = [deepcopy(row) for row in assumptions if row['key'].startswith('fx.') or row['key'] == 'source.retained_licensed_cores']
    if not references:
        fx = settings.get('fx')
        if fx:
            references.append({'key': 'fx.explicit', 'label': 'Exchange rate', 'value': str(fx['rate']),
                'unit': fx['to_currency'] + '/' + fx['from_currency'], 'provenance': 'manual',
                'version': fx.get('version'), 'evidence': fx.get('evidence'), 'formula': 'Native amount × supplied rate'})
        if settings.get('retained_licensed_cores') is not None:
            references.append({'key': 'source.retained_licensed_cores', 'label': 'Retained source licensed cores',
                'value': str(settings['retained_licensed_cores']), 'unit': 'physical cores', 'provenance': 'manual',
                'version': 'explicit-input', 'evidence': settings.get('retention_evidence'), 'formula': 'Explicit retained subscription scope'})
    components = [{key: line.get(key) for key in ('product', 'quantity', 'unit', 'rate', 'native_currency', 'native_annual', 'annual', 'currency')}
                  for line in (target or {}).get('lines', [])] if applicable else []
    results = []
    for scenario in scenarios if applicable else []:
        amounts = {key: Decimal(scenario[key]) if scenario.get(key) is not None else None
                   for key in ('source_annual', 'target_annual', 'retained_annual')}
        source, destination, retained = (amounts[key] for key in ('source_annual', 'target_annual', 'retained_annual'))
        complete = scenario['status'] == 'planning_estimate' and all(value is not None for value in amounts.values())
        savings = source - destination - retained if complete else None
        status = 'planning_estimate' if complete else 'incomplete'
        def projection(years):
            return {'years': years, 'status': status, 'source_total': _money(source * years) if source is not None else None,
                    'target_total': _money(destination * years) if destination is not None else None,
                    'retained_total': _money(retained * years) if retained is not None else None,
                    'target_plus_retained_total': _money((destination + retained) * years) if destination is not None and retained is not None else None,
                    'savings_total': _money(savings * years) if savings is not None else None}
        rows = []
        for year in range(1, 6):
            values = projection(year)
            rows.append({'year': year, **{key: _money(value) for key, value in amounts.items()}, 'savings_annual': _money(savings),
                         'source_cumulative': values['source_total'], 'target_cumulative': values['target_total'],
                         'retained_cumulative': values['retained_total'], 'target_plus_retained_cumulative': values['target_plus_retained_total'],
                         'savings_cumulative': values['savings_total']})
        results.append({'product': scenario['product'], 'status': status, 'currency': currency,
                        **{key: deepcopy(scenario[key]) for key in ('label', 'basis', 'source_bom', 'source_inventory_bom') if key in scenario},
                        **{key: _money(value) for key, value in amounts.items()}, 'savings_annual': _money(savings),
                        'savings_percent': _money(savings / source * 100) if savings is not None and source > 0 else None,
                        'issues': deepcopy(scenario.get('issues', [])), 'assumptions': deepcopy(scenario.get('assumptions', [])),
                        'assumption_references': references, 'horizons': [projection(3), projection(5)], 'yearly': rows})
    return {'version': 'licensing-benefit-v1', 'scope': 'platform_licensing', 'currency': currency,
            'basis': 'list_planning_rates', 'non_licensing_assumption': 'equal', 'non_licensing_assumption_note': note,
            'included': ['OVE', 'ACM', 'Portworx', 'AAP'],
            'excluded': ['storage', 'hardware', 'network', 'backup_dr', 'managed_services', 'operations', 'guest_licences', 'security_appliances', 'migration_one_time'],
            'status': ('planning_estimate' if all(s['status'] == 'planning_estimate' for s in results) else 'incomplete') if applicable else 'not_applicable',
            'issues': [] if applicable else ['A comparable VMware-to-NTT DPC platform subscription scope is not mapped for this source and target.'],
            'target_components': components, 'assumption_references': references, 'scenarios': results, 'quote_ready': False}


def calculate(source, solution, settings, cores, *, licensing_only=False):
    """Use explicit overrides, then the candidate BoM, then disclosed defaults."""
    from .migration import (_decimal, _integer, _text, _currency, _money,
                            _source_rate, _dpc_licensing, TCO_CATEGORIES)
    from .domain import price
    from .catalog import items_for

    raw = settings.get('planning_economics', {})
    if licensing_only and isinstance(raw, dict):
        raw = {key: value for key, value in raw.items() if key in ('usd_per_eur', 'inr_per_usd', 'version')}
    if not isinstance(raw, dict) or set(raw) - (set(DEFAULTS) | {'version'}):
        raise ValueError('Unsupported planning economics inputs.')
    if raw.get('version', VERSION) != VERSION:
        raise ValueError('Refresh the planning economics version before recalculating.')
    rates = {key: _decimal(raw.get(key, value), key) for key, value in DEFAULTS.items()}
    if not rates['usd_per_eur'] or not rates['inr_per_usd']:
        raise ValueError('Planning exchange rates must be greater than zero.')
    currency = _currency(settings['reporting_currency'])
    years = 3 if licensing_only else _integer(settings.get('years', 3), 'Comparison years', minimum=1, maximum=10)
    assumptions, lines, missing = [], [], []
    seen_assumptions = set()

    def record(key, label, value, unit, formula, provenance, evidence, version=VERSION):
        if key in seen_assumptions:
            return
        seen_assumptions.add(key)
        displayed = format(value, '.8f') if key.startswith('fx.') and value is not None else _money(value)
        assumptions.append({'key': key, 'label': label, 'value': displayed, 'unit': unit,
                            'formula': formula, 'provenance': provenance, 'version': version, 'evidence': evidence})

    fx = settings.get('fx')
    if fx is not None:
        if not isinstance(fx, dict):
            raise ValueError('FX evidence must be an object.')
        fx_from = _currency(fx.get('from_currency')); fx_to = _currency(fx.get('to_currency'))
        fx_rate = _decimal(fx.get('rate'), 'Exchange rate')
        if not fx_rate or fx_from == fx_to:
            raise ValueError('Exchange rates need distinct currencies and a positive rate.')
        for field in ('evidence', 'as_of', 'version'):
            _text(fx.get(field), 'FX ' + field)

    def exchange(amount, native):
        if amount is None:
            return None
        _currency(native)
        if native == currency:
            return amount
        if fx and (native, currency) in ((fx_from, fx_to), (fx_to, fx_from)):
            rate = fx_rate if native == fx_from else 1 / fx_rate
            record('fx.' + native + '.' + currency, 'Exchange rate', rate, currency + '/' + native,
                   'Native amount × exchange rate', 'manual', fx['evidence'], fx['version'])
        else:
            usd_value = {'USD': Decimal(1), 'EUR': rates['usd_per_eur'], 'INR': 1 / rates['inr_per_usd']}
            rate = usd_value[native] / usd_value[currency]
            record('fx.' + native + '.' + currency, 'Planning exchange rate', rate, currency + '/' + native,
                   'USD per EUR and INR per USD cross-rate',
                   'manual' if any(key in raw for key in ('usd_per_eur', 'inr_per_usd')) else 'default',
                   'Scenario conversion assumption, not a current market or approved treasury rate.')
        return amount * rate

    if licensing_only:
        scenarios, target = _planning_licences(source, solution, settings, cores, exchange, record)
        return {'_licensing_scenarios': scenarios, '_target_licensing': target, 'assumptions': assumptions}

    costs = settings.get('cost_inputs', {})
    if not isinstance(costs, dict) or set(costs) - {'source', 'target', 'migration'}:
        raise ValueError('TCO cost inputs must contain source, target and migration costs only.')
    for side in ('source', 'target'):
        if not isinstance(costs.get(side, {}), dict) or set(costs.get(side, {})) - set(TCO_CATEGORIES):
            raise ValueError('Unsupported ' + side + ' TCO cost category.')

    def amount(side, category, default, formula, provenance, evidence):
        override = costs.get(side, {}).get(category)
        if override is not None:
            if not isinstance(override, dict):
                raise ValueError('Each TCO line needs annual, currency and evidence.')
            evidence = _text(override.get('evidence'), 'TCO evidence')
            value = exchange(_decimal(override.get('annual'), category), _currency(override.get('currency')))
            provenance = 'manual'; formula = 'Explicit annual category override'
        else:
            value = default
        key = side + '.' + category
        if value is None:
            missing.append(key)
        record(key, side.title() + ' ' + category.replace('_', ' '), value, currency + '/year', formula, provenance, evidence)
        lines.append({'side': side, 'category': category, 'annual': _money(value),
                      'issue': 'Cost not supplied or incomplete.' if value is None else None,
                      'evidence': evidence, 'provenance': provenance, 'formula': formula})
        return value

    target_book = items_for(solution.get('pricebook')) if solution else {}
    bom = price(solution) if solution else {'complete': False, 'lines': [], 'monthly': 0, 'setup': 0,
                                           'currency': currency, 'pricebook': None, 'unpriced_nodes': []}
    nodes = {node['id']: node for node in (solution or {}).get('nodes', [])}
    categories = {key: Decimal(0) for key in TCO_CATEGORIES}
    platform = Decimal(0); unclassified = []
    def category_for(item):
        family = item.get('family', '')
        group = item.get('category', '')
        if family.startswith('compute') or group == 'Compute': return 'hardware'
        if family == 'backup' or group == 'Protection': return 'backup_dr'
        if family.startswith('storage') or group == 'Storage': return 'storage'
        if family in ('os_licence', 'db_licence') or group == 'Licenses': return 'guest_licences'
        if family == 'managed_service' or group == 'Managed Services': return 'managed_services'
        if family in ('network', 'security') or group in ('Network', 'Security'): return 'network_security'
        return None
    for line in bom['lines']:
        if line['one_time']:
            continue
        node = nodes[line['node']]; item = target_book.get(node['sku'], {})
        annual = Decimal(str(line['total'])) * 12
        if node['sku'] in PLATFORM_IDS:
            platform += annual
            continue
        category = category_for(item)
        if category is None:
            unclassified.append(line['node'])
            continue
        categories[category] += annual
    incomplete_categories = set()
    for entry in bom['unpriced_nodes']:
        node = nodes[entry['id']]
        category = category_for(target_book.get(node['sku'], {}))
        if category is None:
            category = {'app': 'hardware', 'database': 'guest_licences', 'service_host': 'hardware',
                        'storage': 'storage', 'backup': 'backup_dr', 'replication': 'backup_dr',
                        'internet': 'network_security', 'firewall': 'network_security',
                        'load_balancer': 'network_security', 'dns': 'network_security',
                        'logging': 'managed_services'}.get(node.get('architecture_role'))
        if category:
            incomplete_categories.add(category)
    target_complete = bool(solution) and bom['complete'] and not unclassified
    if not solution:
        missing.append('target.candidate_bom')
    missing.extend('target.unpriced.' + line['id'] for line in bom['unpriced_nodes'])
    missing.extend('target.unclassified.' + ident for ident in unclassified)
    target_values = {}
    for category in TCO_CATEGORIES:
        value = exchange(categories[category], bom['currency']) if solution and category not in incomplete_categories else None
        evidence = 'Candidate pricebook ' + str(bom['pricebook']) + '; requested discount included; pricing remains subject to approval.'
        formula = 'Sum of candidate recurring BoM lines × 12; included allocations are not billed twice'
        if not categories[category]:
            formula = ('Included in managed platform and guest service lines; customer application staff excluded from both sides'
                       if category == 'operations' else 'No separately billed line in this candidate category; unresolved BoM lines remain blockers')
        target_values[category] = amount('target', category, value, formula, 'catalog', evidence)
        lines[-1]['priced_subtotal'] = _money(exchange(categories[category], bom['currency']))
        lines[-1]['complete'] = category not in incomplete_categories and bool(solution)
    platform_converted = exchange(platform, bom['currency']) if solution else None
    record('target.platform_subscriptions', 'Target platform subscriptions', platform_converted, currency + '/year',
           'Discounted OVE + ACM + Portworx + AAP BoM lines × 12; counted once', 'catalog',
           'Candidate pricebook ' + str(bom['pricebook']) + '; separate list-rate licensing comparison is unchanged.')
    lines.append({'side': 'target', 'category': 'platform_subscriptions', 'annual': _money(platform_converted),
                  'issue': None if platform_converted is not None else 'No target candidate.', 'provenance': 'catalog',
                  'evidence': str(bom['pricebook']), 'formula': 'Four discounted platform subscription lines × 12'})
    target_subtotal = sum((value for value in target_values.values() if value is not None), Decimal(0))
    target_annual = target_subtotal + platform_converted if platform_converted is not None and all(v is not None for v in target_values.values()) and target_complete else None
    setup = exchange(Decimal(str(bom['setup'])), bom['currency']) if solution else None

    workloads = source['workloads']; selected = set(settings['selected_workload_ids'])
    partial = len(selected) != len(workloads)
    onprem = source['source_type'] in ('vmware', 'onprem', 'private_cloud')
    count = Decimal(len(workloads)); host_count = Decimal(len(source['hosts']))
    disks = [w['disk_gib'] for w in workloads if w.get('disk_gib') is not None]
    disk_tb = sum((Decimal(str(v)) for v in disks), Decimal(0)) * Decimal(1024 ** 3) / Decimal(10 ** 12) if len(disks) == len(workloads) else None
    def source_default(key, multiplier, rate, formula, evidence):
        native = multiplier * rates[rate] if multiplier is not None and onprem else None
        if not onprem:
            evidence = 'Source cloud billing, subscriptions and commitments are required; on-premises economics defaults do not apply.'
            formula = 'Source cloud billing evidence required'
        elif rate in raw:
            unit = 'host/year' if rate == 'source_host_annual' else 'TB/year' if rate in ('storage_tb_annual', 'backup_tb_annual') else 'VM/year'
            evidence = f'User planning rate: USD {rates[rate]:g} per {unit}; replaces the profile default for {rate}. This is an estimate, not a vendor price or an approved cost.'
        return amount('source', key, exchange(native, 'USD'), formula,
                      'manual' if rate in raw else 'default', evidence)
    source_values = {}
    source_values['hardware'] = source_default('hardware', host_count or count,
        'source_host_annual' if host_count else 'source_vm_annual',
        'Source host count × annualized host cost' if host_count else 'Source VM count × fallback annual compute cost; physical host count remains unknown',
        'Planning default: USD 16,000 acquisition / 4-year life + USD 800 maintenance + USD 1,800 facilities per host/year. VM fallback is USD 180/year. Not a vendor price or cash outlay forecast.')
    source_values['storage'] = source_default('storage', disk_tb, 'storage_tb_annual', 'All source allocated GiB × 1024³ / 10¹² × annual USD/TB', 'Allocated capacity, not measured utilization; USD 240/TB/year planning cost.')
    source_values['network_security'] = source_default('network_security', count, 'network_vm_annual', 'All source VMs × annual network/security cost per VM', 'USD 360/VM/year planning allocation for network and security infrastructure.')
    source_values['backup_dr'] = source_default('backup_dr', disk_tb, 'backup_tb_annual', 'All source allocated TB × annual backup cost per TB', 'USD 180/TB/year backup planning cost; includes no assumed source DR site.')
    source_values['managed_services'] = amount('source', 'managed_services', Decimal(0) if onprem else None, 'Source infrastructure operations are counted under operations', 'default', 'No separate outsourced infrastructure service contract assumed. Customer application staff are excluded from both sides. Cloud source contracts require actual billing inputs.')
    source_values['operations'] = source_default('operations', count, 'operations_vm_annual', 'All source VMs × annual infrastructure operations cost per VM', 'USD 600/VM/year infrastructure administration allocation. Application operations and business staff are outside this comparison.')
    windows = sum('windows' in str(w.get('guest_os') or '').lower() for w in workloads)
    rhel = sum(bool(re.search(r'\brhel\b|red\s*hat', str(w.get('guest_os') or ''), re.I)) for w in workloads)
    supported_os = all(re.search(r'windows|linux|ubuntu|debian|centos|fedora|rhel|red\s*hat|rocky|alma', str(w.get('guest_os') or ''), re.I) for w in workloads)
    win_rate = target_book.get('NTT-LIC-WIN-DC-CORE', {}).get('price')
    rhel_rate = target_book.get('linux', {}).get('price')
    guest = Decimal(0) if onprem and supported_os else None
    if windows:
        guest = guest + Decimal(str(win_rate)) * cores['value'] * 12 if guest is not None and win_rate is not None and cores['value'] is not None else None
    if rhel:
        guest = guest + Decimal(str(rhel_rate)) * rhel * 12 if guest is not None and rhel_rate is not None else None
    source_values['guest_licences'] = amount('source', 'guest_licences', exchange(guest, bom['currency']),
        'Windows: source physical cores × target catalog core rate × 12; RHEL: source RHEL VMs × target catalog guest rate × 12', 'default',
        'Same catalog unit rates on both sides. Source Windows planning assumes coverage across every source host; eligibility and portability remain unverified. Commercial application/database licences are excluded from both sides pending inventory.')
    source_subtotal = sum((value for value in source_values.values() if value is not None), Decimal(0))

    selected_rows = [w for w in workloads if w['id'] in selected]
    selected_disks = [w['disk_gib'] for w in selected_rows if w.get('disk_gib') is not None]
    selected_tb = sum((Decimal(str(v)) for v in selected_disks), Decimal(0)) * Decimal(1024 ** 3) / Decimal(10 ** 12) if len(selected_disks) == len(selected_rows) else None
    migration_input = costs.get('migration')
    if migration_input is not None:
        if not isinstance(migration_input, dict):
            raise ValueError('Migration cost needs one_time, currency and evidence.')
        migration_evidence = _text(migration_input.get('evidence'), 'Migration cost evidence')
        migration_amount = exchange(_decimal(migration_input.get('one_time'), 'Migration cost'), _currency(migration_input.get('currency')))
        migration_provenance = 'manual'; migration_formula = 'Explicit one-time migration and coexistence estimate'
    else:
        native = rates['migration_fixed_one_time'] + len(selected_rows) * rates['migration_vm_one_time'] + selected_tb * rates['migration_tb_one_time'] if selected_tb is not None else None
        migration_amount = exchange(native, 'USD')
        migration_provenance = 'manual' if any(k in raw for k in ('migration_fixed_one_time', 'migration_vm_one_time', 'migration_tb_one_time')) else 'default'
        migration_formula = 'Fixed enablement + selected VM count × per-VM cost + selected allocated TB × per-TB cost'
        migration_evidence = 'Planning migration and short coexistence allowance; replace with discovery, tooling and delivery scope.'
    if migration_amount is None:
        missing.append('migration.one_time')
    record('migration.one_time', 'Migration and coexistence', migration_amount, currency,
           migration_formula, migration_provenance, migration_evidence)

    from .source_licensing import renewal_retention
    retained_cores, retention_provenance, retention_evidence = renewal_retention(cores, settings, planning=True, partial=partial)
    record('source.retained_licensed_cores', 'Retained source licensed cores', Decimal(retained_cores) if retained_cores is not None else None,
           'physical cores', 'Explicit retained cores, else all source cores for partial migration and zero for planned full retirement',
           retention_provenance, retention_evidence)
    retained_nonplatform = source_subtotal if partial else Decimal(0)
    record('source.retained_infrastructure', 'Retained source infrastructure', retained_nonplatform, currency + '/year',
           'All source non-platform costs retained for partial migration; no proportional host or storage savings inferred',
           'default', 'Full-scope retirement is a planning assumption. Partial scopes keep source infrastructure operating.')
    results = []
    licensing_scenarios, target_licensing = _planning_licences(source, solution, settings, cores, exchange, record)
    editions = [row['product'] for row in licensing_scenarios] or ['current_estate']
    by_product = {row['product']: row for row in licensing_scenarios}
    def horizon(n, baseline, target_total_annual, initial_cost, retained):
        complete = baseline is not None and target_total_annual is not None and initial_cost is not None and retained is not None and not missing
        before = baseline * n if complete else None
        after = (target_total_annual + retained) * n + initial_cost if complete else None
        savings = before - after if complete else None
        annual_delta = baseline - target_total_annual - retained if complete else None
        return {'years': n, 'source_total': _money(before), 'target_total': _money(after), 'savings': _money(savings),
                'roi_percent': _money(savings / initial_cost * 100) if complete and initial_cost > 0 else None,
                'payback_months': _money(initial_cost / annual_delta * 12) if complete and initial_cost > 0 and annual_delta > 0 else None,
                'status': 'planning_estimate' if complete else 'incomplete'}
    for product in editions:
        reference = _source_rate(product, settings) if product in ('vvf', 'vcf') else None
        licence = by_product.get(product, {})
        baseline_license = Decimal(licence['source_annual']) if licence.get('source_annual') is not None else None
        retained_license = Decimal(licence['retained_annual']) if licence.get('retained_annual') is not None else None
        if baseline_license is None:
            key = 'source.imported_licences' if product == 'imported' else 'source.physical_cores' if reference else 'source.platform_subscription_baseline'
            if key not in missing: missing.append(key)
        if product != 'imported':
            record('source.' + product + '_subscription', product.upper() + ' source platform subscription', baseline_license, currency + '/year',
                   'Confirmed physical cores × selected annual per-core reference price', 'manual' if product in settings.get('source_rates', {}) else 'catalog',
                   reference['evidence'] if reference else 'A comparable source platform subscription baseline is not supplied.',
                   reference['version'] if reference else VERSION)
        source_annual = source_subtotal + baseline_license if baseline_license is not None and all(v is not None for v in source_values.values()) else None
        retained = retained_nonplatform + retained_license if retained_license is not None else None
        one_time = migration_amount + setup if migration_amount is not None and setup is not None else None
        result = {'product': product, **horizon(years, source_annual, target_annual, one_time, retained),
                  'source_annual': _money(source_annual), 'target_annual': _money(target_annual), 'retained_annual': _money(retained),
                  'source_platform_annual': _money(baseline_license), 'migration_one_time': _money(migration_amount), 'target_setup': _money(setup),
                  'annual_savings': _money(source_annual - target_annual - retained) if source_annual is not None and target_annual is not None and retained is not None else None,
                  'horizons': [horizon(n, source_annual, target_annual, one_time, retained) for n in (3, 5)], 'yearly': []}
        for year in range(1, max(years, 5) + 1):
            projection = horizon(year, source_annual, target_annual, one_time, retained)
            annual_net = source_annual - target_annual - retained - (one_time if year == 1 else 0) if projection['status'] == 'planning_estimate' else None
            result['yearly'].append({'year': year, 'source_annual': _money(source_annual), 'target_annual': _money(target_annual),
                                    'retained_annual': _money(retained), 'one_time': _money(one_time if year == 1 else Decimal(0)),
                                    'source_cumulative': projection['source_total'], 'target_cumulative': projection['target_total'],
                                    'net_savings': _money(annual_net), 'cumulative_savings': projection['savings']})
        results.append(result)
    return {'status': 'planning_estimate' if results and all(r['status'] == 'planning_estimate' for r in results) else 'incomplete',
            'mode': 'planning_defaults', 'version': VERSION, 'years': years, 'currency': currency,
            '_licensing_scenarios': licensing_scenarios, '_target_licensing': target_licensing,
            'missing_inputs': list(dict.fromkeys(missing)), 'source_priced_subtotal': _money(source_subtotal),
            'target_priced_subtotal': _money(target_subtotal), 'migration_one_time': _money(migration_amount),
            'lines': lines, 'scenarios': results, 'assumptions': assumptions,
            'assumption_counts': {kind: sum(a['provenance'] == kind for a in assumptions) for kind in ('default', 'catalog', 'manual')},
            'planning_parameters': {'version': VERSION, **{key: str(value) for key, value in rates.items()}},
            'target_bom': {'monthly': str(bom['monthly']), 'annual': _money(Decimal(str(bom['monthly'])) * 12),
                           'setup': str(bom['setup']), 'currency': bom['currency'], 'pricebook': bom['pricebook'],
                           'discount_percent': (solution or {}).get('discount', 0), 'complete': target_complete,
                           'estimated': any(line.get('estimated') for line in bom['lines']), 'unpriced_nodes': deepcopy(bom['unpriced_nodes']),
                           'annual_platform_subscriptions': _money(platform),
                           'annual_non_platform': _money(sum(categories.values(), Decimal(0)))},
            'exclusions': ['Commercial application and database licences not inventoried are excluded from both sides; review before an investment decision.',
                           'Customer application operations and business staff are excluded from both sides.',
                           'Taxes, financing, inflation, growth and residual hardware value are not modeled.',
                           'Source DR sites and long coexistence periods are not inferred from VM inventory.'],
            'note': 'Annualized planning TCO, not a cash-flow forecast or quote. Requested discounts and planning prices are unapproved. Source hardware includes amortization. No inflation, tax or discount-rate benefit is inferred. Customer application staff are excluded from both sides.'}
