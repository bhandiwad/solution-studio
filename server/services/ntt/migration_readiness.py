"""Readable migration review tasks derived from capacity and explicit evidence."""
from copy import deepcopy

from .guest_os_policy import assess_guest_os, planning_guest_os
from .proposal_policy import active as planning_offer

CHECKS = {
    'guest_support': ('Guest OS support', 'delivery', 'Delivery', 'Confirm the guest OS and version are supported on the selected target.'),
    'application_support': ('Application compatibility', 'architect', 'Solution architect', 'Confirm application dependencies and support on the selected target.'),
    'migration_method': ('Migration method and cutover', 'delivery', 'Delivery', 'Confirm the migration tool, supported versions, cutover and rollback plan.'),
    'data_residency': ('Data residency', 'architect', 'Solution architect', 'Confirm workload data, backups and processing locations meet the residency requirement.'),
}
CAPACITY_LABELS = {'vcpu': 'vCPU sizing', 'ram_gib': 'Memory sizing', 'disk_gib': 'Disk allocation'}


def _reference(value, kind):
    if not isinstance(value, str) or not value.strip() or len(value) > 1000 or any(ord(c) < 32 for c in value):
        raise ValueError(kind + ' evidence must be non-empty text without control characters.')
    return value.strip()


def _recovery_scope(workload_id, selected_ids, settings):
    scope = settings.get('dr_scope', 'none')
    if scope not in ('none', 'all', 'selected'):
        raise ValueError('Choose no DR, all workloads or selected workloads.')
    protected = workload_id in selected_ids and (scope == 'all' or
                 scope == 'selected' and workload_id in settings.get('dr_workload_ids', []))
    return 'disaster_recovery' if protected else 'backup_restore'


def assess_workloads(selected_ids, source, solution, settings):
    evidence = settings.get('workload_evidence', {})
    if not isinstance(evidence, dict):
        raise ValueError('Workload evidence must be keyed by workload id.')
    solution = solution or {}
    primary = solution.get('management', {}).get('placement', {}).get('Primary', {})
    placed = {entry['id'] for host in primary.get('placements', []) for entry in host.get('workloads', [])}
    unplaced = {entry['id'] for entry in primary.get('unplaced', [])}
    primary_nodes = [node for node in solution.get('nodes', []) if node.get('zone') == 'Primary']
    graph_ids = {node['id'] for node in primary_nodes}
    names = {}
    for node in primary_nodes:
        names.setdefault(node.get('label'), []).append(node['id'])
    imported_ids = {record['id']: f'intake-{index + 1}' for index, record in enumerate(solution.get('workloads', []))
                    if record.get('id') and f'intake-{index + 1}' in graph_ids}
    rows = []
    for workload in source['workloads']:
        in_scope = workload['id'] in selected_ids
        missing = [key for key in CAPACITY_LABELS if workload.get(key) is None]
        same_name = names.get(workload['name'], [])
        node_id = imported_ids.get(workload['id'], same_name[0] if len(same_name) == 1 else None)
        capacity = ('unknown' if missing else 'violated' if node_id in unplaced else
                    'satisfied' if node_id in placed else 'unknown')
        provided = evidence.get(workload['id'], {})
        if not isinstance(provided, dict):
            raise ValueError('Workload evidence entries must be objects.')
        recovery_scope = _recovery_scope(workload['id'], selected_ids, settings)
        recovery = ('DR protection and recovery', 'delivery', 'Delivery',
                    'Confirm replication, failover, failback, RPO and RTO for this protected workload.') if recovery_scope == 'disaster_recovery' else (
                    'Backup and restore', 'delivery', 'Delivery',
                    'Confirm backup scope, retention and a supported restore procedure.')
        checks = []
        guest_policy = (planning_guest_os if planning_offer(solution) else assess_guest_os)(workload.get('guest_os'), solution.get('platform', 'openshift_virtualization'))
        for kind, (label, owner_role, owner_label, action) in {**CHECKS, 'recovery': recovery}.items():
            entry = provided.get(kind, {})
            if not isinstance(entry, dict) or entry.get('status', 'unknown') not in ('unknown', 'confirmed', 'unsupported'):
                raise ValueError('Compatibility evidence must be unknown, confirmed or unsupported.')
            status = entry.get('status', 'unknown')
            reference = _reference(entry.get('reference'), kind) if status != 'unknown' else None
            policy_assumption = False
            if kind == 'guest_support' and status == 'unknown':
                label, action = guest_policy['label'], guest_policy['action']
                if guest_policy['status'] == 'assumed_supported':
                    status, policy_assumption = 'assumed_supported', True
            scope = entry.get('scope') if kind == 'recovery' else None
            if kind == 'recovery':
                if scope not in (None, 'backup_restore', 'disaster_recovery'):
                    raise ValueError('Recovery evidence scope must be backup_restore or disaster_recovery.')
                # Legacy unscoped recovery evidence covers restore, never a newly selected DR scope.
                if status == 'confirmed' and (scope or 'backup_restore') != recovery_scope:
                    status = 'unknown'
            if status == 'unknown' and kind != 'guest_support' and planning_offer(solution):
                status = 'planned'
                action = 'Before service acceptance: ' + action[0].lower() + action[1:]
            checks.append({'kind': kind, 'id': kind + '-' + recovery_scope if kind == 'recovery' else kind,
                           'label': label, 'owner_role': owner_role, 'owner_label': owner_label,
                           'action': action, 'status': status, 'reference': reference,
                           'scope': recovery_scope if kind == 'recovery' else None,
                           'evidence_status': 'proposal_condition' if status == 'planned' else 'policy_assumption' if policy_assumption else 'user_supplied' if reference and status != 'unknown' else 'missing',
                           'policy': deepcopy(guest_policy) if kind == 'guest_support' else None})
        tasks = [dict(check) for check in checks if check['status'] not in ('confirmed', 'assumed_supported', 'planned')]
        if capacity != 'satisfied':
            tasks.insert(0, {'id': 'capacity', 'kind': 'capacity', 'label': 'Target capacity',
                             'owner_role': 'architect', 'owner_label': 'Solution architect',
                             'status': 'unsupported' if capacity == 'violated' else 'unknown',
                             'action': ('Resize the workload or target pool to resolve placement failure.' if capacity == 'violated' else
                                        'Confirm ' + ', '.join(CAPACITY_LABELS[key].lower() for key in missing) + '.' if missing else
                                        'Map the workload to a target capacity plan and verify placement.')})
        blocked = capacity == 'violated' or any(check['status'] == 'unsupported' for check in checks)
        complete = capacity == 'satisfied' and not tasks
        rows.append({'id': workload['id'], 'name': workload['name'], 'in_scope': in_scope,
                     'power_state': workload.get('power_state'), 'source_site': workload.get('site'),
                     'source_cluster': workload.get('cluster_label'),
                     'guest_os': workload.get('guest_os'), 'guest_os_support': guest_policy,
                     **{key: deepcopy(workload.get(key)) for key in ('environment', 'environment_label', 'environment_source',
                        'environment_status', 'source_folder', 'networks', 'storage')},
                     'capacity': {'status': capacity, 'missing_fields': missing, 'basis': 'allocated_inventory',
                                  'vcpu': workload.get('vcpu'), 'ram_gib': workload.get('ram_gib'), 'disk_gib': workload.get('disk_gib'),
                                  'evidence': 'Existing target placement result' if node_id in placed | unplaced else None},
                     'capacity_mapped': capacity == 'satisfied', 'review_pending': in_scope and not complete,
                     'presentation_status': ('excluded' if not in_scope else 'capacity_blocked' if capacity == 'violated' else
                                             'blocked' if blocked else 'capacity_pending' if capacity != 'satisfied' else
                                             'ready_for_review' if complete else 'review_pending'),
                     'compatibility': {'status': 'violated' if blocked else 'assumed' if complete and any(c['status'] in ('assumed_supported', 'planned') for c in checks) else 'satisfied' if complete else 'unknown', 'checks': checks},
                     'status': 'blocked' if blocked else 'ready_for_review' if complete else 'needs_evidence',
                     'delivery_conditions': [dict(check) for check in checks if check['status'] in ('planned', 'assumed_supported')],
                     'review_tasks': tasks, 'evidence_gaps': [task['label'] for task in tasks]})
    return rows


