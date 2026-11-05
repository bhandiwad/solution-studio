"""Governance and commercial calculations over server-owned solution evidence."""
from copy import deepcopy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import calendar
import fnmatch
import math

VERSION = 'commercial-rules-2026-10-16.2'
REGISTRY = {}
REQUIRED_FACTS = {}
PARTIAL = {
    'GOV-007': None,
    'COM-003': None,
    'GOV-004': 'VM sizing provenance is checked; a uniform evidence declaration is needed for other resource inputs.',
    'GOV-006': None,  # The evaluator finalizer supplies current gate state; release is authoritative.
    'GOV-009': 'Backup sensitivity is calculated; purchasable repository pricing may be unavailable.',
    'GOV-010': 'Question priority is generated; actual sent turns require conversation context.',
    'GOV-013': 'Guest OS contract horizon is checked; complete application/vendor lifecycle inventory is separate.',
    'GOV-014': 'Catalog mappings are checked; arbitrary recommendation claims require their source records.',
    'GOV-012': 'BYOL entries are identified; customer exclusions still need an accountable owner and due date.',
    'COM-006': 'Floor and contribution margin calculations never create a Finance approval.',
    'COM-007': 'India GST is calculated; the billing tax policy requires an authenticated Finance review.',
    'COM-008': None,  # Enforced when the trusted release record is generated.
    'COM-009': None,  # The evaluator finalizer generates current-rule disclosure.
    'COM-010': 'Available server comparisons are inspected; trade-off selection is customer-owned.',
    'COM-011': 'Saved claims are not accepted without a recomputed, matching comparison.',
    'COM-012': 'Budget gap is calculated; requirement-preserving alternative BoMs must be generated separately.',
}


def _field(label, kind='text', **kw):
    return {'label': label, 'type': kind, **kw}


FACT_SCHEMA = {
    'business_service': _field('Business service name'), 'service_owner': _field('Accountable service owner'),
    'uniform_service_scope': _field('These service and criticality details apply to every workload', 'boolean'),
    'migration_approach': _field('Default migration approach', values=['rehost', 'replatform', 'refactor', 'retire', 'retain']),
    'uniform_migration_approach': _field('The migration approach applies to every workload', 'boolean'),
    'sizing_evidence_type': _field('Sizing evidence basis', values=['allocated', 'measured', 'estimated']),
    'uniform_sizing_evidence': _field('This evidence basis covers every sizing input', 'boolean'),
    'measurement_days': _field('Representative measurement period', 'number', minimum=0, maximum=3650),
    'measurement_includes_peak': _field('Measurement includes a known peak', 'boolean'),
    'target_region_confirmed': _field('Primary and recovery regions confirmed', 'boolean'),
    'residency_scope_confirmed': _field('Residency includes backups, logs and support access', 'boolean'),
    'go_live_date': _field('Go-live date (YYYY-MM-DD)'),
    'software_inventory_complete': _field('Guest, database, platform and application versions inventoried', 'boolean'),
    'billing_country': _field('Billing entity country (ISO code)'),
    'budget_monthly': _field('Customer monthly budget excluding tax', 'number', minimum=0, maximum=1e12),
    'budget_currency': _field('Budget currency', values=['INR', 'USD', 'EUR']),
    'current_cost_currency': _field('Current run-cost currency', values=['INR', 'USD', 'EUR']),
    'current_cost_categories': _field('Current cost includes', 'string_list', values=['hardware', 'storage', 'network', 'backup', 'platform_licences', 'guest_licences', 'facilities', 'operations', 'application_services']),
    'current_cost_scope_confirmed': _field('Current cost inclusions and exclusions confirmed', 'boolean'),
    'savings_claim_percent': _field('Licensing savings (%)', 'number', minimum=-1000000, maximum=100),
    'savings_claim_product': _field('Savings baseline', values=['vvf', 'vcf', 'imported']),
    'savings_claim_scope': _field('Savings scope', values=['platform_licensing', 'full_tco']),
}
SCHEMAS = FACT_SCHEMA


def _parameter(key, label, default, unit, low, high, integer=False):
    return {'key': key, 'label': label, 'default': default, 'unit': unit,
            'type': 'integer' if integer else 'number', 'minimum': low, 'maximum': high, 'nullable': False}


