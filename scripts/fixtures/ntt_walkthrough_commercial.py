"""Synthetic commercial inputs for the clean 24-VM validation walkthrough.

This helper changes only the proposed solution. It does not edit the catalogue,
rulebook, source estate, approvals, evidence, release or CPQ records. References
below are test-scenario declarations, not NTT contracts or vendor certifications.
"""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP

SCENARIO_VERSION = 'ntt-clean24-commercial-validation-2026-10-16-v1'
REVIEW_SOURCES = {
    'customer_scope': {
        'reference': SCENARIO_VERSION + ':customer-scope',
        'name': 'Synthetic customer scope declaration',
        'purpose': '24 existing RHEL 9 workloads; Mumbai; rehost; NTT-managed; backup-only recovery; no application DR.',
        'boundary': 'Test data supplied for workflow validation. Does not confirm a real customer requirement.',
    },
    'commercial': {
        'reference': SCENARIO_VERSION + ':commercial-inputs',
        'name': 'Synthetic commercial planning declaration',
        'purpose': '36-month contract, zero discretionary discount, India billing entity and 30-day quote validity. USD planning BoM remains unchanged.',
        'boundary': 'Not an approved NTT pricebook, tax opinion, purchase order or vendor offer.',
    },
    'licensing_comparison': {
        'reference': SCENARIO_VERSION + ':licensing-comparison',
        'name': 'Recomputed source-license comparison',
        'purpose': 'Use the server-calculated imported VVF baseline versus OVE/ACM/Portworx/AAP. Other costs are comparable/excluded, never zero.',
        'boundary': 'Directional planning values and pinned FX assumptions; not contracted spend or a guaranteed saving.',
    },
}


def enrich(solution):
    """Return a new proposal with explicit scenario inputs and fresh lineage."""
    from services.ntt import dpc, migration
    original_source = deepcopy(solution.get('migration', {}).get('source_estate'))
    result = deepcopy(solution)
    result.update(discount=0, term=36)
    facts = result.setdefault('facts', {})
    facts.update(
        business_service='Employee portal estate · synthetic validation scope',
        service_owner='Synthetic customer application owner', criticality_tier='T3', uniform_service_scope=True,
        migration_approach='rehost', uniform_migration_approach=True,
        sizing_evidence_type='allocated', uniform_sizing_evidence=True,
        target_region_confirmed=True, data_residency='India', residency_scope_confirmed=True,
        management_model='managed', customer_supplied_items=False, byol=False,
        go_live_date='2026-11-01', software_inventory_complete=True,
        billing_country='IN', quote_validity_days=30,
        budget_specified=True, budget_monthly=30000, budget_currency='USD',
    )
    # Preserve a more specific technical plan produced by the other scenario helpers.
    facts.setdefault('rpo_minutes', 1440)
    facts.setdefault('rto_minutes', 1440)
    facts.setdefault('dr_required', False)
    result.setdefault('answers', {}).update(
        management='Synthetic scope: NTT operates the platform and guest OS; application operations remain customer-owned.',
        workload='Synthetic inventory validation: rehost the 24 imported RHEL 9 workloads and retain every source workload identity.',
    )
    result = dpc.materialize(result)
    saved = result.get('migration', {})
    if saved.get('source_estate'):
        assessment = migration.assess(saved['source_estate'], result, saved.get('settings', {}), saved.get('confirmations'))
        benefit = assessment.get('licensing', {}).get('benefit', {})
        scenarios = benefit.get('scenarios', [])
        scenario = next((row for row in scenarios if row.get('product') == 'imported'), scenarios[0] if scenarios else None)
        if scenario:
            facts = result['facts']
            if scenario.get('savings_percent') is not None:
                facts.update(savings_claim_scope='platform_licensing', savings_claim_product=scenario['product'],
                             savings_claim_percent=float(Decimal(scenario['savings_percent'])))
            else:
                for key in ('savings_claim_scope', 'savings_claim_product', 'savings_claim_percent'):
                    facts.pop(key, None)
            annual = scenario.get('savings_annual')
            if annual is not None:
                result['answers']['budget'] = (
                    f"Synthetic licensing comparison: {benefit.get('currency')} {annual} annual net benefit "
                    f"for {scenario['product']}; source {scenario.get('source_annual')}, target {scenario.get('target_annual')}, "
                    f"retained {scenario.get('retained_annual')}. "
                    + ('The target costs more; no savings claim is made.' if Decimal(annual) < 0
                       else 'This is a planning comparison, not a guaranteed saving.')
                )
            # A synthetic source run-cost declaration covers licences only. It
            # cannot be used to claim like-for-like infrastructure cost savings.
            if scenario.get('source_annual') is not None and benefit.get('currency') == 'USD':
                facts.update(annual_current_cost_inr=float((Decimal(scenario['source_annual']) * 84).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)),
                             current_cost_currency='INR', current_cost_categories=['platform_licences'], current_cost_scope_confirmed=True)
    if result.get('migration', {}).get('source_estate') != original_source:
        raise AssertionError('The synthetic commercial helper must preserve immutable source inventory.')
    return result


def remaining_external_review_obligations(solution, policies=None):
    """Inspect real results without manufacturing evidence or policy approvals."""
    from services.ntt.builder import imported_rules
    from services.ntt.rules import evaluate
    from services.ntt.review_tasks import owner
    results = evaluate(solution, policies if policies is not None else imported_rules())
    rows = []
    for result in results:
        if result['id'].startswith(('GOV-', 'COM-')) and result.get('gate_status', result['status']) in ('unknown', 'violated'):
            reviewable = set(result.get('reviewable_missing', []))
            rows.append({
                'rule_id': result['id'], 'name': result['name'], 'status': result['status'],
                'gate_status': result.get('gate_status'), 'owner_role': owner(result),
                'reviewable_obligations': sorted(reviewable),
                'required_corrections': [key for key in result.get('missing', []) if key not in reviewable],
                'policy_issues': deepcopy(result.get('assurance', {}).get('issues', [])),
                'finding': result['finding'],
            })
    return rows


def report(solution, policies=None):
    from services.ntt.domain import price
    pricing = price(solution)
    return {'scenario_version': SCENARIO_VERSION, 'sources': deepcopy(REVIEW_SOURCES),
            'planning_fx_inr_per_usd': 84, 'fx_status': 'synthetic scenario assumption, not treasury-approved',
            'currency': pricing['currency'], 'monthly_ex_tax': pricing['monthly'],
            'pricing_complete': pricing['complete'], 'quote_validity_days': solution['facts'].get('quote_validity_days'),
            'remaining': remaining_external_review_obligations(solution, policies),
            'quote_ready': False, 'source_inventory_preserved': True}
