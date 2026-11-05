from copy import deepcopy

import pytest

from services.ntt.builder import BASELINE, imported_rules
from services.ntt.rule_applicability import POLICIES, assess, condition_schema, validate_condition, applicability_fact_schema
from services.ntt.targets import executable_rule, forbidden_product


RULES = {rule['id']: rule for rule in imported_rules()}


def estate():
    workloads = [{'id': f'vm-{i}', 'name': f'app-{i}', 'vcpu': 2, 'ram_gib': 8,
                  'guest_os': 'Red Hat Enterprise Linux 9 (64-bit)',
                  'environment': 'production' if i < 18 else 'nonproduction'} for i in range(24)]
    return {'platform': 'openshift_virtualization', 'mode': 'dedicated',
            'pricebook': 'NTT-DPC-PLANNING-2026-10-15', 'facts': {'vm_count': 24, 'management_model': 'managed'},
            'workloads': workloads, 'nodes': [
                {'id': 'compute', 'sku': 'dpc-host', 'quantity': 3, 'placement': 'dedicated', 'zone': 'Primary'},
                {'id': 'backup', 'sku': 'dpc-rubrik', 'quantity': 1, 'placement': 'dedicated', 'zone': 'Primary'},
                {'id': 'subscription', 'sku': 'dpc-ove', 'quantity': 5, 'placement': 'dedicated', 'zone': 'Primary'},
                {'id': 'guests', 'sku': 'vm-s', 'quantity': 24, 'placement': 'dedicated', 'zone': 'Primary'},
            ], 'edges': [], 'management': {'profile': 'ntt_dpc', 'production': True,
                'nodes': {'compute': {'role': 'worker'}, 'backup': {'role': 'backup'}}},
            'migration': {'source_estate': {'source_type': 'vmware'}, 'settings': {'dr_scope': 'none'}}}


def outcome(ident, solution):
    return assess(RULES[ident], solution)


def test_every_imported_rule_has_an_explicit_typed_policy():
    assert set(POLICIES) == {rule['id'] for rule in BASELINE['rules']}
    solution = estate()
    before = deepcopy(solution)
    for rule in RULES.values():
        result = assess(rule, solution)
        assert result['status'] in {'applicable', 'not_applicable', 'unknown'}
        assert result['reason'] and result['execution_policy']['version'] == 1
        assert result['entity_ids'] == sorted(set(result['entity_ids']))
        assert result['missing'] == sorted(set(result['missing']))
        assert assess(rule, solution) == result
    assert solution == before


@pytest.mark.parametrize('ident', ['LIC-001', 'LIC-002', 'OCV-007'])
def test_rhel_dedicated_estate_does_not_trigger_windows_policies(ident):
    assert outcome(ident, estate())['status'] == 'not_applicable'


def test_rhel_and_vm_rules_return_all_24_workload_ids():
    result = outcome('LIC-005', estate())
    assert result['status'] == 'applicable'
    assert set(result['entity_ids']) == {f'vm-{i}' for i in range(24)}


@pytest.mark.parametrize('ident', ['LIC-003', 'BKP-011', 'ORA-004', 'MSG-001'])
def test_missing_application_inventory_is_unknown_not_absent(ident):
    result = outcome(ident, estate())
    assert result['status'] == 'unknown'
    assert 'facts.application_inventory_complete' in result['missing']
    solution = estate()
    solution['facts'].update(application_inventory_complete=True, application_engines=[])
    assert outcome(ident, solution)['status'] == 'not_applicable'


def test_declaring_inventory_complete_requires_explicit_engine_list():
    solution = estate()
    solution['facts']['application_inventory_complete'] = True
    result = outcome('LIC-003', solution)
    assert result['status'] == 'unknown' and result['missing'] == ['facts.application_engines']


