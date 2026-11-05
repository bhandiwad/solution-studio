"""Reversible cost scenarios over a saved migration candidate; never catalog edits."""
from copy import deepcopy
from decimal import Decimal

from . import migration

VERSION = 'cost-explorer-2026-10-16-v1'
CATEGORIES = {
    'hardware': 'Compute & facilities', 'storage': 'Storage',
    'network_security': 'Network & security', 'backup_dr': 'Backup & recovery',
    'managed_services': 'Managed services', 'guest_licences': 'Guest & database licences',
    'operations': 'Operations',
}


def calculate(candidate, inputs=None):
    """All money is calculated here. Inputs cannot change scope, pricebook or approvals."""
    inputs = deepcopy({} if inputs is None else inputs)
    allowed = {'name', 'basis', 'years', 'source_product', 'overrides', 'additional',
               'migration_one_time', 'source_escalation', 'target_escalation'}
    if not isinstance(inputs, dict) or set(inputs) - allowed:
        raise ValueError('Unsupported cost scenario input.')
    name = migration._text(inputs.get('name', 'Base case'), 'Scenario name', maximum=80)
    basis = inputs.get('basis', 'comparable')
    if basis not in ('comparable', 'inventory'):
        raise ValueError('Choose comparable costs or inventory estimates.')
    years = migration._integer(inputs.get('years', 3), 'Scenario years', minimum=1, maximum=10)
    state = candidate.get('migration', {})
    if not state.get('source_estate') or not state.get('assessment'):
        raise ValueError('Calculate a migration assessment before exploring costs.')
    settings = deepcopy(state['settings'])
    product = inputs.get('source_product', settings.get('source_product', 'imported'))
    from .source_licensing import baseline
    resolved = baseline(state['source_estate'], {**settings, 'source_product': product})
    if resolved['kind'] == 'legacy_renewal' and product in ('imported', 'unknown'):
        product = resolved['effective_products'][0]
    if product == 'unknown':
        product = 'imported' if state['source_estate'].get('license_inventory', {}).get('licenses') else 'vvf'
    if product == 'renewals':
        product = 'vvf'
    if product not in ('imported', 'vvf', 'vcf'):
        raise ValueError('Choose imported licences, VVF or VCF as the source baseline.')
    settings.update(comparison_scope='full_tco', use_planning_defaults=True, years=years,
                    source_product=product)
    # Old hidden what-if values are never silently carried into a new scenario.
    settings.pop('cost_inputs', None)
    settings.pop('planning_economics', None)
    currency = settings['reporting_currency']
    def assess():
        return migration.assess(state['source_estate'], candidate, settings, state.get('confirmations'))['tco']
    reference = assess()
    costs = {'source': {}, 'target': {}}
    if basis == 'comparable':
        for row in reference['lines']:
            if row['side'] == 'target' and row['category'] in CATEGORIES and row['annual'] is not None:
                costs['source'][row['category']] = {'annual': row['annual'], 'currency': currency,
                    'evidence': 'Cost Explorer assumption: source and target category costs are comparable.'}
    overrides = inputs.get('overrides', {})
    if not isinstance(overrides, dict) or set(overrides) - {'source', 'target'}:
        raise ValueError('Cost overrides must identify source or target.')
    normalized_overrides = {}
    for side, values in overrides.items():
        if not isinstance(values, dict) or set(values) - set(CATEGORIES):
            raise ValueError('Choose a supported cost category.')
        normalized_overrides[side] = {}
        for category, value in values.items():
            amount = migration._decimal(value, 'Annual category cost')
            normalized_overrides[side][category] = migration._money(amount)
            costs[side][category] = {'annual': str(amount), 'currency': currency,
                'evidence': 'User-entered scenario estimate: ' + name + '. Does not change catalog or quote pricing.'}
    migration_cost = migration._decimal(inputs.get('migration_one_time', 0), 'Migration investment')
    costs['migration'] = {'one_time': str(migration_cost), 'currency': currency,
                         'evidence': 'User scenario migration allowance; zero means excluded from this scenario.'}
    settings['cost_inputs'] = costs
    model = assess()
    scenario = model['scenarios'][0]
    additions = inputs.get('additional', [])
    if not isinstance(additions, list) or len(additions) > 40:
        raise ValueError('Use at most 40 additional cost items.')
    annual = {'source': Decimal(0), 'target': Decimal(0)}
    once = {'source': Decimal(0), 'target': Decimal(0)}
    normalized_additions = []
    ids = set()
    for item in additions:
        if not isinstance(item, dict) or set(item) - {'id', 'label', 'side', 'cadence', 'quantity', 'unit_cost'}:
            raise ValueError('Additional cost needs a name, side, cadence, quantity and unit cost.')
        ident = migration._text(item.get('id'), 'Cost item ID', maximum=80)
        if ident in ids:
            raise ValueError('Cost item IDs must be unique.')
        ids.add(ident)
        title = migration._text(item.get('label'), 'Cost item name', maximum=100)
        side, cadence = item.get('side'), item.get('cadence')
        if side not in annual or cadence not in ('monthly', 'annual', 'one_time'):
            raise ValueError('Choose source/target and monthly/annual/one-time cost.')
        quantity = migration._decimal(item.get('quantity'), 'Quantity', maximum='1000000')
        rate = migration._decimal(item.get('unit_cost'), 'Unit cost', maximum='1000000000')
        total = quantity * rate
        if cadence == 'one_time':
            once[side] += total
        else:
            annual[side] += total * (12 if cadence == 'monthly' else 1)
        normalized_additions.append({'id': ident, 'label': title, 'side': side, 'cadence': cadence,
            'quantity': str(quantity), 'unit_cost': str(rate), 'period_total': migration._money(total),
            'annual': migration._money(total * (12 if cadence == 'monthly' else 1)) if cadence != 'one_time' else None})
    escalation = {side: migration._decimal(inputs.get(side + '_escalation', 0),
                   side.title() + ' annual escalation', maximum='30') for side in annual}
    value = lambda key: Decimal(scenario[key]) if scenario.get(key) is not None else None
    source, target, retained = value('source_annual'), value('target_annual'), value('retained_annual')
    initial_target = value('migration_one_time')
    setup = value('target_setup')
    if source is not None: source += annual['source']
    if target is not None: target += annual['target']
    complete = model['status'] == 'planning_estimate' and all(v is not None for v in (source, target, retained, initial_target, setup))
    source_total = once['source'] if complete else None
    target_initial = initial_target + setup + once['target'] if complete else None
    target_total = target_initial
    yearly = []
    for year in range(1, years + 1):
        current = source * (1 + escalation['source'] / 100) ** (year - 1) if source is not None else None
        destination = target * (1 + escalation['target'] / 100) ** (year - 1) if target is not None else None
        remaining = retained * (1 + escalation['source'] / 100) ** (year - 1) if retained is not None else None
        if complete:
            source_total += current
            target_total += destination + remaining
        yearly.append({'year': year, 'source_annual': migration._money(current),
            'target_annual': migration._money(destination), 'retained_annual': migration._money(remaining),
            'source_cumulative': migration._money(source_total), 'target_cumulative': migration._money(target_total),
            'savings_cumulative': migration._money(source_total - target_total) if complete else None})
    defaults = {(r['side'], r['category']): r for r in reference['lines']}
    lines = []
    for row in model['lines']:
        if row['category'] not in CATEGORIES:
            continue
        key = (row['side'], row['category'])
        baseline = defaults.get(('target', row['category']) if basis == 'comparable' and row['side'] == 'source' else key, {})
        lines.append({**row, 'label': CATEGORIES[row['category']], 'baseline_annual': baseline.get('annual'),
                      'overridden': row['category'] in normalized_overrides.get(row['side'], {})})
    inputs = {'name': name, 'basis': basis, 'years': years, 'source_product': product,
              'overrides': normalized_overrides, 'migration_one_time': str(migration_cost),
              'source_escalation': str(escalation['source']), 'target_escalation': str(escalation['target']),
              'additional': [{k: v for k, v in item.items() if k not in ('annual', 'period_total')} for item in normalized_additions]}
    return {'version': VERSION, 'name': name, 'currency': currency, 'inputs': inputs,
            'status': 'planning_estimate' if complete else 'incomplete', 'quote_ready': False,
            'summary': {'source_annual': migration._money(source), 'target_annual': migration._money(target),
                'retained_annual': migration._money(retained), 'source_total': migration._money(source_total),
                'target_total': migration._money(target_total), 'savings_total': migration._money(source_total - target_total) if complete else None,
                'target_one_time': migration._money(target_initial), 'source_one_time': migration._money(once['source']),
                'savings_percent': migration._money((source_total - target_total) / source_total * 100) if complete and source_total > 0 else None},
            'lines': lines, 'yearly': yearly, 'additional': normalized_additions,
            'platform_licensing': {'source_annual': scenario.get('source_platform_annual'),
                                   'target_annual': next((r['annual'] for r in model['lines'] if r['side']=='target' and r['category']=='platform_subscriptions'), None)},
            'missing_inputs': model['missing_inputs'], 'target_bom': model['target_bom'],
            'assumptions': model['assumptions'],
            'scope': ['Scenario estimates do not update the architecture, catalog, BoM or approvals.',
                      'Comparable costs assumes equal non-platform categories before explicit overrides.',
                      'Additional items are additive; replace a category to avoid counting an existing cost twice.',
                      'Annual escalation applies to recurring costs; retained source costs use source escalation.',
                      'Annualized economic costs, not an invoice or discounted cash-flow forecast. Taxes and financing excluded.']}
