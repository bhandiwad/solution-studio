"""Cross-rule checks run after evaluation; release facts come from the transaction."""
from copy import deepcopy
from datetime import datetime, timedelta


def finalize(results, solution, *, release_context=None):
    from .assumptions import collect
    from .domain import price, checks
    from .review_tasks import owner
    pricing = None
    lifecycle = {row['id']: row for row in results if row['id'] in ('GOV-006', 'COM-008', 'COM-009')
                 and row.get('automation', {}).get('supported') and row.get('applicability', {}).get('status') == 'applicable'}

    def assign(row, status, finding, calculation, missing=()):
        row.update(status=status, finding=finding, calculation=calculation, missing=list(missing), review_ready=False,
                   reviewable_missing=[], gate_status=status)
        if status == 'satisfied' and row.get('assurance', {}).get('issues'):
            row['gate_status'] = 'unknown'

    if 'COM-008' in lifecycle:
        row = lifecycle['COM-008']
        days = solution.get('facts', {}).get('quote_validity_days')
        if type(days) is not int or not 1 <= days <= 365:
            assign(row, 'unknown', 'Set the requested quote validity before commercial release.', {}, ['quote_validity_days'])
        elif release_context is None:
            assign(row, 'not_applicable', 'Final quote stamps are checked in the controlled release transaction. This design is not an issued quote.',
                   {'requested_validity_days': days, 'catalog_version': solution.get('pricebook'), 'stage': 'design'})
        else:
            issued = datetime.fromisoformat(release_context['released_at'])
            assign(row, 'satisfied', 'The immutable release carries the catalog, rulebook, evaluator, timestamp and expiry. CPQ reconciliation is still required.',
                   {'catalog_version': solution.get('pricebook'), 'rulebook_version': release_context['rulebook_version'],
                    'evaluator_version': release_context['evaluator_version'], 'release_state': 'release_prepared',
                    'released_at': issued.isoformat(), 'valid_until': (issued + timedelta(days=days)).isoformat(), 'quote_ready': False})

    if 'COM-009' in lifecycle:
        pending = [{'rule_id': row['id'], 'name': row['name'], 'status': row.get('gate_status', row['status']),
                    'severity': row['severity'], 'owner': owner(row), 'finding': row['finding'],
                    'disposition': deepcopy(row.get('disposition')), 'missing': deepcopy(row.get('missing', [])), 'assurance': deepcopy(row.get('assurance', {}).get('issues', []))}
                   for row in results if row['id'] not in ('COM-009', 'GOV-006')
                   and row.get('gate_status', row['status']) in ('unknown', 'violated')]
        declaration = {'assumptions': collect(solution), 'pending_checks': pending,
                       'customer_exclusions': solution.get('facts', {}).get('management_exclusions') or None,
                       'unpriced_components': price(solution)['unpriced_nodes']}
        assign(lifecycle['COM-009'], 'satisfied', 'The disclosure register includes current assumptions, unpriced lines and every pending rule. It is included with the proposal.', declaration)

    if 'GOV-006' in lifecycle:
        pricing = price(solution)
        blockers = [row['id'] for row in results if row['id'] != 'GOV-006' and row['severity'] == 'blocking'
                    and not row.get('disposition') and row.get('gate_status', row['status']) in ('unknown', 'violated')]
        structural = [row['key'] for row in checks(solution) if row['level'] == 'blocking']
        state = 'indicative_estimate' if blockers or structural or not pricing['complete'] else 'proposal_review' if any(row.get('disposition') for row in results) else 'validation_complete'
        assign(lifecycle['GOV-006'], 'satisfied', 'Design state is derived from current validation and pricing. Quote readiness requires the separate release and CPQ workflow.',
               {'state': state, 'pricing_complete': pricing['complete'], 'blocking_rules': blockers, 'blocking_design_checks': structural, 'quote_ready': False})
    return results