def test_confirmed_software_presence_takes_precedence_over_empty_engine_list():
    solution = estate()
    solution['facts'].update(application_inventory_complete=True, application_engines=[])
    solution['nodes'].append({'id': 'sql', 'sku': 'sql', 'quantity': 1})
    assert outcome('LIC-003', solution)['status'] == 'applicable'
    solution['nodes'].pop()
    solution['facts']['application_engines'] = ['sqlserver']
    assert outcome('LIC-003', solution)['entity_ids'] == ['solution']


def test_component_engine_profile_selects_only_its_node_and_cannot_relabel_a_catalog_product():
    solution = estate()
    solution['facts'].update(application_inventory_complete=True, application_engines=[])
    solution['workload_inputs'] = {'guests': {'application_engine': 'sqlserver'}}
    assert outcome('LIC-003', solution)['entity_ids'] == ['guests']
    assert outcome('ORA-004', solution)['status'] == 'not_applicable'
    solution['nodes'].append({'id': 'purchased-sql', 'sku': 'sql', 'quantity': 1})
    solution['workload_inputs']['purchased-sql'] = {'application_engine': 'oracle'}
    assert set(outcome('LIC-003', solution)['entity_ids']) == {'guests', 'purchased-sql'}
    assert outcome('ORA-004', solution)['status'] == 'not_applicable'


def test_windows_shared_and_dedicated_are_distinct():
    solution = estate()
    solution['workloads'][0]['guest_os'] = 'Microsoft Windows Server 2022'
    assert outcome('LIC-001', solution)['status'] == 'applicable'
    assert outcome('LIC-002', solution)['status'] == 'not_applicable'
    solution['mode'] = 'shared'
    assert outcome('LIC-002', solution)['status'] == 'applicable'
    solution['facts']['byol'] = False
    assert outcome('LIC-001', solution)['status'] == 'not_applicable'


def test_unrecognized_os_cannot_prove_windows_absence():
    solution = estate()
    solution['workloads'][0]['guest_os'] = 'Other guest (64-bit)'
    assert outcome('LIC-001', solution)['status'] == 'unknown'
    solution['mode'] = 'shared'
    assert outcome('LIC-002', solution)['status'] == 'unknown'


def test_hybrid_windows_scope_uses_its_actual_target_placement():
    solution = estate()
    solution['mode'] = 'hybrid'
    solution['facts']['byol'] = False
    solution['workloads'][0]['guest_os'] = 'Windows Server 2022'
    assert outcome('LIC-002', solution)['status'] == 'unknown'
    solution['nodes'].append({'id': 'intake-1', 'sku': 'vm-s', 'quantity': 1, 'placement': 'shared'})
    assert outcome('LIC-002', solution)['status'] == 'applicable'
    assert outcome('LIC-001', solution)['status'] == 'not_applicable'
    solution['nodes'][-1]['placement'] = 'dedicated'
    assert outcome('LIC-001', solution)['status'] == 'applicable'
    assert outcome('LIC-002', solution)['status'] == 'not_applicable'


@pytest.mark.parametrize('sku,ident', [('NTT-DB-MSSQL-MGD', 'LIC-003'), ('NTT-DB-ORA-MGD', 'ORA-004'), ('NTT-MSG-RMQ', 'MSG-003')])
def test_supplied_catalog_engine_ids_are_normalized(sku, ident):
    solution = estate()
    solution['nodes'].append({'id': 'software', 'sku': sku, 'quantity': 1})
    assert outcome(ident, solution)['status'] == 'applicable'


def test_guest_inventory_shortfall_cannot_prove_windows_absence():
    solution = estate()
    solution['workloads'].pop()
    assert outcome('LIC-001', solution)['status'] == 'unknown'


def test_rubrik_has_generic_backup_checks_without_commvault_topology():
    solution = estate()
    assert outcome('BKP-008', solution)['status'] == 'not_applicable'
    assert outcome('BKP-004', solution)['status'] == 'applicable'
    compatible = outcome('OCV-009', solution)
    assert compatible['status'] == 'applicable'
    assert 'Rubrik' in compatible['execution_policy']['adaptation']
    solution['nodes'][1]['sku'] = 'backup'
    assert outcome('BKP-008', solution)['status'] == 'applicable'


