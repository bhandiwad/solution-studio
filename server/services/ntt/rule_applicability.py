"""Versioned applicability policies; imported prose is audit material, never code."""
from copy import deepcopy

from .rule_context import Context, Decision, combine, ENGINE_ALIASES

VERSION = 1
APPLICATION_ENGINES = tuple(sorted(set(ENGINE_ALIASES.values())))

_BOOLEAN_FACT_LABELS = {
    'application_inventory_complete': 'Application inventory confirmed complete',
    'customer_supplied_items': 'Customer supplies licences or infrastructure',
    'rightsizing_requested': 'Rightsizing requested', 'ha_required': 'HA pairs or clusters required',
    'gpu_required': 'GPU required', 'scheduled_workloads': 'Workloads have a scheduled run window',
    'container_workloads': 'Native container workloads required', 'pvc_required': 'Persistent container volumes required',
    'disconnected_cluster': 'Disconnected cluster required', 'multicluster_security_required': 'Multi-cluster or image security required',
    'preserve_network_identity': 'Keep existing workload networks or IP addresses',
    'snapshot_policy': 'Snapshots required', 'multiwriter_required': 'Shared multiwriter disks required',
    'encryption_at_rest': 'Encryption at rest required', 'internet_facing': 'Applications exposed to the internet',
    'public_ips_required': 'Public IP addresses required', 'private_connectivity_required': 'Private WAN or cross-connect required',
    'site_vpn_required': 'Site-to-site VPN required', 'multi_instance_service': 'Application has multiple service instances',
    'cross_site_app_database': 'Application and database span different sites', 'dual_links': 'Network has two links for resilience',
    'metered_network': 'Network traffic is billed by consumption', 'multiple_customer_sites': 'Multiple customer sites connect to the platform',
    'firewall_required': 'Firewall required', 'http_service': 'Application serves HTTP or HTTPS',
    'sensitive_data': 'Application processes personal or payment data', 'smb_required': 'SMB file shares required',
    'sso_required': 'Workloads require directory or SSO integration', 'customer_managed_keys': 'Customer-managed encryption keys required',
    'hsm_required': 'Hardware security module required', 'dr_required': 'Application DR required',
    'replication_required': 'Data replication required', 'ransomware_protection': 'Ransomware protection required',
    'immutable_required': 'Immutable backup required', 'read_replica_required': 'Read replicas required',
    'oracle_enterprise': 'Oracle Enterprise Edition used', 'oracle_standard2': 'Oracle Standard Edition 2 used',
    'oracle_data_guard': 'Oracle Data Guard used', 'licence_cost_optimization': 'Compare licensing alternatives',
    'byol': 'Customer brings software licences', 's4hana_migration': 'Migrate SAP ECC to S/4HANA',
    'budget_specified': 'Customer supplied a budget', 'tls_required': 'TLS endpoints required',
}


def applicability_fact_schema():
    """Typed facts shared by server validation and the requirement editor."""
    fields = {key: {'label': label, 'type': 'boolean'} for key, label in _BOOLEAN_FACT_LABELS.items()}
    fields.update({
        'application_engines': {'label': 'Applications and data services', 'type': 'string_list', 'values': list(APPLICATION_ENGINES)},
        'management_model': {'label': 'Operating model', 'type': 'text', 'values': ['managed', 'customer']},
        'application_scope': {'label': 'Application scope', 'type': 'text', 'values': ['listed_services', 'discovery_required']},
        'criticality_tier': {'label': 'Business criticality', 'type': 'text', 'values': ['T1', 'T2', 'T3', 'T4']},
        'data_residency': {'label': 'Required data residency', 'type': 'text'},
        'compliance_frameworks': {'label': 'Compliance frameworks', 'type': 'string_list', 'values': ['PCI-DSS', 'ISO 27001', 'RBI', 'SEBI', 'HIPAA', 'GDPR', 'DPDP', 'other']},
        'vm_count': {'label': 'Requested virtual machines', 'type': 'number', 'minimum': 0, 'maximum': 10000},
        'rpo_minutes': {'label': 'Recovery point objective (minutes)', 'type': 'number', 'minimum': 0, 'maximum': 1e9},
        'retention_days': {'label': 'Retention per copy (days)', 'type': 'number', 'minimum': 0, 'maximum': 1e9},
        'annual_current_cost_inr': {'label': 'Current annual operating cost (INR)', 'type': 'number', 'minimum': 0, 'maximum': 1e9},
    })
    return fields


def ALL(*items):
    return ('all', *items)


