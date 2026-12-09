"""Server-owned assembly of the target graph and intake workload mapping."""
from copy import deepcopy
from .targets import target, forbidden_product

SERVER_FIELDS=('customer_profile','context_sources','architecture_pattern','rfp','management','workloads','intake','cloud_snapshot','assumptions','migration','guest_clusters')


def compile_solution(solution, **options):
    from .management import materialize
    from .domain import validate
    from .topology import wire,sync_recovery
    s=deepcopy(solution)
    if s.get('platform')=='openshift_containers':s['platform']='openshift_virtualization'
    target(s.get('platform','openshift_virtualization'))
    s['architecture_pattern']={'id':s.get('management',{}).get('profile') or s['platform']+'-'+s['mode'], 'version':'2026-10-28.1', 'relationships':'explicit-application-groups-v1'}
    s=pin_cloud(s)
    if s['platform']=='openshift_virtualization':
        from .catalog import PRICEBOOK, ACTIVE_BY_ID, items_for
        is_dpc=s.get('management',{}).get('profile')=='ntt_dpc'
        if is_dpc:
            from .dpc import PRICEBOOK as DPC_PRICEBOOK
            s['pricebook']=DPC_PRICEBOOK
        else:s['pricebook']=PRICEBOOK
        available=items_for(s['pricebook']) if is_dpc else ACTIVE_BY_ID
        for node in s['nodes']:
            if node['sku']!='custom' and node['sku'] not in available:
                node['note']='Current catalog mapping required for '+node['sku']+'. '+node['note'][:850]
                node['sku']='custom'
    s.setdefault('facts',{}).setdefault('reduction_ratio',1)
    from .defaults import compilation_defaults
    s=sync_recovery(s)
    s=compilation_defaults(s)
    prior=s.get('management',{})
    for key in ('infra_waiver','live_migration','rwx'):
        if key not in options and key in prior:options[key]=deepcopy(prior[key])
    from .planning_defaults import apply as planning_defaults
    result=planning_defaults(materialize(wire(planning_defaults(s)),**options))
    result['edges']=sorted(result['edges'],key=lambda edge:edge['id'])
    return validate(result)


def assert_server_fields(candidate,current):
    for key in SERVER_FIELDS:
        if candidate.get(key)!=current.get(key):raise ValueError('Imported workloads, price snapshots and management metadata are server-owned. Use the intake or architecture action.')
    old=current.get('management',{}).get('nodes',{})
    proposed={n['id']:n for n in candidate.get('nodes',[])}
    existing={n['id']:n for n in current.get('nodes',[])}
    for ident in old:
        if not old[ident].get('generated'):continue
        # Canvas positions can change; structural identities and billing treatment cannot.
        if ident not in proposed:raise ValueError('Use the architecture controls to change the managed production stencil.')
        for key in ('sku','template_sku','quantity','zone','platform','architecture_role'):
            if proposed[ident].get(key)!=existing[ident].get(key):raise ValueError('Managed stencil configuration is calculated by the server.')


def apply_intake(solution,preview):
    from .catalog import ACTIVE_BY_ID, PRICEBOOK
    from .defaults import apply as apply_defaults
    from .topology import wire
    from .intake import MAX_APPLY_WORKLOADS
    if len(preview.get('workloads',[]))>MAX_APPLY_WORKLOADS:
        raise ValueError(f'Apply inventory in batches of at most {MAX_APPLY_WORKLOADS} workloads. Split the workbook into opportunities so each architecture remains reviewable.')
    s=deepcopy(solution)
    s['platform']=target(preview['target'])
    s['intake']={k:deepcopy(preview[k]) for k in ('source','source_sha256','target','issues','summary','storage_inventory','license_inventory') if k in preview}
    s['workloads']=deepcopy(preview['workloads'])
    if preview.get('source_estate'):
        prior=s.get('migration',{})
        s['migration']={'version':1,'intent':prior.get('intent','inventory'),
                        'source_estate':deepcopy(preview['source_estate']),
                        'settings':deepcopy(prior.get('settings',{})),
                        'confirmations':None}
    # Imported workload inventory replaces the workload layer, not named network or policy requests.
    from .catalog import is_vm
    removed={n['id'] for n in s['nodes'] if is_vm(n['sku']) or n['id'].startswith('intake-') or n['id'] in ('inventory-storage','rfp-workloads') or forbidden_product(n)}
    s['nodes']=[n for n in s['nodes'] if n['id'] not in removed]
    if 'workload_inputs' in s:s['workload_inputs']={key:value for key,value in s['workload_inputs'].items() if key not in removed}
    s['edges']=[e for e in s['edges'] if e['source'] not in removed and e['target'] not in removed]
    s.pop('recovery_plan',None)
    s['pricebook']=PRICEBOOK
    choices=sorted((i for i in ACTIVE_BY_ID.values() if i.get('family')=='compute_vm' and i['cpu'] and i['memory']),key=lambda i:(i['cpu']*i['memory'],i['cpu'],i['sku']))
    for index,workload in enumerate(s['workloads']):
        cpu=workload.get('vcpu');ram=workload.get('ram_gib')
        item=next((i for i in choices if cpu is not None and ram is not None and i['cpu']>=cpu and i['memory']>=ram),None)
        note=f"Imported workload: {cpu} vCPU, {ram} GiB RAM, {workload.get('disk_gib')} GiB disk. Guest OS: {workload.get('guest_os') or 'unknown'}. Power: {workload.get('power_state') or 'unknown'}. Review sizing and storage allocation."
        s['nodes'].append(dict(id='intake-'+str(index+1),sku=item['id'] if item else 'custom',label=workload['name'][:120],quantity=1,zone='Primary',placement='dedicated' if s['mode']=='dedicated' else 'shared',architecture_role='app',platform=s['platform'],position={'x':0,'y':0},note=note[:1000]))
    s['facts']['vm_count']=len(s['workloads'])
    _plan_inventory_storage(s)
    s['answers']['workload']=f"{len(s['workloads'])} generic workloads imported from {preview.get('source','RVTools')}. Review missing fields, sizing and target mappings."
    s['evidence']={}
    return compile_solution(wire(apply_defaults(s)))


