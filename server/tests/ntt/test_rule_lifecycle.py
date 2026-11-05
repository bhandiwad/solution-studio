from copy import deepcopy

import pytest

from services.ntt import builder, domain, dpc, rule_evidence, rules


def case():
    solution = dpc.activate(domain.new_solution('Lifecycle', 'dedicated', '10 VMs, 1 TB storage, backup, no DR'))
    policies = [deepcopy(row) for row in builder.imported_rules() if row['id'] in ('GOV-006', 'COM-008', 'COM-009', 'CMP-006')]
    for row in policies:
        row.update(owner='Named policy owner', review_due='2035-01-01', review_note='Current contract policy reviewed.')
    return solution, policies


def test_lifecycle_uses_current_results_and_never_invents_quote_readiness():
    solution, policies = case()
    solution['facts'].pop('quote_validity_days',None)
    result = {r['id']: r for r in rules.evaluate(solution, policies)}
    assert result['GOV-006']['status'] == result['COM-009']['status'] == 'satisfied'
    assert not result['GOV-006']['calculation']['quote_ready']
    assert result['COM-008']['missing'] == ['quote_validity_days']
    assert 'COM-008' in {row['rule_id'] for row in result['COM-009']['calculation']['pending_checks']}


def test_final_quote_stamps_are_generated_only_from_release_context():
    solution, policies = case()
    solution['facts']['quote_validity_days'] = 30
    solution['released_at'] = '2020-01-01'
    before = {r['id']: r for r in rules.evaluate(solution, policies)}
    assert before['COM-008']['status'] == 'not_applicable'
    assert 'valid_until' not in before['COM-008']['calculation']
    context = {'released_at': '2026-10-16T10:00:00+00:00', 'rulebook_version': 9, 'evaluator_version': rules.EVALUATOR_VERSION}
    after = {r['id']: r for r in rules.evaluate(solution, policies, release_context=context)}
    stamp = after['COM-008']
    assert stamp['status'] == stamp['gate_status'] == 'satisfied'
    assert stamp['calculation']['valid_until'] == '2026-11-15T10:00:00+00:00'
    assert stamp['calculation']['rulebook_version'] == 9 and not stamp['calculation']['quote_ready']


@pytest.mark.parametrize('value', [0, 366, 30.5, True])
def test_quote_validity_is_a_bounded_whole_number(value):
    with pytest.raises(ValueError):
        rules.validate_facts({'quote_validity_days': value})


def test_workload_profiles_are_typed_scoped_and_preserved():
    solution, _ = case()
    node = next(row['id'] for row in solution['nodes'] if row['id'].startswith('initial-vm'))
    solution['workload_inputs'] = {node: {'application_min_vcpu': 4, 'application_min_ram_gib': 16}}
    valid = domain.validate(solution)
    assert valid['workload_inputs'] == solution['workload_inputs']
    digest = rule_evidence.input_hash(solution)
    solution['workload_inputs'][node]['application_min_ram_gib'] = 32
    assert rule_evidence.input_hash(solution) != digest
    for data in ({'not-a-node': {'application_min_vcpu': 4}}, {node: {'approved': True}},
                 {node: {'price': 10}}, {node: {'application_min_vcpu': -1}}, {node: {'application_min_vcpu': True}}):
        candidate = deepcopy(solution)
        candidate['workload_inputs'] = data
        with pytest.raises(ValueError):
            domain.validate(candidate)


def test_expired_quotes_cannot_be_sent_to_cpq():
    from datetime import datetime, timezone
    from services.ntt import release, cpq
    assert release.is_expired({'valid_until':'2026-10-16T12:00:00+00:00'}, now=datetime(2026,10,16,12,tzinfo=timezone.utc))
    assert release.is_expired({'valid_until':'2026-10-16'})
    assert release.is_expired({'valid_until':'invalid'})
    assert not release.is_expired({'valid_until':'2035-01-01T00:00:00+00:00'}, now=datetime(2026,10,16,tzinfo=timezone.utc))
    calls=[]
    with pytest.raises(ValueError,match='expired'):
        cpq.deliver({'snapshot':{'valid_until':'2020-01-01T00:00:00+00:00'}}, 'stable-id', {}, lambda *args:calls.append(args))
    assert calls==[]