def ANY(*items):
    return ('any', *items)


# A rule's trigger describes the entities to validate, not the failure being checked.
# Each imported row has an explicit entry; adding a source row cannot silently enable it.
POLICIES = {
    'GOV-001': 'vm', 'GOV-002': 'always', 'GOV-003': 'migration', 'GOV-004': 'vm',
    'GOV-005': 'critical', 'GOV-006': 'always', 'GOV-007': 'always', 'GOV-008': 'always',
    'GOV-009': 'always', 'GOV-010': 'always', 'GOV-011': 'production',
    'GOV-012': 'fact:customer_supplied_items', 'GOV-013': 'always', 'GOV-014': 'always',
    'CMP-001': 'vm', 'CMP-002': 'vm', 'CMP-003': 'fact:rightsizing_requested',
    'CMP-004': 'fact:rightsizing_requested', 'CMP-005': 'vm', 'CMP-006': 'cluster',
    'CMP-007': ALL('cluster', 'dedicated'), 'CMP-008': 'vm', 'CMP-009': 'production',
    'CMP-010': 'cluster', 'CMP-011': 'vm', 'CMP-012': 'ha_components', 'CMP-013': 'gpu',
    'CMP-014': 'vm', 'CMP-015': 'vm', 'CMP-016': 'dedicated',
    'CMP-017': 'fact:scheduled_workloads',
    'VMW-001': 'never', 'VMW-002': 'never', 'VMW-003': 'never', 'VMW-004': 'never',
    'OCP-001': 'openshift', 'OCP-002': 'openshift', 'OCP-003': 'openshift',
    'OCP-004': ALL('openshift', 'production'), 'OCP-005': 'openshift', 'OCP-006': 'openshift',
    'OCP-007': 'containers', 'OCP-008': ALL('openshift', 'pvc'),
    'OCP-009': 'openshift', 'OCP-010': 'openshift', 'OCP-011': 'openshift',
    'OCP-012': 'openshift', 'OCP-013': ALL('openshift', 'fact:disconnected_cluster'),
    'OCP-014': ALL('openshift', 'fact:multicluster_security_required'), 'OCP-015': 'openshift',
    'OCV-001': 'ove', 'OCV-002': ALL('ove', 'production'), 'OCV-003': 'ove',
    'OCV-004': 'ove', 'OCV-005': ALL('ove', 'source_vmware'), 'OCV-006': 'ove',
    'OCV-007': ALL('ove', 'windows'), 'OCV-008': ALL('ove', 'fact:preserve_network_identity'),
    'OCV-009': ALL('ove', 'backup'), 'OCV-010': ALL('ove', 'source_vmware'),
    'STO-001': 'vm', 'STO-002': 'storage',
    'STO-003': ANY('database', 'engine:analytics'), 'STO-004': 'storage', 'STO-005': 'never',
    'STO-006': 'storage', 'STO-007': 'storage', 'STO-008': 'fact:snapshot_policy',
    'STO-009': 'fact:multiwriter_required', 'STO-010': 'fact:encryption_at_rest',
    'STO-011': 'object', 'STO-012': 'file', 'STO-013': 'storage',
    'NET-001': 'always', 'NET-002': 'fact:internet_facing',
    'NET-003': ANY('fact:public_ips_required', 'fact:internet_facing'), 'NET-004': 'internet',
    'NET-005': 'fact:private_connectivity_required', 'NET-006': 'fact:site_vpn_required',
    'NET-007': 'always', 'NET-008': ANY('openshift', 'fact:multi_instance_service'), 'NET-009': 'always',
    'NET-010': 'always', 'NET-011': 'always',
    'NET-012': ALL('database', 'fact:cross_site_app_database'), 'NET-013': 'fact:dual_links',
    'NET-014': 'fact:metered_network', 'NET-015': 'fact:multiple_customer_sites',
    'SEC-001': 'firewall', 'SEC-002': ANY('firewall', 'fact:firewall_required'),
    'SEC-003': ALL('firewall', 'dedicated'),
    'SEC-004': ALL('fact:internet_facing', 'fact:http_service', ANY('fact:sensitive_data', 'critical')),
    'SEC-005': ALL('fact:internet_facing', 'tier1'), 'SEC-006': 'always',
    'SEC-007': ANY('fact:smb_required', 'fact:sso_required'),
    'SEC-008': ANY('fact:customer_managed_keys', 'fact:hsm_required'), 'SEC-009': 'always',
    'SEC-010': ANY('managed', 'compliance'), 'SEC-011': 'compliance', 'SEC-012': 'tls',
    'SEC-013': 'residency',
    'DR-001': 'dr', 'DR-002': 'dr', 'DR-003': 'dr', 'DR-004': 'dr', 'DR-005': 'dr',
    'DR-006': ALL('dr', 'replication'), 'DR-007': 'replication', 'DR-008': 'dr',
    'DR-009': 'dr', 'DR-010': ALL('database', 'low_rpo'),
    'DR-011': 'dr', 'DR-012': 'dr', 'DR-013': 'dr',
    'BKP-001': 'production', 'BKP-002': 'backup', 'BKP-003': 'backup', 'BKP-004': 'backup',
    'BKP-005': ALL('backup', 'critical'),
    'BKP-006': ALL('backup', ANY('fact:ransomware_protection', 'fact:immutable_required')),
    'BKP-007': ALL('backup', 'long_retention'), 'BKP-008': 'commvault', 'BKP-009': 'backup',
    'BKP-010': 'backup', 'BKP-011': ALL('backup', ANY('database', 'engine:sap,sap_hana,sap_ecc')),
    'BKP-012': 'backup',
    'DB-001': 'database', 'DB-002': 'database', 'DB-003': ALL('database', 'production', 'critical'),
    'DB-004': 'database', 'DB-005': ALL('database', 'fact:read_replica_required'),
    'DB-006': 'database', 'DB-007': 'engine:mongodb', 'DB-008': 'engine:elasticsearch,opensearch',
    'DB-009': ALL('engine:postgresql,mysql,mariadb', 'production'),
    'ORA-001': ALL('engine:oracle', 'ove'), 'ORA-002': ALL('engine:oracle', 'fact:oracle_enterprise'),
    'ORA-003': ALL('engine:oracle', 'fact:oracle_standard2'), 'ORA-004': 'engine:oracle',
    'ORA-005': ALL('engine:oracle', 'fact:oracle_data_guard'), 'ORA-006': 'engine:oracle',
    'ORA-007': ALL('engine:oracle', 'fact:licence_cost_optimization'),
    'LIC-001': ANY('windows_dedicated', ALL('windows', 'fact:byol')), 'LIC-002': 'windows_shared',
    'LIC-003': 'engine:sqlserver', 'LIC-004': ALL('engine:sqlserver', 'fact:byol'),
    'LIC-005': 'rhel', 'LIC-006': 'licensed',
    'SAP-001': 'engine:sap_hana', 'SAP-002': 'engine:sap_hana', 'SAP-003': 'engine:sap_hana',
    'SAP-004': 'engine:sap_hana', 'SAP-005': ALL('engine:sap,sap_hana,sap_ecc', 'production'),
    'SAP-006': 'engine:sap,sap_hana,sap_ecc', 'SAP-007': 'engine:sap,sap_hana,sap_ecc',
    'SAP-008': 'engine:sap,sap_hana,sap_ecc', 'SAP-009': 'engine:sap_hana',
    'SAP-010': 'engine:sap,sap_hana,sap_ecc', 'SAP-011': ALL('engine:sap_ecc', 'fact:s4hana_migration'),
    'SAP-012': 'engine:sap_ecc',
    'MSG-001': 'engine:kafka', 'MSG-002': 'engine:kafka', 'MSG-003': 'engine:rabbitmq',
    'MSG-004': 'engine:redis,valkey', 'MSG-005': 'engine:redis',
    'ANL-001': 'engine:analytics,lakehouse,warehouse,ml,llm,bi', 'ANL-002': 'engine:lakehouse',
    'ANL-003': 'engine:analytics,lakehouse,warehouse', 'ANL-004': ALL('engine:warehouse', 'migration'),
    'ANL-005': 'engine:ml,llm', 'ANL-006': 'engine:bi',
    'ANL-007': ALL('engine:analytics,lakehouse,warehouse', 'fact:sensitive_data'),
    'MS-001': ALL('managed', 'vm'), 'MS-002': 'managed', 'MS-003': 'managed',
    'MS-004': 'migration', 'MS-005': 'managed', 'MS-006': 'always',
    'COM-001': 'always', 'COM-002': 'always', 'COM-003': 'always', 'COM-004': 'always',
    'COM-005': 'always', 'COM-006': 'discount', 'COM-007': 'always', 'COM-008': 'always',
    'COM-009': 'always', 'COM-010': 'always', 'COM-011': 'cost_baseline',
    'COM-012': 'fact:budget_specified', 'COM-013': 'cost_baseline',
}