PARAMETER_SCHEMAS = {
    'GOV-004': [_parameter('min_measurement_days', 'Minimum representative measurement period', 30, 'days', 1, 365, True)],
    'GOV-009': [_parameter('change_low_pct', 'Low daily-change scenario', 2, '%', 0, 100),
                _parameter('change_base_pct', 'Base daily-change scenario', 5, '%', 0, 100),
                _parameter('change_high_pct', 'High daily-change scenario', 10, '%', 0, 100)],
    'GOV-010': [_parameter('questions_per_turn', 'Maximum proposed questions', 5, 'questions', 1, 10, True)],
    'COM-006': [{**_parameter('min_margin_pct', 'Finance minimum contribution margin', None, '%', 0, 100), 'nullable': True}],
    'COM-012': [_parameter('budget_tolerance_pct', 'Budget tolerance', 5, '%', 0, 100)],
}


def adapter(*ids, facts=()):
    def wrap(fn):
        for ident in ids:
            REGISTRY[ident] = fn
            REQUIRED_FACTS[ident] = list(facts)
        return fn
    return wrap


def _out(*args, **kwargs):
    from .rule_automation import _out as result
    reviewable = kwargs.pop('reviewable_missing', ())
    value = result(*args, **kwargs)
    value['reviewable_missing'] = [key for key in reviewable if key in value['missing']]
    return value


def _money(value):
    return str(Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


def _number(value, key, minimum=0):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= 1e12:
        raise ValueError(key + ' must be a finite number in the supported range.')
    return value


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _workloads(solution):
    from .rule_automation import _vm_nodes, _imported_records
    imported = _imported_records(solution)
    profiles = solution.get('workload_inputs', {})
    return [(node, {**(imported.get(node['id']) or imported.get(node.get('recovery_of'), {})),
                    **(profiles.get(node['id']) or profiles.get(node.get('recovery_of'), {}))})
            for node in _vm_nodes(solution)]


@adapter('GOV-001', facts=('business_service', 'service_owner', 'criticality_tier', 'uniform_service_scope'))
def business_ownership(rule, solution, parameters):
    facts = solution.get('facts', {})
    rows, missing = [], []
    for node, record in _workloads(solution):
        scoped = facts if facts.get('uniform_service_scope') is True else {}
        service = record.get('business_service') or scoped.get('business_service')
        owner = record.get('service_owner') or record.get('owner') or scoped.get('service_owner')
        tier = record.get('criticality_tier') or scoped.get('criticality_tier')
        for key, valid in (('business_service', _text(service)), ('service_owner', _text(owner)), ('criticality_tier', tier in ('T1', 'T2', 'T3', 'T4'))):
            if not valid:
                missing.append(key + ':' + node['id'])
        rows.append({'node': node['id'], 'business_service': service, 'owner': owner, 'criticality_tier': tier})
    if not rows:
        missing.append('workload_inventory')
    elif missing and facts.get('uniform_service_scope') is not True:
        missing.append('uniform_service_scope')
    return _out('unknown' if missing else 'satisfied', 'Service ownership is checked per workload; global values apply only after explicit uniform-scope confirmation.', missing=missing, calculation={'workloads': rows}, entity_ids=[r['node'] for r in rows])


@adapter('GOV-002', facts=('target_region_confirmed', 'data_residency', 'residency_scope_confirmed'))
def regional_availability(rule, solution, parameters):
    from .catalog import items_for
    from .management import included
    facts = solution.get('facts', {})
    catalog = items_for(solution.get('pricebook'))
    missing, failures, rows = [], [], []
    if not solution.get('region') or facts.get('target_region_confirmed') is not True:
        missing.append('target_region_confirmed')
    if not _text(facts.get('data_residency')) or facts.get('residency_scope_confirmed') is not True:
        missing.extend(['data_residency', 'residency_scope_confirmed'])
    for node in solution.get('nodes', []):
        if included(solution, node['id']):
            continue
        item = catalog.get(node['sku'], {})
        region = solution.get('recovery_region') if node['zone'] == 'Recovery' else solution.get('region')
        available = item.get('regions')
        if not region or not available:
            missing.append('catalog_region:' + node['id'])
        elif region not in available:
            failures.append(node['id'])
        rows.append({'node': node['id'], 'region': region, 'catalog_regions': available or None})
    if not rows:
        missing.append('customer_bom')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied', 'A location label is not proof of availability. Empty catalog regions require scoped serviceability evidence; a known unavailable region cannot be overridden.', missing=missing,
                reviewable_missing=[key for key in missing if key.startswith('catalog_region:')],
                calculation={'offerings': rows, 'unavailable': failures}, entity_ids=[r['node'] for r in rows])


