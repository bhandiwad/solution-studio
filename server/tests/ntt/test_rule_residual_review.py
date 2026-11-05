from copy import deepcopy
from datetime import date, timedelta

from services.ntt import builder, domain, dpc, rule_evidence, rules
from services.ntt.review_tasks import owner, tasks


def case():
    solution = dpc.activate(domain.new_solution('External evidence', 'dedicated', '10 VMs, 1 TB storage, backup, no DR'))
    rule = deepcopy(next(row for row in builder.imported_rules() if row['id'] == 'OCP-009'))
    rule.update(owner='Platform owner', review_due='2035-01-01', review_note='Reviewed published platform policy.')
    return solution, rule


def attest(solution, rule, *, status='satisfied', **patch):
    result = rules.evaluate(solution, [rule])[0]
    solution['evidence'] = {rule['id']: {
        'actor': 'authenticated-reviewer', 'role': owner(rule), 'status': status,
        'note': 'Reviewed API and ingress VIP, DNS and certificate scope in architecture record A-12.',
        'valid_until': (date.today() + timedelta(days=30)).isoformat(),
        'binding': rule_evidence.binding(rule, solution, result),
        'reviewed_obligations': result['reviewable_missing'], **patch,
    }}


def test_external_review_resolves_only_residual_gate_and_retains_calculation():
    solution, rule = case()
    before = rules.evaluate(solution, [rule])[0]
    assert before['status'] == before['gate_status'] == 'unknown'
    assert before['review_ready'] and before['missing'] == before['reviewable_missing']
    attest(solution, rule)
    after = rules.evaluate(solution, [rule])[0]
    assert after['status'] == 'unknown' and after['gate_status'] == 'satisfied'
    assert after['calculation'] == before['calculation']
    assert after['assurance']['reviewed_obligations'] == before['missing']


def test_missing_obligation_scope_wrong_role_and_expiry_never_release():
    for patch in ({'reviewed_obligations': []}, {'role': 'sales'}, {'valid_until': '2020-01-01'}):
        solution, rule = case()
        attest(solution, rule, **patch)
        assert rules.evaluate(solution, [rule])[0]['gate_status'] == 'unknown'


def test_design_changes_invalidate_external_review_and_failed_graph_cannot_be_reviewed():
    solution, rule = case()
    attest(solution, rule)
    solution['facts']['availability_percent'] = 99.99
    assert rules.evaluate(solution, [rule])[0]['gate_status'] == 'unknown'
    removed = {ident for ident, row in solution['management']['nodes'].items() if row['role'] == 'api_load_balancer'}
    assert removed
    solution['nodes'] = [row for row in solution['nodes'] if row['id'] not in removed]
    result = rules.evaluate(solution, [rule])[0]
    assert result['status'] == result['gate_status'] == 'violated'
    assert not result['review_ready']


def test_external_rejection_blocks_and_policy_ownership_still_applies():
    solution, rule = case()
    attest(solution, rule, status='violated')
    assert rules.evaluate(solution, [rule])[0]['gate_status'] == 'violated'
    rule['owner'] = ''
    attest(solution, rule)
    result = rules.evaluate(solution, [rule])[0]
    assert result['gate_status'] == 'unknown'
    assert any(issue['kind'] == 'policy' for issue in result['assurance']['issues'])


def test_remaining_review_has_a_role_owned_action_and_cannot_be_waived():
    solution, rule = case()
    evaluated = rules.evaluate(solution, [rule])[0]
    task = tasks(solution, [], [evaluated], {}, 1)[0]
    assert task['target'] == 'evidence' and not task['waivable']