def test_custom_source_template_resolves_catalog_family():
    solution = estate()
    solution['nodes'][1].update(sku='custom', template_sku='NTT-BKP-CV-LIC-FET')
    assert outcome('BKP-004', solution)['status'] == 'applicable'
    assert outcome('BKP-008', solution)['status'] == 'applicable'


def test_source_vmware_does_not_create_a_vmware_target_or_suppress_useful_checks():
    solution = estate()
    for ident in ('GOV-013', 'CMP-007', 'CMP-013', 'OCV-001', 'OCV-003', 'OCV-005', 'NET-007', 'DR-001', 'SAP-001', 'ORA-001'):
        assert executable_rule(RULES[ident])
        assert assess(RULES[ident], solution)['execution_policy']['adaptation']
    assert outcome('OCV-005', solution)['status'] == 'applicable'
    assert not any(forbidden_product(node) for node in solution['nodes'])
    solution['platform'] = 'aws'
    assert outcome('OCV-005', solution)['status'] == 'not_applicable'
    for ident in ('VMW-001', 'VMW-002', 'VMW-003', 'VMW-004', 'STO-005'):
        assert not executable_rule(RULES[ident])


def test_rule_prose_cannot_control_applicability():
    solution = estate()
    solution['brief'] = 'Oracle SQL Windows SAP VMware no DR Commvault'
    solution['answers'] = {'workload': solution['brief']}
    assert outcome('LIC-001', solution)['status'] == 'not_applicable'
    assert outcome('LIC-003', solution)['status'] == 'unknown'
    assert outcome('BKP-008', solution)['status'] == 'not_applicable'
    rule = deepcopy(RULES['OCV-005'])
    rule['definition']['then'] = 'vCenter NSX vSAN VMware target text is not executable.'
    assert executable_rule(rule) and assess(rule, solution)['status'] == 'applicable'


def test_no_dr_confirmation_is_distinct_from_missing_recovery_decision():
    solution = estate()
    assert outcome('DR-001', solution)['status'] == 'not_applicable'
    solution['migration']['settings'].pop('dr_scope')
    assert outcome('DR-001', solution)['status'] == 'unknown'
    solution['facts']['dr_required'] = True
    assert outcome('DR-001', solution)['status'] == 'applicable'


def test_recovery_nodes_take_precedence_over_stale_no_dr_default():
    solution = estate()
    solution['facts']['dr_required'] = False
    solution['nodes'].append({'id': 'recovery-vm', 'sku': 'vm-s', 'quantity': 1, 'zone': 'Recovery'})
    assert outcome('DR-001', solution)['status'] == 'applicable'


@pytest.mark.parametrize('resource', [
    {'sku': 'dpc-rubrik'}, {'sku': 'backup'}, {'sku': 'immutable'}, {'sku': 'backup-repo'},
    {'sku': 'NTT-OBJ-ARCH'}, {'sku': 'NTT-BKP-CV-LIC-VM'},
    {'sku': 'custom', 'template_sku': 'NTT-BKP-STORE-SEC'},
    {'sku': 'object', 'architecture_role': 'archive'},
])
def test_offsite_backup_only_is_not_application_dr(resource):
    solution = estate()
    solution['facts']['dr_required'] = False
    solution['nodes'].append({'id': 'offsite-copy', 'quantity': 1, 'zone': 'Recovery', **resource})
    assert outcome('DR-001', solution)['status'] == 'not_applicable'