@adapter('GOV-003', facts=('migration_approach', 'uniform_migration_approach'))
def migration_disposition(rule, solution, parameters):
    facts = solution.get('facts', {})
    rows, missing, failures = [], [], []
    for node, record in _workloads(solution):
        approach = record.get('migration_approach') or (facts.get('migration_approach') if facts.get('uniform_migration_approach') is True else None)
        if approach not in ('rehost', 'replatform', 'refactor', 'retire', 'retain'):
            missing.append('migration_approach:' + node['id'])
        if approach == 'retire':
            failures.append(node['id'])
        rows.append({'node': node['id'], 'approach': approach, 'proposed_default': 'rehost' if approach is None else None,
                     'default_status': 'assumed_not_applied' if approach is None else None})
    if missing and facts.get('uniform_migration_approach') is not True:
        missing.append('uniform_migration_approach')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied' if rows else 'not_applicable', 'Migration decisions are explicit. Rehost may be proposed, but retired workloads must be removed from target allocations before this rule passes.', missing=missing, calculation={'workloads': rows, 'retired_still_present': failures})


@adapter('GOV-004', facts=('sizing_evidence_type', 'uniform_sizing_evidence', 'measurement_days', 'measurement_includes_peak'))
def sizing_provenance(rule, solution, parameters):
    facts = solution.get('facts', {})
    minimum = parameters.get('min_measurement_days', 30)
    rows, missing, failures = [], [], []
    source = solution.get('migration', {}).get('source_estate', {})
    imported = (str(solution.get('intake', {}).get('source') or '').lower() == 'rvtools'
                or source.get('input_format') == 'rvtools')
    for node, record in _workloads(solution):
        evidence = record.get('evidence_type') or ('allocated' if imported and record.get('source_row') else
                    facts.get('sizing_evidence_type') if facts.get('uniform_sizing_evidence') is True else None)
        if evidence not in ('allocated', 'measured', 'estimated'):
            missing.append('sizing_evidence:' + node['id'])
        if evidence == 'measured':
            days = record.get('measurement_days', facts.get('measurement_days'))
            peak = record.get('measurement_includes_peak', facts.get('measurement_includes_peak'))
            if days is None or peak is None:
                missing.append('representative_measurement:' + node['id'])
            elif _number(days, 'measurement_days') < minimum or peak is not True:
                failures.append(node['id'])
        rows.append({'node': node['id'], 'evidence_type': evidence, 'source_row': record.get('source_row')})
    # A VM inventory cannot establish the evidence basis of every network/performance input.
    if facts.get('uniform_sizing_evidence') is not True:
        missing.append('uniform_sizing_evidence')
    if not rows:
        missing.append('workload_inventory')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied' if rows else 'unknown', 'RVTools CPU/RAM/disk are allocated inventory, not measured demand. Measurements must cover the configured period and a known peak.', missing=missing, calculation={'workloads': rows, 'minimum_days': minimum, 'unrepresentative': failures})


@adapter('GOV-005', facts=('criticality_tier', 'rpo_minutes', 'rto_minutes'))
def critical_recovery_objectives(rule, solution, parameters):
    facts = solution.get('facts', {})
    rows, missing = [], []
    for node, record in _workloads(solution):
        tier = record.get('criticality_tier') or facts.get('criticality_tier')
        if tier not in ('T1', 'T2', 'T3', 'T4'):
            missing.append('criticality_tier:' + node['id'])
        if tier not in ('T1', 'T2'):
            continue
        values = {key: record.get(key, facts.get(key)) for key in ('rpo_minutes', 'rto_minutes')}
        for key, value in values.items():
            if value is None:
                missing.append(key + ':' + node['id'])
            else:
                _number(value, key)
        rows.append({'node': node['id'], 'tier': tier, **values})
    return _out('unknown' if missing else 'satisfied' if rows else 'not_applicable', 'Critical-workload RPO and RTO are separate explicit objectives. Zero RPO is valid and is not treated as missing.', missing=missing, calculation={'workloads': rows})


