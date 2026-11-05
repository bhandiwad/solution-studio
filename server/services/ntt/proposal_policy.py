"""Stage-aware controls for the versioned DPC planning offer.

An estimated offer is reviewed against declared assumptions. It is not a
certificate of deployed performance or contractual vendor entitlement. Raw rule
verdicts stay intact; failed calculations and unpriced scope remain deal blockers.
"""
VERSION = 'ntt-dpc-proposal-2026-10-16-v1'

# The role approves this proposed scope once, with the individual obligations
# retained in the proposal and delivery handover. No evidence record is created.
CONTROLS = {
    'GOV-002': ('product', 'Catalog coverage', 'Confirm Mumbai/Bengaluru serviceability against the selected planning catalog before fulfilment.'),
    'GOV-014': ('architect', 'Design assumptions', 'Only server-calculated capacities and disclosed planning targets are proposed; no unreferenced performance guarantee.'),
    'CMP-007': ('architect', 'Design assumptions', 'Use the versioned minimum-worker policy; policy maintenance is shared across proposals.'),
    'CMP-008': ('architect', 'Design assumptions', 'Use the selected 230-vCPU host planning capacity; validate workload utilisation during discovery.'),
    'OCP-003': ('delivery', 'Delivery acceptance', 'Measure control-plane disk latency against the required threshold during platform acceptance.'),
    'OCP-005': ('product', 'Catalog coverage', 'Review the calculated node and guest subscription populations; confirm hosted-service rights before fulfilment.'),
    'OCP-008': ('architect', 'Design assumptions', 'Use Pure-backed Portworx persistent volumes; validate the selected CSI release and access modes before build.'),
    'OCP-009': ('architect', 'Design assumptions', 'API, ingress, DNS and certificates follow the generated graph; final VIPs and certificates are assigned during build.'),
    'OCP-012': ('delivery', 'Managed service scope', 'NTT operates the platform, including monitoring, patching and planned upgrades; customer owns application changes.'),
    'OCP-015': ('delivery', 'Delivery acceptance', 'Include cluster-state backup and test a supported control-plane restore before service acceptance.'),
    'OCV-002': ('architect', 'Design assumptions', 'Portworx provides the planned shared storage; validate live migration on the selected target release before acceptance.'),
    'OCV-003': ('delivery', 'Delivery acceptance', 'Use the maintained guest OS plan; validate drivers and application compatibility during migration discovery.'),
    'OCV-004': ('architect', 'Design assumptions', 'Use the calculated VM overhead and host reserve once; retain the shared policy review separately.'),
    'OCV-009': ('delivery', 'Delivery acceptance', 'Confirm Rubrik/platform compatibility and complete backup/restore acceptance before go-live.'),
    'STO-001': ('architect', 'Design assumptions', 'Preserve every imported disk allocation. Discover OS/data/log disk purposes before migration; no storage reduction is claimed.'),
    'STO-002': ('architect', 'Design assumptions', 'Use the Pure performance-storage planning tier; validate application IOPS and latency during discovery.'),
    'STO-004': ('architect', 'Design assumptions', 'Target storage is sized from allocated workload disks plus platform capacity and headroom; source datastore usage remains separate.'),
    'NET-001': ('architect', 'Design assumptions', 'Use separate production, nonproduction, management and backup networks; validate CIDRs against connected sites before build.'),
    'NET-008': ('architect', 'Design assumptions', 'F5 virtual HA load balancers cover application ingress; final endpoints and TLS policy are implementation deliverables.'),
    'SEC-001': ('product', 'Catalog coverage', 'Include Palo Alto threat prevention, logging and managed firewall operations; validate exact subscription scope before fulfilment.'),
    'SEC-003': ('delivery', 'Delivery acceptance', 'Validate enabled-feature firewall throughput and failover against the planned traffic requirement before acceptance.'),
    'SEC-006': ('delivery', 'Managed service scope', 'Administration uses the bastion and private management path; enforce access approval and session auditing during build.'),
    'SEC-013': ('product', 'Catalog coverage', 'India deployment, backups and logs are proposed; confirm provider support-access boundaries before fulfilment.'),
    'DR-001': ('architect', 'Recovery design', 'Confirm the replication product supports the disclosed RPO and schedule before build; a proposed interval is not measured capability.'),
    'DR-002': ('delivery', 'Recovery acceptance', 'Validate application recovery sequencing and witness a recovery drill within the proposed RTO before service acceptance.'),
    'DR-004': ('architect', 'Recovery scope', 'Approve the explicitly selected recovery workloads and exclusions. Full-size recovery capacity is priced for included workloads.'),
    'DR-006': ('architect', 'Recovery design', 'The priced network is a planning allowance. Measure replication change rate, busy-window throughput and seeding needs; resize and reprice the link before fulfilment if required.'),
    'DR-008': ('delivery', 'Recovery acceptance', 'Finalize recovery addressing, firewall rules, DNS cutover and partner allowlists before a witnessed failover test.'),
    'DR-009': ('product', 'Catalog coverage', 'Confirm the selected DR entitlement and product support under the vendor agreement before fulfilment.'),
    'DR-013': ('delivery', 'Recovery acceptance', 'Agree the DR test, failback, ownership and operating runbook before service acceptance.'),
    'BKP-001': ('delivery', 'Managed service scope', 'Protect all listed workloads; configure application-consistent policies and validate restoration before acceptance.'),
    'BKP-003': ('product', 'Catalog coverage', 'Use the Rubrik site planning metric; Product confirms exact licensed capacity and entitlement before fulfilment.'),
    'BKP-004': ('delivery', 'Delivery acceptance', 'Retention capacity is calculated without compression benefit; validate the actual backup schedule and repository during build.'),
    'BKP-010': ('delivery', 'Delivery acceptance', 'Use the disclosed restore-throughput assumption for sizing; witness a timed restore before service acceptance.'),
    'LIC-005': ('product', 'Catalog coverage', 'NTT-provided RHEL guest subscriptions are included; confirm the applicable hosted-service agreement before fulfilment.'),
    'LIC-006': ('product', 'Catalog coverage', 'Commercial entitlement is a procurement condition; technical support alone never establishes licence rights.'),
    'MS-001': ('delivery', 'Managed service scope', 'Include 24×7 managed guest OS, monitoring and patching within agreed change windows.'),
    'MS-002': ('delivery', 'Managed service scope', 'Include managed platform, firewall and backup operations; application operations remain customer-owned unless priced.'),
    'MS-003': ('delivery', 'Managed service scope', 'Approve the proposed coverage and response targets; final SLA and service-credit terms require the service schedule.'),
    'COM-006': ('finance', 'Commercial approval', 'Approve proposed prices, discount and floor exceptions. Contribution margin is unverified until procurement costs are loaded.'),
    'COM-007': ('finance', 'Commercial approval', 'Review USD prices and the 18% GST planning assumption; confirm the billing tax treatment before invoicing.'),
}