def _plan_inventory_storage(solution):
    """Carry allocated disks into the design without claiming measured demand."""
    from decimal import Decimal, ROUND_CEILING
    workloads=solution['workloads']
    known=[w['disk_gib'] for w in workloads if w.get('disk_gib') is not None]
    gib=sum(Decimal(str(value)) for value in known)
    tb=gib*Decimal(1024**3)/Decimal(10**12)
    minimum=int(tb.to_integral_value(rounding=ROUND_CEILING))
    existing=[n for n in solution['nodes'] if n['sku']=='block' and n['zone']=='Primary']
    retained=sum(n['quantity'] for n in existing)
    quantity=max(retained,minimum)
    complete=len(known)==len(workloads)
    solution['intake']['storage_plan']={
        'source_allocated_gib':float(gib),'source_decimal_tb':float(tb),
        'planning_tb':quantity,'known_workloads':len(known),'total_workloads':len(workloads),
        'status':'assumed' if complete else 'incomplete',
        'basis':'Allocated virtual disks, including powered-off workloads; not measured usage. Confirm exclusions, growth, performance, protection and catalog unit conversion.',
    }
    if quantity>retained:
        note=f"{solution.get('intake',{}).get('source','Inventory')} allocated disks: {gib:g} GiB ({tb:.3f} decimal TB). Rounded up to whole TB planning units; confirm scope and performance. This is allocated capacity, not measured usage."
        if existing:
            existing[0]['quantity']+=quantity-retained
            existing[0]['note']=note
        else:
            solution['nodes'].append(dict(id='inventory-storage',sku='block',label='Imported workload storage',quantity=quantity,zone='Primary',placement='dedicated' if solution['mode']=='dedicated' else 'shared',architecture_role='storage',platform=solution['platform'],position={'x':0,'y':0},note=note))
    # Imported allocation is a proposal; do not mark the storage requirement answered.
    if complete and quantity:
        solution['facts']['block_tb']=quantity


def pin_cloud(solution):
    from .cloud_price import SNAPSHOT_ID, DEFAULT_REGIONS, map_workload, load_snapshot
    from .catalog import BY_ID, PRICEBOOK, is_vm
    provider=solution.get('platform')
    if provider not in DEFAULT_REGIONS:
        if solution.get('cloud_snapshot'):
            solution.pop('cloud_snapshot',None);solution['pricebook']=PRICEBOOK
            for node in solution['nodes']:
                if node['sku'].startswith('cloud:'):node['sku']='custom';node['note']='Choose an approved OpenShift workload configuration. '+node['note'][:900]
        return solution
    prior=solution.get('cloud_snapshot',{})
    version=prior.get('id',SNAPSHOT_ID) if prior.get('provider')==provider else SNAPSHOT_ID
    region=DEFAULT_REGIONS[provider]
    snapshot=load_snapshot(version)
    solution['cloud_snapshot']={'id':version,'sha256':snapshot['sha256'],'provider':provider,'region':region,'currency':snapshot['currency'],'monthly_hours_assumption':snapshot['monthly_hours_assumption']}
    solution['pricebook']='cloud/'+provider+'/'+region+'/'+version
    for node in solution['nodes']:
        source_workload=None
        if node['id'].startswith('intake-'):
            try:source_workload=solution.get('workloads',[])[int(node['id'][7:])-1]
            except (ValueError,IndexError):pass
        item=BY_ID.get(node['sku'],{})
        if is_vm(node['sku']) or source_workload is not None:
            mapped=map_workload(source_workload or {'vcpu':item.get('cpu'),'ram_gib':item.get('memory'),'guest_os':None},provider,region,version)
            chosen=mapped.get('item') or mapped.get('catalog_item')
            if chosen:node['sku']=chosen['id']
            else:
                node['sku']='custom'
                prefix='Public cloud workload mapping needs Product review. '
                if not node['note'].startswith(prefix):node['note']=prefix+node['note'][:900]
        elif node['sku']!='custom':
            node['sku']='custom';node['note']='Cloud service mapping and selling price required. '+node['note'][:900]
        node.pop('template_sku',None)
        node['platform']=provider;node['placement']='shared'
    solution['mode']='shared'
    return solution