ADAPTATIONS = {
    'GOV-013': 'Check lifecycle for selected target and guest products; source hypervisor is inventory only.',
    'CMP-007': 'Validate target cluster minimums; exclude vSAN-specific host and RAID requirements.',
    'CMP-009': 'Use the selected host profile platform reserve once; do not apply the legacy 16 GiB hypervisor default.',
    'CMP-011': 'Validate target tenancy and mobility constraints; do not offer a VMware target.',
    'CMP-013': 'Validate selected target GPU capacity and supported migration behavior.',
    'CMP-016': 'Use the selected target management stencil; never create vCenter or NSX components.',
    'OCP-001': 'Compare supported OpenShift editions for actual workload needs; do not recommend VMware.',
    'OCP-008': 'Validate selected target storage capabilities, including approved Portworx/Pure configurations; do not force vSphere CSI or ODF.',
    'OCV-001': 'Require supported bare-metal target workers; source VMware is permitted as intake.',
    'OCV-002': 'Verify the selected storage class supports the required live-migration access mode; do not infer ODF is the only provider.',
    'OCV-003': 'Validate guest support on the target; unsupported guests require remediation rather than a VMware target.',
    'OCV-005': 'VMware is a source only; evaluate migration tooling and services for the OpenShift target.',
    'OCV-006': 'Distinguish native OpenShift containers from Kubernetes clusters running inside OVE guest VMs.',
    'OCV-009': 'Use compatibility evidence for the selected backup product, including Rubrik; Commvault is not required.',
    'OCV-010': 'Compare source renewal baseline with target costs; VMware is not a target alternative.',
    'NET-007': 'Validate target zones and network controls; do not create VMware distributed firewall components.',
    'DR-001': 'Choose a supported target recovery mechanism; no VMware-specific target recovery path.',
    'BKP-008': 'Commvault MediaAgent and DDB sizing applies only when Commvault is selected.',
    'BKP-009': 'Validate throughput for the selected backup product; Rubrik has no MediaAgent dependency.',
    'ORA-001': 'Evaluate Oracle licensing exposure on the OpenShift target against approved commercial policy; source VMware rights are not target entitlements.',
    'SAP-001': 'Check certified target infrastructure and exact software versions; source vendor names do not determine target eligibility.',
    'COM-010': 'Offer material alternatives within supported target paths; a VMware source baseline may be compared but not deployed.',
}