def active(solution):
    from .dpc import PRICEBOOK
    meta = solution.get('management', {})
    return (meta.get('profile') == 'ntt_dpc' and solution.get('pricebook') == PRICEBOOK
            and meta.get('proposal_policy') == VERSION)


def disposition(row, solution):
    """Move only known standard-offer obligations; custom/failed rules fail closed."""
    if not active(solution):
        return None
    from .builder import BASELINE
    original = next((item for item in BASELINE['rules'] if item['id'] == row['id']), None)
    if (not original or row.get('definition') != original
            or row.get('applicability', {}).get('status') != 'applicable' or row.get('automation', {}).get('definition_drift')):
        return None
    if row.get('gate_status', row['status']) not in ('unknown', 'violated'):
        return None
    if any(i.get('status') == 'rejected' for i in row.get('assurance', {}).get('issues', [])):
        return None
    if row['id'] not in CONTROLS:
        # Standard-offer documentation and external acceptance checks remain
        # visible warnings. Numeric failures, scope and commercial gates do not.
        if (original.get('severity') == 'block' or row['status'] != 'unknown' or row['kind'] != 'evidence'
                or row.get('automation', {}).get('mode') not in ('manual','reference','advisory')
                or row['id'].startswith(('ORA-', 'LIC-', 'COM-'))):
            return None
        from .review_tasks import owner
        return {'policy_version': VERSION, 'stage':'proposal_condition', 'owner':owner(row),
                'title':'Delivery validation', 'obligation':row['question'], 'status':'proposed',
                'technical_status':row['status'], 'evidence_status':row.get('assurance',{}).get('status')}
    # A discount is decided by Finance, never approved by the rule itself.
    if row['status'] == 'violated' and row['id'] != 'COM-006':
        return None
    if row['id'] == 'COM-006' and any(k.startswith('approved_price:') for k in row.get('missing', [])):
        return None
    if row['id'] == 'GOV-014' and row.get('calculation', {}).get('unmapped_nodes'):
        return None
    if row['id'] == 'OCV-003':
        from .guest_os_policy import planning_guest_os
        if any(planning_guest_os(w.get('guest_os'))['status'] != 'assumed_supported' for w in solution.get('workloads', [])):
            return None
    owner, title, obligation = CONTROLS[row['id']]
    return {'policy_version': VERSION, 'stage': 'proposal_condition', 'owner': owner,
            'title': title, 'obligation': obligation, 'status': 'proposed',
            'technical_status': row['status'], 'evidence_status': row.get('assurance', {}).get('status')}


def condition_register(results, checks=()):
    groups = {}
    for row in [*results, *checks]:
        condition = row.get('disposition')
        if not condition:
            continue
        key = condition['owner'] + ':' + condition['title']
        group = groups.setdefault(key, {'id': key, 'owner': condition['owner'], 'title': condition['title'], 'items': []})
        group['items'].append({'id': row.get('id', row.get('key')), 'obligation': condition['obligation'],
                               'technical_status': condition['technical_status'], 'missing': row.get('missing', [])})
    return list(groups.values())


def architecture_conditions(findings, solution):
    if not active(solution):
        return findings
    mappings = {'owner': ('architect', 'Design assumptions', 'NTT owns infrastructure operations; the customer owns application operations.'),
                'recovery_objectives': ('architect', 'Design assumptions', 'Use the disclosed RPO/RTO planning objectives and included backup/DR scope.'),
                'guest_support': ('delivery', 'Delivery acceptance', 'Validate the maintained guest OS plan, drivers and application compatibility before migration.'),
                'backup_support': ('delivery', 'Delivery acceptance', 'Validate Rubrik and platform versions and complete a restore test before acceptance.')}
    from .guest_os_policy import planning_guest_os
    for row in findings:
        key = row['key'].removeprefix('management-attestation-')
        mapping = mappings.get(key)
        if key == 'guest_support' and any(planning_guest_os(w.get('guest_os'))['status'] != 'assumed_supported' for w in solution.get('workloads', [])):
            mapping = None
        if row['key'].startswith('management-entitlement-'):
            mapping = ('product', 'Catalog coverage', 'Use node-based OVE planning subscriptions; confirm the edition and hosted-service entitlement before fulfilment.')
        if mapping:
            owner, title, text = mapping
            row.update(level='warning', disposition={'policy_version': VERSION, 'stage': 'proposal_condition',
                       'owner': owner, 'title': title, 'obligation': text, 'status': 'proposed', 'technical_status': 'unknown'})
    return findings