@adapter('GOV-006', 'COM-008', 'COM-009')
def lifecycle_context(rule, solution, parameters):
    from .domain import price
    pricing = price(solution)
    dependencies = {'GOV-006': ['current_rule_result_set', 'authenticated_deal_approvals', 'persisted_release_state'],
                    'COM-008': ['release_rulebook_version', 'release_design_state', 'quote_issued_at', 'quote_valid_until'],
                    'COM-009': ['current_rule_result_set', 'generated_assumption_exclusion_export']}
    return _out('unknown', 'This check needs authoritative deal/release or current-evaluation context. Solution fields, draft exports and model claims cannot establish it.',
                missing=dependencies[rule['id']], calculation={'catalog_version': solution.get('pricebook'), 'pricing_complete': pricing['complete'],
                'unpriced_nodes': pricing['unpriced_nodes'], 'existing_assumptions': deepcopy(solution.get('assumptions', []))})


def _origin(solution, node):
    from .dpc import origin_context, VERSION as COMPILER_VERSION
    entry = solution.get('management', {}).get('nodes', {}).get(node['id'], {})
    origin = entry.get('origin', {})
    valid = (origin.get('generator') == 'dpc.materialize' and origin.get('version') == COMPILER_VERSION
             and origin.get('context') == origin_context(node, entry.get('role'), solution.get('pricebook'))
             and bool(origin.get('rule_ids') or origin.get('requirement_ids')))
    return origin if valid else None


@adapter('GOV-007', 'COM-003')
def bill_of_materials_origin(rule, solution, parameters):
    from .management import included
    from .catalog import items_for
    from .rule_automation import worker_capacity
    catalog = items_for(solution.get('pricebook'))
    missing, failures, rows = [], [], []
    for node in solution.get('nodes', []):
        if included(solution, node['id']):
            continue
        origin = _origin(solution, node)
        if not origin:
            missing.append('server_origin:' + node['id'])
            continue
        quantity = origin.get('quantity', {})
        if rule['id'] == 'COM-003':
            required = quantity.get('required')
            if required is None or quantity.get('purchased') != node['quantity']:
                missing.append('purchase_derivation:' + node['id'])
            elif _number(required, 'required_quantity') > node['quantity']:
                failures.append(node['id'])
            item = catalog.get(node['sku'], {})
            if not item or item.get('quantity_conversion'):
                missing.append('approved_purchase_unit:' + node['id'])
        rows.append({'node': node['id'], 'sku': node['sku'], 'origin': deepcopy(origin), 'required': quantity.get('required'),
                     'purchased': node['quantity'], 'leftover': node['quantity'] - quantity['required'] if quantity.get('required') is not None else None})
    placement = None
    if rule['id'] == 'COM-003' and solution.get('platform') == 'openshift_virtualization':
        placement = worker_capacity({'id': 'CMP-006'}, solution, {'prod_host_failures_tolerated': 1})
        missing.extend(placement['missing'])
        if placement['status'] == 'violated':
            failures.append('post_rounding_placement')
    if not solution.get('nodes'):
        missing.append('customer_bom')
    return _out('violated' if failures else 'unknown' if missing else 'satisfied', 'Origins and quantities were recorded during server compilation. Historical or custom lines without a recorded cause remain unresolved; evaluation never manufactures their lineage.',
                missing=missing, calculation={'lines': rows, 'failures': failures, 'post_rounding_placement': placement['calculation'] if placement else None},
                entity_ids=[row['node'] for row in rows], formula='leftover purchase units = purchased − compiler-required units; rerun actual host placement')


@adapter('GOV-009')
def uncertainty_scenarios(rule, solution, parameters):
    from .rule_automation import backup_retention
    from .builder import imported_rules
    source = next(item for item in imported_rules() if item['id'] == 'BKP-004')
    rates = [parameters.get('change_low_pct', 2), parameters.get('change_base_pct', 5), parameters.get('change_high_pct', 10)]
    if rates != sorted(rates):
        raise ValueError('Daily-change scenarios must be ordered low <= base <= high.')
    rows = []
    for name, rate in zip(('low', 'base', 'high'), rates):
        candidate = deepcopy(solution)
        candidate.setdefault('facts', {})['daily_change_pct'] = rate
        calculation = backup_retention(source, candidate, {'daily_change_pct': rate, 'reduction_ratio_default': 1})
        rows.append({'scenario': name, 'assumption': {'daily_change_pct': rate}, 'calculation': calculation['calculation'],
                     'missing': calculation['missing'], 'bom_cost_delta': None})
    return _out('unknown', 'Low/base/high backup repository requirements are calculated without silently applying them. Repository purchase units and current catalog cost deltas still require a mapped offering.',
                missing=['scenario_repository_catalog_mapping', 'material_scenario_selection'], calculation={'scenarios': rows, 'varied_input': 'daily_change_pct'})