def _evaluate(expression, context):
    if isinstance(expression, str):
        return context.predicate(expression)
    return combine(expression[0], (_evaluate(child, context) for child in expression[1:]))


CONDITION_FIELDS = (
    {'id': 'target', 'label': 'Target platform', 'type': 'enum', 'values': ['openshift_virtualization', 'aws', 'azure', 'gcp']},
    {'id': 'mode', 'label': 'Deployment model', 'type': 'enum', 'values': ['shared', 'dedicated', 'hybrid']},
    {'id': 'backup_product', 'label': 'Backup product', 'type': 'enum', 'values': ['rubrik', 'commvault', 'oadp', 'none']},
    {'id': 'production', 'label': 'Production workload', 'type': 'boolean', 'values': [True, False]},
    {'id': 'dr_required', 'label': 'DR required', 'type': 'boolean', 'values': [True, False]},
    {'id': 'guest_os_family', 'label': 'Guest OS family', 'type': 'enum', 'values': ['windows', 'rhel', 'other_linux']},
    {'id': 'application_engine', 'label': 'Application engine', 'type': 'enum', 'values': list(APPLICATION_ENGINES)},
)


def condition_schema():
    return {'version': VERSION, 'fields': deepcopy(list(CONDITION_FIELDS)),
            'operators': ['equals', 'in', 'all', 'any'], 'max_depth': 4, 'max_nodes': 30}