def summarize(rows, platform_findings):
    scoped = [row for row in rows if row['in_scope']]
    groups = {}
    for row in scoped:
        for task in row['review_tasks']:
            # Keep distinct OS remediation steps, rather than hiding all releases in one generic question.
            group_id = '-'.join((task['id'], row['guest_os_support']['family'], row['guest_os_support']['status'],
                                 row['guest_os_support']['lifecycle_state'])) if task['kind'] == 'guest_support' and row['guest_os_support']['family'] else task['id']
            group = groups.setdefault(group_id, {key: task[key] for key in ('id', 'label', 'owner_role', 'owner_label', 'action')})
            group['id'] = group_id
            group.setdefault('scope', 'workloads')
            group.setdefault('workload_ids', []).append(row['id'])
            group['pending_count'] = group.get('pending_count', 0) + (task['status'] == 'unknown')
            group['blocked_count'] = group.get('blocked_count', 0) + (task['status'] == 'unsupported')
    for group in groups.values():
        group['workload_count'] = len(group['workload_ids'])
        group['status'] = 'blocked' if group['blocked_count'] else 'needs_evidence'
    if platform_findings:
        blocked = sum(finding.get('status') in ('violated', 'unsupported') for finding in platform_findings)
        groups['platform-placement'] = {'id': 'platform-placement', 'label': 'Management placement',
            'owner_role': 'architect', 'owner_label': 'Solution architect', 'scope': 'platform',
            'workload_ids': [], 'workload_count': 0, 'site_count': len(platform_findings),
            'pending_count': len(platform_findings) - blocked, 'blocked_count': blocked,
            'status': 'blocked' if blocked else 'needs_evidence',
            'action': 'Confirm management-node placement and failure-domain resilience.',
            'findings': platform_findings}
    blocked = sum(row['status'] == 'blocked' for row in scoped)
    pending = sum(row['review_pending'] for row in scoped)
    return {'status': ('blocked' if blocked or any(group['status'] == 'blocked' for group in groups.values()) else
                       'needs_evidence' if pending or platform_findings else 'ready_for_review'),
            'selected': len(scoped), 'excluded': len(rows) - len(scoped),
            'needs_evidence': sum(row['status'] == 'needs_evidence' for row in scoped),
            'blocked': blocked, 'platform_findings': platform_findings,
            'capacity_mapped': sum(row['capacity_mapped'] for row in scoped),
            'capacity_pending': sum(row['capacity']['status'] == 'unknown' for row in scoped),
            'capacity_blocked': sum(row['capacity']['status'] == 'violated' for row in scoped),
            'guest_os_assumed_supported': sum(any(c['kind'] == 'guest_support' and c['status'] == 'assumed_supported' for c in row['compatibility']['checks']) for row in scoped),
            'planning_ready': sum(row['status'] == 'ready_for_review' and bool(row.get('delivery_conditions')) for row in scoped),
            'review_pending': pending, 'ready_for_review': sum(row['status'] == 'ready_for_review' for row in scoped),
            'review_groups': list(groups.values())}