@adapter('GOV-010')
def question_priority(rule, solution, parameters):
    facts = solution.get('facts', {})
    candidates = [('scope', 'target_region_confirmed', 'Confirm primary and recovery regions.'),
                  ('scope', 'data_residency', 'Confirm residency for workloads, backups, logs and support.'),
                  ('service_objectives', 'criticality_tier', 'Confirm business criticality.'),
                  ('service_objectives', 'rpo_minutes', 'Confirm acceptable data loss.'),
                  ('service_objectives', 'rto_minutes', 'Confirm recovery time.'),
                  ('sizing', 'uniform_sizing_evidence', 'Confirm the sizing evidence basis.'),
                  ('commercial', 'billing_country', 'Confirm the billing entity country.')]
    pending = [{'category': category, 'field': field, 'question': question} for category, field, question in candidates
               if facts.get(field) is None or facts.get(field) is False or facts.get(field) == '']
    limit = parameters.get('questions_per_turn', 5)
    return _out('unknown' if pending else 'not_applicable', 'A deterministic priority queue is available; verifying what was actually asked requires the conversation turn record.',
                missing=['conversation_turn_record'] if pending else [], reviewable_missing=['conversation_turn_record'],
                calculation={'proposed_next_questions': pending[:limit], 'limit': limit, 'remaining': max(0, len(pending) - limit)})


@adapter('GOV-012')
def customer_exclusions(rule, solution, parameters):
    from .catalog import items_for
    catalog = items_for(solution.get('pricebook'))
    rows = [node for node in solution.get('nodes', []) if catalog.get(node['sku'], {}).get('sku') == 'NTT-LIC-BYOL-RECORD']
    if solution.get('facts', {}).get('customer_supplied_items') is False and not rows:
        return _out('not_applicable', 'No customer-supplied scope is declared.')
    return _out('unknown', 'Customer-supplied items need an owned exclusion with a due date and a scoped BYOL record. An unpriced template is not a zero-priced approved entitlement.',
                missing=['customer_exclusion_register_with_owner_and_due_date', 'approved_zero_price_byol_record'],
                reviewable_missing=['customer_exclusion_register_with_owner_and_due_date'], calculation={'byol_nodes': [node['id'] for node in rows]})


@adapter('GOV-013', facts=('go_live_date', 'software_inventory_complete'))
def contract_lifecycle(rule, solution, parameters):
    from .guest_os_policy import assess_guest_os
    facts = solution.get('facts', {})
    if not _text(facts.get('go_live_date')):
        return _out('unknown', 'Set the planned go-live date to calculate the support horizon.', missing=['go_live_date'])
    try:
        start = date.fromisoformat(facts['go_live_date'])
    except ValueError:
        raise ValueError('go_live_date must be YYYY-MM-DD.')
    months = solution.get('term')
    if type(months) is not int or not 1 <= months <= 120:
        raise ValueError('Contract term must be 1–120 whole months.')
    absolute = start.year * 12 + start.month - 1 + months
    year, month = divmod(absolute, 12)
    end = date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))
    rows, failures, missing = [], [], []
    for node, record in _workloads(solution):
        support = assess_guest_os(record.get('guest_os'), solution.get('platform', 'openshift_virtualization'))
        expiry = support.get('support_end')
        if not expiry:
            missing.append('version_support_end:' + node['id'])
        elif date.fromisoformat(expiry) < end:
            failures.append(node['id'])
        rows.append({'node': node['id'], 'guest_os': record.get('guest_os'), 'support_end': expiry, 'policy_version': support['policy_version']})
    missing.append('full_software_lifecycle_register_and_upgrade_lines')
    return _out('violated' if failures else 'unknown', 'Contract expiry is calculated from go-live, including month-end dates. A guest lifecycle assumption does not establish database, application or platform support for the term.',
                missing=missing, reviewable_missing=['full_software_lifecycle_register_and_upgrade_lines'] + [key for key in missing if key.startswith('version_support_end:')],
                calculation={'go_live': start.isoformat(), 'contract_end': end.isoformat(), 'guest_checks': rows, 'support_ends_in_term': failures})


