"""Build a reviewable migration candidate from server-recorded source evidence."""
from copy import deepcopy
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256

from . import migration

SETTINGS = {'target', 'source_product', 'reporting_currency', 'residency',
            'consolidate_clusters', 'include_powered_off', 'selected_workload_ids',
            'dr_scope', 'dr_workload_ids', 'source_rates', 'target_rates',
            'retained_licensed_cores', 'retention_evidence', 'fx', 'region',
            'snapshot_id', 'management_host_count', 'cost_inputs', 'years', 'workload_evidence',
            'use_planning_defaults', 'planning_economics', 'comparison_scope', 'source_inventory_evidence',
            'source_vcenter_separate', 'source_retention'}


def source_for_solution(solution):
    """A starter graph is not evidence of an existing source estate."""
    from .migration_journey import context
    state = context(solution) or solution.get('migration', {})
    if state.get('source_estate'):
        return deepcopy(state['source_estate'])
    count = solution.get('facts', {}).get('vm_count')
    if not solution.get('workloads') and (type(count) is not int or count < 1):
        raise ValueError('Import source inventory or confirm the source workload count before assessing migration.')
    source = migration.from_solution(solution, state.get('source_type', 'onprem'))
    if not solution.get('workloads') and source['summary']['workloads'] != count:
        raise ValueError('The source workload count and mapped VM inventory disagree. Resolve sizing before assessing migration.')
    return source


def _recovery_storage(candidate, workloads):
    """Plan DR disks from the selected source allocations, preserving missing data."""
    known = [Decimal(str(w['disk_gib'])) for w in workloads if w.get('disk_gib') is not None]
    gib = sum(known, Decimal(0))
    tb = gib * Decimal(1024 ** 3) / Decimal(10 ** 12)
    quantity = int(tb.to_integral_value(rounding=ROUND_CEILING))
    dpc = candidate.get('management', {}).get('profile') == 'ntt_dpc'
    if dpc:
        quantity = int((tb * Decimal('1.15')).to_integral_value(rounding=ROUND_CEILING))
    complete = len(known) == len(workloads)
    candidate['intake']['recovery_storage_plan'] = {
        'source_allocated_gib': float(gib), 'source_decimal_tb': float(tb),
        'planning_tb': quantity, 'known_workloads': len(known), 'total_workloads': len(workloads),
        'status': 'assumed' if complete else 'incomplete',
        'basis': 'Allocated disks of workloads selected for DR; full-size recovery is an assumption. Confirm replication, growth and performance.',
        **({'journal_percent': 15, 'test_clone_gib': 0} if dpc else {}),
    }
    if not quantity and complete:
        return
    source = next((n for n in candidate['nodes'] if n['zone'] == 'Primary' and
                   (n['sku'] == 'block' or n['id'] in ('inventory-storage', 'initial-block'))), None)
    note = (f"Selected recovery workloads have {gib:g} GiB of known allocated disks ({tb:.3f} decimal TB). "
            f"{len(known)} of {len(workloads)} workloads have disk data. Full-size recovery is a planning assumption; "
            "confirm replication method, growth, storage performance and catalog mapping.")
    if not complete:
        note += ' Missing disk allocations must be resolved; this is not complete recovery capacity.'
    candidate['nodes'].append({
        'id': 'migration-recovery-storage', 'sku': 'block' if complete and quantity else 'custom',
        'label': 'DR workload storage' if complete else 'DR storage · incomplete allocation',
        'quantity': quantity if complete and quantity else 1,
        'zone': 'Recovery', 'placement': candidate['mode'], 'architecture_role': 'storage',
        'platform': candidate['platform'], 'position': {'x': 0, 'y': 0}, 'note': note,
        **({'recovery_of': source['id']} if source else {}),
    })