def test_recovery_worker_and_database_are_dr_even_with_backup_and_no_dr_fact():
    for sku, role in [('dpc-host', 'worker'), ('db', 'database')]:
        solution = estate()
        solution['facts']['dr_required'] = False
        solution['nodes'].extend([
            {'id': 'offsite-copy', 'sku': 'dpc-rubrik', 'quantity': 1, 'zone': 'Recovery'},
            {'id': 'recovery-service', 'sku': sku, 'quantity': 1, 'zone': 'Recovery'},
        ])
        solution['management']['nodes']['recovery-service'] = {'role': role}
        assert outcome('DR-001', solution)['status'] == 'applicable'


def test_typed_custom_condition_and_missing_application_data():
    condition = {'op': 'all', 'conditions': [
        {'field': 'mode', 'op': 'equals', 'value': 'dedicated'},
        {'field': 'application_engine', 'op': 'in', 'value': ['sqlserver', 'oracle']},
    ]}
    rule = {'id': 'CUSTOM-DB', 'scope': 'all', 'enabled': True, 'condition': condition}
    assert validate_condition(condition) == condition
    assert assess(rule, estate())['status'] == 'unknown'
    solution = estate()
    solution['facts'].update(application_inventory_complete=True, application_engines=['oracle'])
    assert assess(rule, solution)['status'] == 'applicable'
    solution['mode'] = 'shared'
    assert assess(rule, solution)['status'] == 'not_applicable'


def test_additional_condition_cannot_expand_imported_rule_base_scope():
    rule = deepcopy(RULES['LIC-002'])
    rule['condition'] = {'field': 'target', 'op': 'equals', 'value': 'openshift_virtualization'}
    assert assess(rule, estate())['status'] == 'not_applicable'


@pytest.mark.parametrize('condition', [
    {'field': 'brief', 'op': 'equals', 'value': 'anything'},
    {'field': 'target', 'op': 'equals', 'value': 'vmware'},
    {'field': 'production', 'op': 'equals', 'value': 'true'},
    {'field': 'production', 'op': 'equals', 'value': 1},
    {'field': 'target', 'op': 'in', 'value': []},
    {'field': 'target', 'op': 'in', 'value': ['aws', 'aws']},
    {'op': 'eval', 'value': 'True'},
    {'op': 'all', 'conditions': []},
    {'field': 'target', 'op': 'equals', 'value': 'aws', 'execute': 'anything'},
])
def test_condition_rejects_untyped_or_executable_input(condition):
    with pytest.raises(ValueError):
        validate_condition(condition)


def test_condition_size_and_depth_are_bounded():
    leaf = {'field': 'target', 'op': 'equals', 'value': 'aws'}
    too_deep = leaf
    for _ in range(4):
        too_deep = {'op': 'all', 'conditions': [too_deep]}
    with pytest.raises(ValueError):
        validate_condition(too_deep)
    too_many = {'op': 'any', 'conditions': [{'op': 'all', 'conditions': [leaf] * 10}] * 3}
    with pytest.raises(ValueError):
        validate_condition(too_many)
    schema = condition_schema()
    schema['fields'][0]['values'].append('vmware')
    assert 'vmware' not in condition_schema()['fields'][0]['values']


def test_unknown_imported_rule_is_not_silently_enabled_by_category():
    rule = {'id': 'NEW-001', 'definition': {'when': 'always'}, 'enabled': True, 'scope': 'all'}
    result = assess(rule, estate())
    assert result['status'] == 'unknown'
    assert result['missing'] == ['rule.execution_policy']


def test_every_declared_fact_predicate_has_a_typed_requirement_schema():
    def keys(expression):
        if isinstance(expression, str):
            return {expression[5:]} if expression.startswith('fact:') else set()
        return set().union(*(keys(child) for child in expression[1:]))
    required = set().union(*(keys(expression) for expression in POLICIES.values()))
    schema = applicability_fact_schema()
    assert required <= set(schema)
    assert all(item['type'] in {'boolean', 'text', 'number', 'string_list'} and item['label'] for item in schema.values())
    schema['application_engines']['values'].append('unexpected')
    assert 'unexpected' not in applicability_fact_schema()['application_engines']['values']