@adapter('GOV-014')
def supported_recommendations(rule, solution, parameters):
    from .catalog import items_for
    from .management import included
    catalog = items_for(solution.get('pricebook'))
    unmatched = [node['id'] for node in solution.get('nodes', []) if not included(solution, node['id']) and node['sku'] not in catalog]
    return _out('unknown', 'Unmapped offerings are identified without invented capabilities. Free-text support and performance claims require a versioned claim-to-reference register.',
                missing=['catalog_mapping:' + ident for ident in unmatched] + ['recommendation_claim_reference_register'],
                reviewable_missing=['recommendation_claim_reference_register'], calculation={'unmapped_nodes': unmatched})


@adapter('COM-002')
def dependency_bundles(rule, solution, parameters):
    from .catalog import items_for
    from .management import included
    catalog = items_for(solution.get('pricebook'))
    nodes = {node['id']: node for node in solution.get('nodes', [])}
    failures, missing, rows = [], [], []
    for node in nodes.values():
        item = catalog.get(node['sku'])
        if not item:
            if not included(solution, node['id']):
                missing.append('dependency_catalog:' + node['id'])
            continue
        neighbours = [nodes[edge['target']] for edge in solution.get('edges', []) if edge.get('source') == node['id'] and edge.get('target') in nodes]
        for requirement in item.get('requires', []):
            choices = requirement.split('|')
            bundled = any(any(fnmatch.fnmatchcase(code, choice) for choice in choices) for code in item.get('includes', []))
            matches = [child for child in neighbours if child['zone'] == node['zone'] and
                       any(fnmatch.fnmatchcase(catalog.get(child['sku'], {}).get('sku', ''), choice) for choice in choices)]
            if not bundled and not matches:
                missing.append('dependency:' + node['id'] + ':' + requirement)
            if bundled:
                failures.extend(child['id'] for child in matches if not included(solution, child['id']))
            rows.append({'parent': node['id'], 'requires': requirement, 'bundled': bundled, 'explicit_nodes': [child['id'] for child in matches]})
    return _out('violated' if failures else 'unknown' if missing else 'satisfied', 'Dependencies are checked against catalog requires/includes and explicit same-site edges. A bundled dependency must not be charged again.',
                missing=missing, calculation={'dependencies': rows, 'double_charged': sorted(set(failures))})


@adapter('COM-005')
def commitment_options(rule, solution, parameters):
    from .catalog import items_for
    from .domain import price
    from .management import included
    catalog = items_for(solution.get('pricebook'))
    eligible = [node for node in solution.get('nodes', []) if not included(solution, node['id']) and catalog.get(node['sku'], {}).get('reservation_rates')]
    if not eligible:
        return _out('not_applicable', 'The pinned catalog contains no term-discount schedule for the selected offerings.', calculation={'options': [], 'pricebook': solution.get('pricebook')})
    rows = []
    for months in (12, 36, 60):
        candidate = deepcopy(solution)
        candidate['term'] = months
        candidate['discount'] = 0
        for node in candidate['nodes']:
            node.pop('commitment_months', None)
            if str(months) in catalog.get(node['sku'], {}).get('reservation_rates', {}):
                node['commitment_months'] = months
        result = price(candidate)
        rows.append({'term_months': months, 'currency': result['currency'], 'contract_ex_tax': result['contract'] if result['complete'] else None,
                     'catalog_commitments': [{'node': node['id'], 'months': node['commitment_months']} for node in candidate['nodes'] if node.get('commitment_months')],
                     'complete': result['complete'], 'unpriced_nodes': result['unpriced_nodes']})
    return _out('satisfied' if all(row['complete'] for row in rows) else 'unknown', 'Term scenarios use only pinned catalog reservation rates; discretionary quote discount is excluded from this comparison.',
                missing=[] if all(row['complete'] for row in rows) else ['term_option_pricing'], calculation={'options': rows}, formula='domain.price(candidate with 12/36/60 month term and eligible catalog commitment)')


