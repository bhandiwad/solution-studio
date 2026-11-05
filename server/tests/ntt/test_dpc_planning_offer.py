"""The supplied 85-VM estate is an estimate, never synthetic evidence or approvals."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

import pytest

from services.ntt import builder, design, domain, migration, migration_design, proposal_policy, release, rules
from services.ntt.intake import estate_fingerprint

FIXTURE = json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_85_workloads.json').read_text())
OPTIONS = {'target': 'ntt_dpc', 'source_product': 'unknown', 'consolidate_clusters': True,
           'management_host_count': 3, 'use_planning_defaults': True, 'comparison_scope': 'platform_licensing'}


def candidate(**options):
    original = domain.new_solution('85 workload migration', 'dedicated', 'Rehost the imported estate in India; backup, no DR')
    original['management'] = {'profile': 'ntt_dpc'}
    original = design.apply_intake(original, FIXTURE)
    return migration_design.prepare(original, {'settings': {**OPTIONS, **options}},
                                    actor='test-architect', role='architect', confirmed_at='2026-10-16T12:00:00Z')


def policies():
    book = builder.imported_rules()
    for row in book:
        row.update(owner='Test policy owner', review_due='2035-01-01', review_note='Test policy ownership only, no commercial evidence.')
    return book


def test_original_85_workloads_and_honest_two_baselines():
    solution, assessment = candidate()
    assert [{k:w.get(k) for k in ('name','vcpu','ram_gib','disk_gib','guest_os')} for w in solution['workloads']] == [{k:w.get(k) for k in ('name','vcpu','ram_gib','disk_gib','guest_os')} for w in FIXTURE['workloads']]
    assert assessment['source']['selected_summary']['workloads'] == 85
    assert assessment['source']['core_count']['value'] == 288
    assert assessment['source']['core_count']['status'] == 'reported'
    assert not any('CPU model' in text for text in assessment['source']['discrepancies'])
    benefit = assessment['licensing']['benefit']
    assert [(r['product'], r['quantity']) for r in benefit['target_components']] == [('ove', 6), ('acm', 6), ('portworx', 6), ('aap', 85)]
    assert [(r['product'], r['target_annual'], r['savings_percent']) for r in benefit['scenarios']] == [('vvf', '53000.00', '13.20'), ('vcf', '53000.00', '53.82')]
    assert all('CPU model' not in ' '.join(r['assumptions']) for r in benefit['scenarios'])
    assert assessment['readiness']['planning_ready'] == 85
    assert all(not w['guest_os_support']['confirmed'] for w in assessment['workloads'])
    assert all(w['delivery_conditions'] for w in assessment['workloads'])
    assert design.compile_solution(solution) == solution
    assert domain.price(solution)['complete']
    assert not [r for r in domain.checks(solution) if r['level'] == 'blocking']
    results = rules.evaluate(solution, policies())
    assert not rules.blockers(results)
    conditions = proposal_policy.condition_register(results, domain.checks(solution))
    assert {c['owner'] for c in conditions} == {'architect', 'product', 'delivery', 'finance'}
    assert release.required_roles(solution) == {'architect', 'product', 'delivery', 'finance'}
    assert not solution['evidence']
    for row in results:
        if row.get('disposition'):
            assert row['gate_status'] in ('unknown', 'violated')


def test_two_host_management_quorum_and_bad_restore_remain_blocked():
    solution, _ = candidate(management_host_count=2)
    assert any(r['level'] == 'blocking' and 'quorum' in r['message'] for r in domain.checks(solution))
    solution, _ = candidate()
    solution['facts']['restore_mbps'] = 1
    row = next(r for r in rules.evaluate(solution, policies()) if r['id'] == 'BKP-010')
    assert row['status'] == 'violated' and not row.get('disposition')


def test_altered_rules_and_legacy_os_cannot_use_standard_offer_conditions():
    solution, _ = candidate()
    book = policies()
    custom = next(r for r in book if r['id'] == 'OCV-009')
    custom['definition']['then'] = 'A different backup policy must be checked.'
    row = next(r for r in rules.evaluate(solution, book) if r['id'] == 'OCV-009')
    assert not row.get('disposition')
    solution['workloads'][0]['guest_os'] = 'CentOS 7 (64-bit)'
    row = next(r for r in rules.evaluate(solution, policies()) if r['id'] == 'OCV-003')
    assert not row.get('disposition')


def test_core_arithmetic_duplicates_and_explicit_inventory_overlap_still_fail_closed():
    solution, _ = candidate()
    source = deepcopy(solution['migration']['source_estate'])
    for mutate in (lambda s: s['hosts'][0].update(physical_cores=999),
                   lambda s: s['hosts'].append(deepcopy(s['hosts'][0]))):
        broken = deepcopy(source); mutate(broken); broken['fingerprint'] = estate_fingerprint(broken)
        assert migration.assess(broken, solution, OPTIONS)['source']['core_count']['value'] is None
    strict = migration.assess(source, solution, {**OPTIONS, 'use_planning_defaults': False})
    assert strict['source']['core_count']['value'] == 288
    imported = migration.assess(source, solution, {**OPTIONS, 'source_product': 'imported'})
    assert imported['licensing']['benefit']['scenarios'][0]['savings_percent'] is None


def test_low_source_cost_produces_a_loss_not_invented_savings():
    _, assessment = candidate(source_rates={p: {'rate': 1, 'currency': 'USD', 'version': 'test', 'as_of':'2026-10-16',
        'evidence': 'Low source renewal estimate for sensitivity test.'} for p in ('vvf','vcf')})
    assert all(Decimal(r['savings_percent']) < 0 for r in assessment['licensing']['benefit']['scenarios'])


def test_selected_dr_scope_is_repeatable_and_does_not_grow_public_ips():
    selected = [w['id'] for w in FIXTURE['workloads'][:3]]
    solution, _ = candidate(dr_scope='selected', dr_workload_ids=selected)
    assert design.compile_solution(solution) == solution
    no_dr, _ = migration_design.prepare(solution, {'settings': OPTIONS}, actor='test', role='architect', confirmed_at='2026-10-16T12:00:00Z')
    assert not any(n['zone'] == 'Recovery' for n in no_dr['nodes'])
    assert design.compile_solution(no_dr) == no_dr


def test_only_noncritical_unverified_standard_checks_become_owned_warnings():
    solution,_=candidate()
    def check(ident,**values):
        row=next(r for r in builder.imported_rules() if r['id']==ident)
        row.update(status='unknown',gate_status='unknown',applicability={'status':'applicable'},automation={'mode':'manual'},**values)
        return proposal_policy.disposition(row,solution)
    assert check('GOV-004')['stage']=='proposal_condition'
    assert check('GOV-004')['owner']
    assert check('GOV-005') is None
    assert check('ORA-001') is None
    assert check('GOV-004',assurance={'issues':[{'status':'rejected'}]}) is None


def test_dr_conditions_never_override_failed_capacity_or_replication_math():
    solution,_=candidate(dr_scope='all')
    results=rules.evaluate(solution,policies())
    assert not rules.blockers(results)
    assert next(r for r in results if r['id']=='DR-001')['disposition']['owner']=='architect'
    assert next(r for r in results if r['id']=='DR-005')['status']=='satisfied'
    assert not solution['evidence']
    for ident,changes in (
        ('DR-001',{'replication_interval_minutes':1441}),
        ('DR-005',{'dr_storage_available_gib':0}),
        ('DR-006',{'replication_gb':100,'replication_seconds':3600,'link_gbps':0}),
    ):
        broken=deepcopy(solution);broken['facts'].update(changes)
        row=next(r for r in rules.evaluate(broken,policies()) if r['id']==ident)
        assert row['status']=='violated' and not row.get('disposition')
    no_dr,_=migration_design.prepare(solution,{'settings':OPTIONS},actor='test',role='architect',confirmed_at='2026-10-17T00:00:00Z')
    assert no_dr['facts']['dr_required'] is False
    assert no_dr['facts']['replication_required'] is False
    assert not no_dr['facts'].get('dr_protected_node_ids')