def validate_condition(condition):
    fields = {item['id']: item for item in CONDITION_FIELDS}
    count = 0

    def visit(node, depth):
        nonlocal count
        count += 1
        if depth > 4 or count > 30 or not isinstance(node, dict):
            raise ValueError('Rule conditions allow at most four levels and thirty predicates.')
        op = node.get('op')
        if op in ('all', 'any'):
            if set(node) != {'op', 'conditions'} or not isinstance(node['conditions'], list) or not 1 <= len(node['conditions']) <= 10:
                raise ValueError('An all/any condition needs one to ten child conditions.')
            return {'op': op, 'conditions': [visit(child, depth + 1) for child in node['conditions']]}
        if set(node) != {'field', 'op', 'value'} or op not in ('equals', 'in') or node.get('field') not in fields:
            raise ValueError('Choose a supported typed rule condition.')
        specification = fields[node['field']]
        values = [node['value']] if op == 'equals' else node['value']
        if not isinstance(values, list) or not 1 <= len(values) <= 30:
            raise ValueError('Choose one or more allowed condition values.')
        expected_type = bool if specification['type'] == 'boolean' else str
        if any(type(value) is not expected_type or value not in specification['values'] for value in values):
            raise ValueError('A condition value is outside its typed field options.')
        if len({(type(v), v) for v in values}) != len(values):
            raise ValueError('Condition values must be unique.')
        return deepcopy(node)

    return visit(condition, 1)


def _condition(node, context):
    if node['op'] in ('all', 'any'):
        return combine(node['op'], (_condition(child, context) for child in node['conditions']))
    field = node['field']
    values = [node['value']] if node['op'] == 'equals' else node['value']

    def one(value):
        if field == 'target':
            return context.platform({value})
        if field == 'mode':
            if value == 'hybrid':
                return context.known(context.solution.get('mode') == 'hybrid', 'Target deployment model is ' + str(context.solution.get('mode')))
            return context.mode(value)
        if field == 'guest_os_family':
            return context.os(value)
        if field == 'application_engine':
            return context.engines({value})
        if field in ('production', 'dr_required'):
            result = context.production() if field == 'production' else context.dr()
            return Decision(None if result.value is None else result.value is value, result.reason, result.entity_ids, result.missing)
        products = {
            'rubrik': context.products(ids={'dpc-rubrik'}, prefixes=('NTT-BKP-RUBRIK',)),
            'commvault': context.predicate('commvault'),
            'oadp': context.products(prefixes=('NTT-BKP-OADP',)),
        }
        if value == 'none':
            present = context.predicate('backup')
            return Decision(not present.value, present.reason, present.entity_ids)
        return products[value]

    return combine('any', (one(value) for value in values))


def _custom(rule, context):
    scope = rule.get('scope')
    scopes = {'all': 'always', 'shared': 'shared', 'dedicated': 'dedicated', 'gpu': 'gpu',
              'database': 'database', 'dr': 'dr', 'backup': 'backup', 'immutable': 'fact:immutable_required',
              'licenses': 'licensed', 'managed': 'managed', 'oracle': 'engine:oracle',
              'sap': 'engine:sap,sap_hana,sap_ecc', 'openshift': 'openshift',
              'openshift_virtualization': 'ove', 'messaging': 'engine:kafka,rabbitmq,redis,valkey',
              'analytics': 'engine:analytics,lakehouse,warehouse,ml,llm,bi', 'vmware': 'never'}
    if scope == 'gpu':
        result = context.products(ids={'gpu', 'gpu-cluster'}, families={'compute_gpu'})
    elif scope == 'immutable':
        result = context.products(ids={'immutable'}, prefixes=('NTT-BKP-STORE-IMM',))
    elif scope == 'protection':
        result = combine('any', (context.predicate('backup'), context.dr()))
    elif scope == 'hybrid':
        result = context.known(context.solution.get('mode') == 'hybrid', 'Hybrid deployment scope.')
    else:
        result = context.predicate(scopes.get(scope, 'unsupported_scope:' + str(scope)))
    if rule.get('kind') == 'host_resilience':
        result = combine('all', (result, context.predicate('cluster')))
    return result


def assess(rule, solution, *, context=None):
    context = context if context is not None else Context(solution)
    if not rule.get('enabled', True):
        decision = context.known(False, 'Rule is disabled.')
    elif rule.get('id') in POLICIES:
        decision = _evaluate(POLICIES[rule['id']], context)
    elif rule.get('definition'):
        decision = context.unknown('rule.execution_policy', 'This imported rule has no typed execution policy.')
    else:
        decision = _custom(rule, context)
    if rule.get('condition') is not None:
        condition = validate_condition(rule['condition'])
        decision = combine('all', (decision, _condition(condition, context)))
    result = {'status': 'unknown' if decision.value is None else 'applicable' if decision.value else 'not_applicable',
              'reason': decision.reason, 'entity_ids': list(decision.entity_ids), 'missing': list(decision.missing),
              'execution_policy': {'version': VERSION}}
    if rule.get('id') in ADAPTATIONS:
        result['execution_policy']['adaptation'] = ADAPTATIONS[rule['id']]
    return result
