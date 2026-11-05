from copy import deepcopy
import pytest
from services.ntt import guided_choices, migration_journey
from services.ntt.domain import new_solution
from services.ntt.conversation import apply_proposal
from services.ntt.design import compile_solution
from services.ntt.migration_design import source_for_solution

BRIEF = 'I need to migrate my app from my current on-prem VMWare to NTT. I have 30 VMs running on 3 hosts. I need DR and backup as well with proper security'


@pytest.mark.parametrize('text', [BRIEF, 'I want to migrate from VMware', 'Move from vSphere to NTT DPC', 'VMware migration assessment'])
def test_conversation_entry_identifies_vmware_as_source_only(text):
    solution = new_solution('Migration from chat', 'dedicated', text)
    assert solution['migration']['source_type'] == 'vmware'
    assert solution['migration']['settings']['target'] == 'ntt_dpc'
    assert solution['platform'] == 'openshift_virtualization'


@pytest.mark.parametrize('text', ['Do not migrate from VMware', 'We are not moving from VMware', 'VMware integration is needed', 'Migrate to VMware', 'Migrate from AWS, not VMware', 'Need 10 VMs and backup'])
def test_unrelated_or_negative_requests_do_not_enable_migration(text):
    assert not migration_journey.vmware_request(text)


def test_legacy_conversation_deal_exposes_journey_without_mutating_or_inventing_inventory():
    solution = new_solution('Migration from chat', 'dedicated', BRIEF)
    solution.pop('migration')
    solution.setdefault('management', {})['profile'] = 'ntt_dpc'
    solution = compile_solution(solution)
    before = deepcopy(solution)
    assert migration_journey.context(solution)['settings']['dr_scope'] == 'all'
    source = source_for_solution(solution)
    assert source['source_type'] == 'vmware'
    assert source['summary']['workloads'] == 30
    assert source['hosts'] == []
    assert solution == before


def test_hyperscaler_target_and_saved_inventory_are_preserved():
    solution = new_solution('Existing cloud', 'shared', '10 VMs')
    solution['platform'] = 'aws'
    assert migration_journey.context(solution, 'Migrate from VMware')['settings']['target'] == 'aws'
    solution['migration'] = {'version': 1, 'intent': 'migration', 'source_type': 'vmware', 'source_estate': {'fingerprint': 'saved'}, 'settings': {'target': 'azure'}}
    assert migration_journey.context(solution) == solution['migration']


def test_checkbox_answers_are_deterministic_preview_then_apply():
    solution = new_solution('Decisions', 'dedicated', '10 VMs with backup, no DR')
    before = deepcopy(solution)
    proposed = guided_choices.proposal(solution, {'answers': {}, 'facts': {}, 'components': []}, {'backup': 'backup_all', 'recovery': 'dr_all', 'network': 'network_private'})
    preview = apply_proposal(solution, proposed)
    assert 'All application' in preview['answers']['dr_scope']
    assert 'Protect all' in preview['answers']['backup_scope']
    assert 'Private application access' in preview['answers']['network']
    assert any(node.get('recovery_of') for node in preview['nodes'])
    assert solution == before
    retention = guided_choices.proposal(preview, {'answers': {}, 'facts': {}, 'components': []}, {'backup_retention': 'retention_30'})
    applied = apply_proposal(preview, retention)
    assert applied['facts']['retention_days'] == 30
    assert applied['answers']['retention'] == '30-day backup retention.'
    removal = guided_choices.proposal(applied, {'answers': {}, 'facts': {}, 'components': []}, {'recovery': 'dr_none'})
    assert not any(node['zone'] == 'Recovery' for node in apply_proposal(applied, removal)['nodes'])


def test_review_choices_never_confirm_scope_licensing_or_catalog_approval():
    empty = {'answers': {}, 'facts': {}, 'components': []}
    assert guided_choices.proposal({}, empty, {'catalog': 'review_catalog', 'guest_licensing': 'review_guest_support', 'network': 'network_public'}) == empty
    for selection in ({'role': 'finance'}, {'backup': 'dr_all'}, {'recovery': ['dr_all', 'dr_none']}, None):
        with pytest.raises(ValueError):
            guided_choices.validate(selection)


def test_known_scope_choices_do_not_generate_extra_products():
    solution = new_solution('Choices', 'dedicated', '30 VMs with backup')
    result = guided_choices.direct_response(solution, {'backup': 'backup_all', 'network': 'network_private'}, 'Selected choices', 2)
    assert result['provider'] == 'rules'
    assert result['proposal']['components'] == []
    assert result['proposal']['answers']['network'].startswith('Private application')
    assert guided_choices.direct_response(solution, {'catalog': 'review_catalog'}, 'Review products', 2) is None
    assert guided_choices.direct_response(solution, {}, 'Free text', 2) is None