@adapter('COM-006')
def contribution_margin(rule, solution, parameters):
    from .domain import price
    from .catalog import items_for
    priced = price(solution)
    catalog = items_for(solution.get('pricebook'))
    nodes = {node['id']: node for node in solution.get('nodes', [])}
    missing = ['approved_price:' + item['id'] for item in priced['unpriced_nodes']]
    below = [line['node'] for line in priced['lines'] if line['below_floor']]
    revenue, cost = Decimal(0), Decimal(0)
    for line in priced['lines']:
        item = catalog[nodes[line['node']]['sku']]
        unit_cost = item.get('cost_price')
        if (unit_cost is None or item.get('cost_status') != 'approved' or item.get('cost_currency') != priced['currency']):
            missing.append('approved_catalog_cost:' + line['node'])
            continue
        _number(unit_cost, 'catalog cost')
        periods = 1 if line['one_time'] else solution['term']
        revenue += Decimal(str(line['total'])) * periods
        cost += Decimal(str(unit_cost)) * line['quantity'] * periods
    margin = (revenue - cost) / revenue * 100 if revenue > 0 and not missing else None
    threshold = parameters.get('min_margin_pct')
    if threshold is None:
        missing.append('finance_margin_threshold')
    breach = bool(below) or margin is not None and threshold is not None and margin < Decimal(str(threshold))
    return _out('violated' if breach else 'unknown' if missing or margin is None else 'satisfied', 'A floor is not a cost. Contribution margin uses approved same-currency catalog cost inputs; a breach requires the authenticated Finance workflow.',
                missing=missing, calculation={'margin_percent': _money(margin) if margin is not None else None, 'threshold_percent': threshold,
                'below_floor_nodes': below, 'approval_required': breach, 'currency': priced['currency']}, formula='(contract revenue − approved contract cost) / contract revenue × 100')


@adapter('COM-007', facts=('billing_country',))
def billing_tax(rule, solution, parameters):
    from .domain import price
    from .pricing import tax_summary
    facts = solution.get('facts', {})
    country = str(facts.get('billing_country') or '').strip().upper()
    if country not in ('IN', 'INDIA'):
        return _out('unknown', 'A configured tax treatment is required for the actual billing entity; India is not inferred from deployment location.', missing=['billing_country', 'billing_tax_policy'])
    priced = price(solution)
    result = tax_summary(priced)
    missing = ['finance_billing_tax_policy']
    if not priced['complete']:
        missing.append('complete_ex_tax_pricing')
    return _out('unknown', 'India tax is shown separately from ex-tax values using the existing server tax calculation. Only an authenticated Finance review can confirm the billing tax policy.',
                missing=missing, reviewable_missing=['finance_billing_tax_policy'], calculation=result, formula='GST = round(ex-tax amount × 18%, 2)')


def _comparison(solution):
    from .migration import assess
    migration = solution.get('migration', {})
    if not migration.get('source_estate'):
        return None
    return assess(migration['source_estate'], solution, migration.get('settings', {}), migration.get('confirmations'))


