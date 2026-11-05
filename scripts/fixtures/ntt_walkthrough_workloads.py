"""Explicit synthetic workload scope for the clean RVTools walkthrough.

Use the ordinary intake preview/apply and migration preview/apply service actions
before enrich(). This helper is proposal data, not an approval or catalogue patch.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

SCENARIO_VERSION = 'ntt-clean24-workloads-2026-10-16-v1'
WORKBOOK = (Path(__file__).resolve().parent / '../../artifacts/ntt/NTT_RVTools_Clean_24VMs.xlsx').resolve()
WORKBOOK_SHA256 = 'd15368fff32d4823b1074a6adf1d8869c35f7a0c2802c24c2f6521043d468d41'
EXPECTED = {'workloads': 24, 'vcpu': 76, 'ram_gib': 304, 'disk_gib': 4608}


def parse_workbook(path=None):
    """Parse the real workbook without inventing or replacing inventory rows."""
    from services.ntt.intake import parse_rvtools
    path = Path(path or WORKBOOK)
    data = path.read_bytes()
    if sha256(data).hexdigest() != WORKBOOK_SHA256:
        raise ValueError('This walkthrough requires the pinned clean 24-VM workbook.')
    parsed = parse_rvtools(data, 'openshift_virtualization', filename=path.name)
    _check_inventory(parsed['workloads'])
    if parsed.get('issues'):
        raise ValueError('Resolve actual workbook intake issues before applying this scenario.')
    return parsed


def assessment_options():
    """Normal migration request settings; the server computes all quantities."""
    return {'settings': {
        'target': 'ntt_dpc', 'source_product': 'vvf', 'reporting_currency': 'USD',
        'residency': 'india', 'consolidate_clusters': True,
        'include_powered_off': True, 'dr_scope': 'none', 'dr_workload_ids': [],
        'management_host_count': 3, 'use_planning_defaults': True,
        'comparison_scope': 'platform_licensing', 'years': 3,
    }, 'corrections': [], 'confirm_core_corrections': False}


def _check_inventory(workloads):
    if not isinstance(workloads, list) or len(workloads) != EXPECTED['workloads']:
        raise ValueError('The scenario must retain all 24 imported workloads.')
    for field in ('vcpu', 'ram_gib', 'disk_gib'):
        if any(type(w.get(field)) not in (int, float) for w in workloads):
            raise ValueError('Source allocations must be known; missing allocations are not zero.')
        if sum(w[field] for w in workloads) != EXPECTED[field]:
            raise ValueError('Source allocation totals do not match the clean workbook: ' + field)
    if any(w.get('guest_os') != 'Red Hat Enterprise Linux 9 (64-bit)' for w in workloads):
        raise ValueError('This scenario contains only the imported RHEL 9 guest population.')


def _service(solution, code, ident, label, quantity, note):
    from services.ntt.catalog import items_for
    catalog = items_for(solution['pricebook'])
    matches = [item for item in catalog.values() if item.get('sku') == code]
    if len(matches) != 1:
        raise ValueError('An explicit catalogue mapping is required for ' + code)
    sku = matches[0]['id']
    existing = [n for n in solution['nodes'] if n['sku'] == sku]
    if existing:
        if len(existing) != 1 or existing[0]['quantity'] != quantity:
            raise ValueError('Resolve the existing professional-service quantities before enrichment.')
        return existing[0]['id']
    solution['nodes'].append({
        'id': ident, 'sku': sku, 'label': label, 'quantity': quantity,
        'zone': 'Primary', 'placement': 'dedicated', 'position': {'x': 0, 'y': 0}, 'note': note,
    })
    return ident


def enrich(solution):
    """Add declared scenario inputs; preserve imported data and approval boundaries."""
    from services.ntt.domain import validate
    _check_inventory(solution.get('workloads'))
    if solution.get('intake', {}).get('source_sha256') != WORKBOOK_SHA256:
        raise ValueError('Apply the actual clean-workbook intake before scenario enrichment.')
    if solution.get('platform') != 'openshift_virtualization' or solution.get('management', {}).get('profile') != 'ntt_dpc':
        raise ValueError('Apply the server-calculated DPC migration design first.')
    result = deepcopy(solution)
    facts = result.setdefault('facts', {})
    facts.update(
        application_inventory_complete=True, application_engines=[],
        container_workloads=False, pvc_required=False, rightsizing_requested=False,
        scheduled_workloads=False, ha_required=False, gpu_required=False, mlops_required=False, rag_required=False,
        dr_required=False, replication_required=False, read_replica_required=False,
        oracle_enterprise=False, oracle_standard2=False, oracle_data_guard=False,
        s4hana_migration=False, licence_cost_optimization=False, byol=False,
        customer_supplied_items=False, single_tenancy_required=True,
        management_model='managed', managed_service_hours='24x7',
        managed_response_minutes=60, requested_availability_pct=99.9,
        business_service='Employee portal estate · synthetic validation scope',
        service_owner='Synthetic customer application owner', criticality_tier='T3',
        uniform_service_scope=True, go_live_date='2026-11-01',
        migration_simple_vms=24, migration_medium_vms=0, migration_complex_vms=0,
        migration_wave_planning_hours=16, migration_cutover_hours=8, migration_hypercare_weeks=4,
        new_environment=True,
        raci_ntt_layers=['compute', 'storage', 'network', 'security', 'operating_system', 'platform', 'backup'],
        raci_customer_layers=['application', 'data'], raci_third_party_layers=[],
    )
    # Allocated source capacity is retained, never relabelled as measured demand.
    profiles = result.setdefault('workload_inputs', {})
    node_ids = {n['id'] for n in result['nodes']}
    for index, record in enumerate(result['workloads']):
        ident = record.get('node_id') or f'intake-{index + 1}'
        if ident not in node_ids:
            raise ValueError('Every source workload must map to an existing architecture component.')
        profiles.setdefault(ident, {})['application_engine'] = 'other'
    # The synthetic target plan assigns separate management racks and explicit
    # pair members. These are planned design inputs, not deployment attestations.
    metadata=result['management'].get('nodes',{})
    hosts=sorted(n['id'] for n in result['nodes'] if metadata.get(n['id'],{}).get('role')=='management_host')
    for index,ident in enumerate(hosts,1):
        profiles.setdefault(ident,{})['physical_rack_id']='planned-management-rack-'+str(index)
    for node in result['nodes']:
        if metadata.get(node['id'],{}).get('role') not in ('firewall','ingress_load_balancer'):
            continue
        eligible=sorted(e['target'] for e in result['edges'] if e['source']==node['id'] and e['target'] in hosts
                        and e.get('kind','dependency')=='dependency')
        if len(set(eligible))<node['quantity']+1:
            raise ValueError('The HA appliance plan needs distinct member hosts and a spare eligible host.')
        profiles.setdefault(node['id'],{})['ha_member_host_ids']=sorted(set(eligible))[:node['quantity']]
    result.setdefault('answers', {}).update(
        services='No database, messaging, cache, SAP, analytics or native-container services are in this synthetic scope.',
        database_replication='Not applicable: no database services are requested.',
        tenancy='Dedicated NTT-managed physical infrastructure is required.',
        gpu='No GPU or AI service is requested.',
        dr_scope='No DR requested; all imported workloads require local backup.',
        availability='Requested service target: 99.9%; the approved NTT SLA remains a separate review.',
    )
    _service(result, 'NTT-MIG-VM-S', 'walkthrough-migration-simple', 'VM rehost migration', 24,
             'Synthetic scope: 24 simple VM rehosts, 16 planning hours, 8 cutover rehearsal hours and 4 weeks hypercare. Catalog price requires Product review.')
    facts['onboarding_node_id'] = _service(result, 'NTT-PS-ONBOARD', 'walkthrough-onboarding', 'Environment onboarding', 1,
             'One environment onboarding engagement. Catalog price requires Product review; no vendor or customer approval is implied.')
    result = validate(result)
    for key in ('workloads', 'intake', 'migration', 'evidence'):
        if result.get(key) != solution.get(key):
            raise AssertionError('Scenario enrichment must preserve ' + key)
    return result


def residuals(solution, policies=None):
    """Report actual workload checks, separating unresolved inputs from external reviews."""
    from services.ntt.builder import imported_rules
    from services.ntt.rule_workloads import REGISTRY
    from services.ntt.rules import evaluate
    rows = []
    for row in evaluate(solution, policies if policies is not None else imported_rules()):
        if row['id'] in REGISTRY and row['status'] in ('unknown', 'violated'):
            reviewable = set(row.get('reviewable_missing', []))
            rows.append({'id': row['id'], 'status': row['status'], 'finding': row['finding'],
                         'required_inputs': [k for k in row.get('missing', []) if k not in reviewable],
                         'external_review': sorted(reviewable), 'calculation': row.get('calculation')})
    return rows