def prepare(solution, options, *, actor, role, confirmed_at):
    if not isinstance(options, dict) or set(options) - {'settings', 'corrections', 'confirm_core_corrections'}:
        raise ValueError('Provide migration settings and source core corrections only.')
    settings = options.get('settings', {})
    if not isinstance(settings, dict) or set(settings) - SETTINGS:
        raise ValueError('Unsupported migration settings.')
    settings = deepcopy(settings)
    settings.setdefault('target', 'ntt_dpc')
    settings.setdefault('consolidate_clusters', True)
    settings.setdefault('management_host_count', 3)
    settings.setdefault('dr_scope', 'none')
    rfp_locations=solution.get('rfp',{}).get('locations',[])
    if rfp_locations:
        if settings['target']!='ntt_dpc':
            raise ValueError('The RFP requires customer-site delivery. Confirm an amended delivery model before using a hosted or hyperscaler target.')
        settings['residency']='customer_rfp'
    if not rfp_locations and settings.get('residency', 'india') != 'india':
        raise ValueError('This planning profile currently supports India regions.')
    if settings['dr_scope'] not in ('none', 'all', 'selected'):
        raise ValueError('Choose no DR, all workloads or selected workloads.')
    if 'confirm_core_corrections' in options and type(options['confirm_core_corrections']) is not bool:
        raise ValueError('Source core confirmation must be an explicit true or false decision.')
    from .migration_journey import context
    state = context(solution) or deepcopy(solution.get('migration', {}))
    source = source_for_solution(solution)
    confirmations = state.get('confirmations')
    if options.get('confirm_core_corrections') is True:
        confirmations = migration.confirm_core_counts(source, options.get('corrections'), actor=actor,
                                                       role=role, confirmed_at=confirmed_at)
    # Resolve scope and validate numeric/rate inputs before constructing any graph.
    initial = migration.assess(source, settings=settings, confirmations=confirmations)
    settings = initial['settings']
    selected = set(settings['selected_workload_ids'])
    dr_ids = settings.get('dr_workload_ids', [])
    if not isinstance(dr_ids, list) or any(not isinstance(i, str) for i in dr_ids) or len(dr_ids) != len(set(dr_ids)) or not set(dr_ids) <= selected:
        raise ValueError('DR workloads must belong to the selected migration scope.')
    if settings['dr_scope'] == 'selected' and not dr_ids:
        raise ValueError('Choose at least one workload for DR.')
    from .intake import MAX_APPLY_WORKLOADS
    if len(selected) > MAX_APPLY_WORKLOADS:
        raise ValueError(f'Migration supports at most {MAX_APPLY_WORKLOADS} source workloads per opportunity. Split the migration scope before assessing.')
    target = settings['target']
    if target == 'ntt_dpc':
        supplied = settings.get('target_rates', {})
        for key in ('ove', 'acm', 'portworx', 'aap'):
            if supplied.get(key) is None or Decimal(str(supplied[key])) != Decimal(str(migration.DEFAULT_TARGET_RATES[key])):
                raise ValueError('Target subscription rates must match the DPC planning catalog. Product owns catalog pricing.')
        if supplied.get('currency') != 'USD':
            raise ValueError('The DPC planning catalog is denominated in USD.')
    elif target in ('aws', 'azure', 'gcp'):
        from .cloud_price import DEFAULT_REGIONS, load_snapshot, SNAPSHOT_ID
        if settings.get('region', DEFAULT_REGIONS[target]) != DEFAULT_REGIONS[target]:
            raise ValueError('Choose the pinned India region for this provider; other regions require a reviewed catalog mapping.')
        settings['region'] = DEFAULT_REGIONS[target]
        settings['snapshot_id'] = load_snapshot(settings.get('snapshot_id', SNAPSHOT_ID))['version']
    candidate = deepcopy(solution)
    generated = {key for key, meta in candidate.get('management', {}).get('nodes', {}).items() if meta.get('generated')}
    candidate['nodes'] = [n for n in candidate['nodes'] if n['id'] not in generated and n['zone'] != 'Recovery']
    retained = {n['id'] for n in candidate['nodes']}
    if 'workload_inputs' in candidate:
        candidate['workload_inputs'] = {key: value for key, value in candidate['workload_inputs'].items() if key in retained}
    candidate['edges'] = [e for e in candidate['edges'] if e['source'] in retained and e['target'] in retained]
    candidate.pop('management', None)
    candidate.pop('recovery_plan', None)
    candidate.pop('recovery_region', None)
    candidate.pop('guest_clusters', None)
    candidate.setdefault('answers', {})['dr_scope'] = (
        'No DR requested.' if settings['dr_scope'] == 'none' else
        'All selected migration workloads require DR.' if settings['dr_scope'] == 'all' else
        'Only the explicitly selected migration workloads require DR.')
    candidate['mode'] = 'dedicated' if target == 'ntt_dpc' else 'shared'
    candidate['platform'] = 'openshift_virtualization' if target.startswith('ntt_') else target
    if target == 'ntt_dpc':
        # Intake compiles a candidate too; retain its target catalog throughout that boundary.
        candidate['management'] = {'profile': 'ntt_dpc', 'dpc_options': {
            'management_host_count': settings.get('management_host_count', 3),
            'consolidate_clusters': settings['consolidate_clusters']}}
    if target in ('aws', 'azure', 'gcp'):
        candidate['cloud_snapshot'] = {'id': settings['snapshot_id'], 'provider': target}
    rows = [deepcopy(w) for w in source['workloads'] if w['id'] in selected]
    from .intake import workload_summary
    from .design import apply_intake, compile_solution
    preview = {'source': 'migration_inventory', 'source_sha256': source.get('source_sha256') or source['fingerprint'],
               'target': candidate['platform'], 'workloads': rows, 'issues': [], 'summary': workload_summary(rows)}
    for key in ('storage_inventory', 'license_inventory'):
        if key in source:
            preview[key] = deepcopy(source[key])
    candidate = apply_intake(candidate, preview)
    # Rebuild the target workload layer; a source cluster is a placement label only.
    # Intake may compile assumed DR capacity. Replace it with the selected migration
    # scope before creating recovery identities, rather than appending duplicates.
    recovery_nodes = {n['id'] for n in candidate['nodes'] if n['zone'] == 'Recovery'}
    candidate['nodes'] = [n for n in candidate['nodes'] if n['id'] not in recovery_nodes]
    candidate['edges'] = [e for e in candidate['edges'] if e['source'] not in recovery_nodes and e['target'] not in recovery_nodes]
    if 'workload_inputs' in candidate:
        candidate['workload_inputs'] = {key: value for key, value in candidate['workload_inputs'].items() if key not in recovery_nodes}
    if settings['dr_scope'] != 'none':
        candidate['recovery_region'] = rfp_locations[1] if len(rfp_locations)>1 else 'Bengaluru' if candidate.get('region') != 'Bengaluru' else 'Mumbai'
        candidate['recovery_plan'] = {}
        recovery = selected if settings['dr_scope'] == 'all' else set(dr_ids)
        for index, row in enumerate(rows):
            ident = f'intake-{index + 1}'
            include = row['id'] in recovery
            candidate['recovery_plan'][ident] = {'decision': 'include' if include else 'exclude', 'mode': ('warm' if target == 'ntt_dpc' else 'hot') if include else 'unknown',
                                                'note': 'Confirmed migration scope. Full-size recovery capacity is a planning assumption.'}
            if include:
                node = deepcopy(next(n for n in candidate['nodes'] if n['id'] == ident))
                node.update(id='recovery-' + sha256(ident.encode()).hexdigest()[:16], zone='Recovery', recovery_of=ident,
                            label=('DR · ' + row['name'])[:120])
                candidate['nodes'].append(node)
        _recovery_storage(candidate, [row for row in rows if row['id'] in recovery])
        from .topology import primary_services, STANDARD_DR, role as topology_role
        for node in primary_services(candidate):
            if topology_role(node) in STANDARD_DR or any(n.get('recovery_of') == node['id'] for n in candidate['nodes']):
                candidate['recovery_plan'].setdefault(node['id'], {'decision': 'include', 'mode': 'hot',
                    'note': 'Recovery infrastructure and storage follow the selected workload scope.'})
        candidate['answers']['rpo'] = 'DR requested; application RPO and RTO require confirmation.'
    else:
        candidate.pop('recovery_plan', None)
        candidate['answers']['rpo'] = 'No DR required.'
    if target == 'ntt_dpc' and settings.get('use_planning_defaults'):
        candidate['nodes'] = [n for n in candidate['nodes'] if not n['id'].startswith('migration-scope-service-')]
        services = [('migration', 'NTT-MIG-VM-S', 'Standard VM migration', len(rows), 'Primary'),
                    ('onboard-primary', 'NTT-PS-ONBOARD', 'Primary platform onboarding', 1, 'Primary')]
        if settings['dr_scope'] != 'none':
            services.append(('onboard-recovery', 'NTT-PS-ONBOARD', 'Recovery platform onboarding', 1, 'Recovery'))
        for suffix, sku, label, quantity, zone in services:
            candidate['nodes'].append({'id':'migration-scope-service-'+suffix, 'sku':sku, 'label':label,
                'quantity':quantity, 'zone':zone, 'placement':'dedicated', 'platform':'openshift_virtualization',
                'position':{'x':0,'y':0}, 'note':'Standard rehost and onboarding planning scope. Delivery reviews complexity and acceptance; application refactoring is excluded.'})
    candidate = compile_solution(candidate)
    assessment = migration.assess(source, candidate, settings, confirmations)
    candidate['migration'] = {'version': 1, 'intent': 'migration', 'source_estate': source,
                              'settings': assessment['settings'], 'confirmations': confirmations,
                              'assessment': assessment, 'assessment_at': confirmed_at,
                              'assessment_actor': actor}
    return candidate, assessment