@adapter('COM-010', 'COM-011', facts=('savings_claim_percent', 'savings_claim_product', 'savings_claim_scope'))
def supported_comparison(rule, solution, parameters):
    assessment = _comparison(solution)
    if assessment is None:
        return _out('unknown', 'A scoped baseline and server-calculated alternatives are required.', missing=['comparison_source_baseline'])
    benefit = assessment.get('licensing', {}).get('benefit', {})
    scenarios = benefit.get('scenarios', [])
    if rule['id'] == 'COM-010':
        return _out('unknown', 'Source licensing scenarios are recomputed, but they are alternative baselines, not alternative target architectures. A material target trade-off needs two comparable BoMs.', missing=['target_alternative_boms'], calculation={'licensing_scenarios': scenarios})
    facts = solution.get('facts', {})
    if not any(facts.get(key) is not None for key in ('savings_claim_product', 'savings_claim_scope', 'savings_claim_percent')):
        complete = bool(scenarios) and all(item.get('savings_percent') is not None for item in scenarios)
        return _out('satisfied' if complete else 'unknown',
                    'Every displayed platform-licensing scenario is recalculated from the source baseline and target subscription populations. Infrastructure costs are held equal; no full-TCO or performance benefit is claimed.',
                    missing=[] if complete else ['complete_savings_calculation'],
                    calculation={'scope': 'platform_licensing', 'scenarios': scenarios, 'basis': 'server_calculated',
                                 'source_fingerprint': solution.get('migration', {}).get('source_estate', {}).get('fingerprint')})
    selected = next((item for item in scenarios if item['product'] == facts.get('savings_claim_product')), None)
    missing, mismatch = [], False
    if facts.get('savings_claim_scope') != 'platform_licensing':
        missing.append('savings_claim_scope')
    if not facts.get('savings_claim_product'):
        missing.append('savings_claim_product')
    if not selected or selected.get('savings_percent') is None:
        missing.append('complete_selected_savings_calculation')
    claim = facts.get('savings_claim_percent')
    if claim is None:
        missing.append('savings_claim_percent')
    elif selected and selected.get('savings_percent') is not None:
        mismatch = abs(Decimal(str(_number(claim, 'savings claim', minimum=-1000000))) - Decimal(selected['savings_percent'])) > Decimal('.01')
    missing.append('proposal_improvement_trace_and_claim_scope')
    return _out('violated' if mismatch else 'unknown', 'The licensing claim is checked against a fresh server calculation, not a cached assessment. Full infrastructure savings or performance gains cannot be inferred from it.',
                missing=missing, reviewable_missing=['proposal_improvement_trace_and_claim_scope'],
                calculation={'selected_scenario': selected, 'claimed_percent': claim, 'mismatch': mismatch})


@adapter('COM-012', facts=('budget_monthly', 'budget_currency'))
def budget_gap(rule, solution, parameters):
    from .domain import price
    facts = solution.get('facts', {})
    priced = price(solution)
    if facts.get('budget_monthly') is None or not facts.get('budget_currency'):
        return _out('unknown', 'Record an ex-tax monthly budget and currency.', missing=['budget_monthly', 'budget_currency'])
    budget = _number(facts['budget_monthly'], 'budget_monthly')
    if facts['budget_currency'] != priced['currency']:
        return _out('unknown', 'Budget and quote currencies differ; an approved comparison FX rate is required.', missing=['budget_fx_rate'])
    tolerance = parameters.get('budget_tolerance_pct', 5)
    threshold = Decimal(str(budget)) * (1 + Decimal(str(tolerance)) / 100)
    gap = Decimal(str(priced['monthly'])) - Decimal(str(budget))
    over = Decimal(str(priced['monthly'])) > threshold
    missing = [] if priced['complete'] else ['complete_quote_pricing']
    if over:
        missing.append('ranked_requirement_preserving_alternative_boms')
    return _out('unknown' if missing else 'not_applicable', 'Budget comparison uses the complete current monthly ex-tax BoM. A gap never silently removes capacity, protection or service requirements.',
                missing=missing, calculation={'monthly_quote': priced['monthly'], 'budget': budget, 'tolerance_percent': tolerance,
                'tolerated_budget': _money(threshold), 'monthly_gap': _money(gap), 'currency': priced['currency'], 'over_tolerance': over})


@adapter('COM-013', facts=('current_cost_scope_confirmed', 'current_cost_categories', 'current_cost_currency'))
def current_cost_boundary(rule, solution, parameters):
    facts = solution.get('facts', {})
    amount = facts.get('annual_current_cost_inr')
    if amount is None:
        return _out('unknown', 'Record the current annual cost and its included scope.', missing=['annual_current_cost_inr'])
    _number(amount, 'annual_current_cost_inr')
    categories = facts.get('current_cost_categories')
    missing = []
    if facts.get('current_cost_scope_confirmed') is not True or not isinstance(categories, list) or not categories:
        missing.extend(['current_cost_scope_confirmed', 'current_cost_categories'])
    if facts.get('current_cost_currency') != 'INR':
        missing.append('current_cost_currency')
    return _out('unknown' if missing else 'satisfied', 'The existing cost is explicitly scoped. This rule does not claim a like-for-like saving until target categories and FX are reconciled.',
                missing=missing, calculation={'current_annual_cost': amount, 'currency': 'INR', 'included_categories': categories,
                'comparison_status': 'not_yet_like_for_like', 'savings_claim': None})
