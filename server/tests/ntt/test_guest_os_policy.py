from collections import Counter
import json
from pathlib import Path

import pytest

from services.ntt.guest_os_policy import assess_guest_os, VERSION
from services.ntt.migration_readiness import assess_workloads, summarize


@pytest.mark.parametrize('os', ['Red Hat Enterprise Linux 8 (64-bit)', 'RHEL 9', 'RHEL 10',
                              'Microsoft Windows Server 2019 (64-bit)', 'Windows Server 2022', 'Windows Server 2025',
                              'Ubuntu 24.04 LTS', 'SUSE Linux Enterprise 15 SP7'])
def test_standard_supported_versions_are_planning_assumptions_with_sources(os):
    policy = assess_guest_os(os)
    assert policy['status'] == 'assumed_supported' and not policy['confirmed']
    assert policy['as_of'] == '2026-10-16' and policy['policy_version'] == VERSION
    assert policy['minimum_target_version'] and policy['sources']
    assert 'Application' in policy['assumption'] and 'driver' in policy['assumption']


@pytest.mark.parametrize('os,status,text', [('Windows Server 2016', 'review_required', '12 January 2027'),
                                         ('Windows Server 2012', 'review_required', 'Standard support has ended'),
                                         ('CentOS 7 (64-bit)', 'review_required', '30 June 2024'),
                                         ('Ubuntu Linux (64-bit)', 'version_required', 'Ubuntu release'),
                                         ('SUSE Linux Enterprise 15 (64-bit)', 'version_required', 'service pack'),
                                         ('RHEL 7', 'review_required', 'extended-support'),
                                         ('RHEL 8.6', 'review_required', 'minor release'),
                                         ('RHEL 9 ARM64', 'review_required', 'CPU architecture')])
def test_legacy_and_unknown_versions_have_specific_actions(os, status, text):
    policy = assess_guest_os(os)
    assert policy['status'] == status and text in policy['action']
    assert not policy['confirmed']


def mapped(workloads):
    return {'platform': 'openshift_virtualization', 'workloads': workloads,
            'nodes': [{'id': f'intake-{i+1}', 'zone': 'Primary', 'label': w['name']} for i, w in enumerate(workloads)],
            'management': {'placement': {'Primary': {'placements': [{'workloads': [{'id': f'intake-{i+1}'} for i in range(len(workloads))]}]}}}}


def test_supported_guest_does_not_auto_confirm_application_or_release_and_manual_evidence_wins():
    workloads = [{'id': 'a', 'name': 'App', 'guest_os': 'RHEL 9', 'vcpu': 4, 'ram_gib': 16, 'disk_gib': 100}]
    rows = assess_workloads({'a'}, {'workloads': workloads}, mapped(workloads), {})
    assert rows[0]['guest_os_support']['status'] == 'assumed_supported'
    assert {c['kind'] for c in rows[0]['review_tasks']} == {'application_support', 'migration_method', 'data_residency', 'recovery'}
    assert rows[0]['status'] == 'needs_evidence' and rows[0]['compatibility']['status'] == 'unknown'
    explicit = {'workload_evidence': {'a': {'guest_support': {'status': 'unsupported', 'reference': 'Application driver requires unsupported guest kernel'}}}}
    row = assess_workloads({'a'}, {'workloads': workloads}, mapped(workloads), explicit)[0]
    assert row['status'] == 'blocked'
    assert next(c for c in row['compatibility']['checks'] if c['kind'] == 'guest_support')['status'] == 'unsupported'


def test_current_source_fixture_has_22_standard_assumptions_and_specific_remaining_reviews():
    fixture = json.loads((Path(__file__).parent / 'fixtures/rvtools_42_workloads.json').read_text())
    workloads = fixture['workloads']
    rows = assess_workloads({w['id'] for w in workloads}, {'workloads': workloads}, mapped(workloads), {})
    assert Counter(row['guest_os_support']['status'] for row in rows) == {'assumed_supported': 22, 'review_required': 9, 'version_required': 11}
    summary = summarize(rows, [])
    assert summary['guest_os_assumed_supported'] == 22 and summary['capacity_mapped'] == 42
    assert summary['review_pending'] == 42 and summary['ready_for_review'] == 0
    assert all(row['environment'] and row['networks'] and row['storage'] for row in rows)
    guest_tasks = [g for g in summary['review_groups'] if g['id'].startswith('guest_support')]
    assert sum(g['workload_count'] for g in guest_tasks) == 20
    assert not any(g['label'] == 'Guest OS support' for g in guest_tasks)


def test_hyperscaler_does_not_inherit_openshift_certification():
    policy = assess_guest_os('RHEL 9', 'aws')
    assert policy['status'] == 'review_required' and policy['minimum_target_version'] is None
    assert policy['support_tier'] == 'vendor_lifecycle_only'


def test_rhel9_major_lifecycle_is_pinned_without_granting_entitlement():
    policy = assess_guest_os('Red Hat Enterprise Linux 9 (64-bit)')
    assert policy['support_end'] == '2032-05-31'
    assert policy['lifecycle_reference']['checked_on'] == '2026-10-16'
    assert policy['lifecycle_reference']['source'].startswith('https://www.redhat.com/')
    assert 'active subscription' in policy['lifecycle_reference']['basis']
    assert policy['status'] == 'assumed_supported' and policy['confirmed'] is False
    assert assess_guest_os('RHEL 9', 'aws')['status'] == 'review_required'


@pytest.mark.parametrize('guest', ['RHEL 9.2', 'RHEL 7', 'RHEL', 'RHEL 9 ARM64'])
def test_pinned_major_date_does_not_grant_minor_legacy_or_unknown_support(guest):
    policy = assess_guest_os(guest)
    assert policy['support_end'] is None
    assert policy['status'] != 'assumed_supported'


def test_rhel9_term_check_passes_only_within_published_maintenance_horizon():
    from services.ntt.rule_workloads import guest_lifecycle
    solution = {'platform': 'openshift_virtualization', 'term': 36,
                'facts': {'go_live_date': '2026-11-01'},
                'nodes': [{'id': 'intake-1', 'sku': 'vm-s', 'quantity': 1, 'zone': 'Primary'}],
                'workloads': [{'name': 'app', 'guest_os': 'RHEL 9', 'vcpu': 2, 'ram_gib': 8}]}
    assert guest_lifecycle({'id': 'CMP-014'}, solution, {})['status'] == 'satisfied'
    solution['facts']['go_live_date'] = '2030-11-01'
    assert guest_lifecycle({'id': 'CMP-014'}, solution, {})['status'] == 'violated'
