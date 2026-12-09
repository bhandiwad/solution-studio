from .catalog import is_vm
"""Typed draft application dependencies and per-service recovery scope."""
from copy import deepcopy
import hashlib

ROLES=('internet','firewall','dmz','load_balancer','app','database','messaging','service_host','storage','logging','backup','replication','dns','other')
STANDARD_DR={'internet','firewall','load_balancer'}
RECOVERABLE=set(ROLES)-{'backup','replication','other'}
POSITIONS={'internet':(0,0),'firewall':(270,0),'dmz':(270,280),'load_balancer':(540,0),'app':(810,0),'database':(1080,0),'messaging':(1080,280),'service_host':(1080,560),'storage':(810,560),'logging':(270,560),'backup':(0,280),'replication':(0,560),'dns':(540,280),'other':(540,560)}


def is_template_workload(solution, node):
    """Resolve source metadata by identity, including a recovery copy of a template."""
    ident = node.get('recovery_of') or node['id']
    workloads = solution.get('workloads', [])
    explicit = [workload for workload in workloads if workload.get('node_id') == ident]
    if explicit:
        return len(explicit) == 1 and explicit[0].get('environment') == 'template'
    if ident.startswith('intake-') and ident[7:].isdigit():
        index = int(ident[7:]) - 1
        return 0 <= index < len(workloads) and workloads[index].get('environment') == 'template'
    return False


def role(node):
    if node.get('software') and is_vm(node['sku']):return 'service_host'
    if node.get('architecture_role') in ROLES:return node['architecture_role']
    sku=node['sku'];name=(node.get('software','')+' '+node['label']).lower()
    if node.get('template_sku')=='NTT-NET-DNS' or 'dns' in name:return 'dns'
    if sku=='internet':return 'internet'
    if sku=='firewall' or 'firewall' in name:return 'firewall'
    if 'dmz' in name:return 'dmz'
    if sku=='lb' or 'load balanc' in name:return 'load_balancer'
    if node.get('software') and is_vm(sku):return 'service_host'
    if sku=='db' or any(v in name for v in ('postgres','mysql','mongodb','oracle database')):return 'database'
    if any(v in name for v in ('kafka','rabbitmq','redis')):return 'messaging'
    if is_vm(sku) or node.get('requirement_kind')=='vm_capacity':return 'app'
    from .catalog import BY_ID
    if BY_ID.get(sku,{}).get('family')=='backup' or sku in ('backup','backup-repo','immutable'):return 'backup'
    if sku in ('block','file','object') or ('storage' in name and 'logging' not in name):return 'storage'
    if 'logging' in name or 'siem' in name:return 'logging'
    if sku=='backup':return 'backup'
    if sku=='dr':return 'replication'
    return 'other'


def primary_services(solution):
    platform=solution.get('management',{}).get('nodes',{})
    return [n for n in solution['nodes'] if n['zone']=='Primary' and role(n) in RECOVERABLE and not platform.get(n['id'],{}).get('generated')]


def sync_recovery(solution):
    """Materialize proposed recovery scope without inventing standby capacity or prices."""
    from .design_contract import dr_requested
    dpc=solution.get('management',{}).get('profile')=='ntt_dpc'
    if dpc and dr_requested(solution):solution.setdefault('recovery_plan',{})
    if 'recovery_plan' not in solution:return solution
    plan=solution['recovery_plan'];sources={n['id']:n for n in primary_services(solution)}
    removed={n['id'] for n in solution['nodes'] if n.get('recovery_of') and (n['recovery_of'] not in sources or (role(sources[n['recovery_of']]) not in STANDARD_DR and plan.get(n['recovery_of'],{}).get('decision')=='exclude'))}
    solution['nodes']=[n for n in solution['nodes'] if n['id'] not in removed]
    if 'workload_inputs' in solution:
        solution['workload_inputs']={key:value for key,value in solution['workload_inputs'].items() if key not in removed}
    solution['edges']=[e for e in solution['edges'] if e['source'] not in removed and e['target'] not in removed]
    solution['recovery_plan']={key:value for key,value in plan.items() if key in sources}
    for ident,source in sources.items():
        if role(source) in STANDARD_DR:
            solution['recovery_plan'][ident]={'decision':'include','mode':'hot','note':'Standard recovery infrastructure; included automatically. Capacity and vendor entitlements require delivery validation.'}
        entry=solution['recovery_plan'].setdefault(ident,{'decision':'pending','mode':'unknown','note':''})
        dpc_capacity=dpc and source['sku']!='custom' and role(source) in {'app','database','messaging','service_host','storage','logging','dns'}
        if dpc_capacity and entry['decision']=='pending':
            entry.update(decision='include',mode='warm',note='Planning assumption: full primary capacity in warm standby. Confirm or change recovery scope; delivery must validate recovery performance.')
        if entry['decision']=='exclude':continue
        existing=next((n for n in solution['nodes'] if n.get('recovery_of')==ident),None)
        if existing:
            if (role(source) in STANDARD_DR or dpc_capacity) and source['sku']!='custom' and existing['sku']=='custom' and existing['id'].startswith('recovery-'):
                existing.update(sku=source['sku'],quantity=source['quantity'],note='Standard recovery infrastructure: mirrors primary configuration; delivery validates failover capacity.')
            existing['architecture_role']=role(source)
            continue
        if role(source) in STANDARD_DR or dpc_capacity:
            recovery=deepcopy(source);recovery.update(id='recovery-'+hashlib.sha256(ident.encode()).hexdigest()[:16],zone='Recovery',recovery_of=ident,architecture_role=role(source),label=('DR · '+source['label'])[:120],note=('Planning assumption: full primary capacity in warm standby; validate recovery performance.' if dpc_capacity else 'Standard recovery infrastructure: mirrors primary configuration; validate failover capacity and entitlements.'))
            if dpc_capacity and source['sku']=='block':
                import math
                recovery['quantity']=math.ceil(source['quantity']*1.15)
                recovery['note']='Planning assumption: primary block capacity plus 15% replication journal reserve, rounded up to TB. No concurrent test clone.'
            solution['nodes'].append(recovery)
            continue
        # Reuse an explicitly provisioned same-service recovery node when unambiguous.
        candidates=[n for n in solution['nodes'] if n['zone']=='Recovery' and not n.get('recovery_of') and role(n)==role(source)]
        peers=[n for n in sources.values() if role(n)==role(source)]
        if len(candidates)==1 and len(peers)==1:
            candidates[0]['recovery_of']=ident
            continue
        names={'app':'Application VM tier','database':source['label'],'messaging':source['label'],'service_host':source['label'],'firewall':source['label'],'storage':source['label'],'logging':'Audit logging / retention','dmz':'Partner API DMZ','load_balancer':'Application load balancer','internet':'Internet connectivity','dns':'DNS service'}
        key='recovery-'+hashlib.sha256(ident.encode()).hexdigest()[:16]
        solution['nodes'].append({'id':key,'sku':'custom','label':('DR · '+names[role(source)])[:120],'quantity':1,'zone':'Recovery','placement':source.get('placement','shared'),'position':dict(source['position']),'architecture_role':role(source),**({'security_zone':source['security_zone']} if source.get('security_zone') else {}),'recovery_of':ident,'requirement_kind':'service','note':f"Proposed recovery service for {source['label']} (primary quantity {source['quantity']}). One scope item, not sized capacity. Confirm inclusion, standby mode, compute/license capacity and price; {solution['answers'].get('rpo','RPO to confirm')}."[:1000]})
    return solution


def wire(solution,replace=False):
    generated=[]
    platform=solution.get('management',{}).get('nodes',{})
    application_nodes=[n for n in solution['nodes'] if not platform.get(n['id'],{}).get('generated')]
    templates={n['id'] for n in solution['nodes'] if is_template_workload(solution,n)}
    from .diagram_overview import _source_workload
    def compatible(a,b,*,data=False):
        left,right=a.get('application_group'),b.get('application_group')
        if left and right:
            return left==right
        if data and (left or right):
            return False
        first=(_source_workload(solution,a) or {}).get('environment','unknown')
        second=(_source_workload(solution,b) or {}).get('environment','unknown')
        if first!='unknown' and second!='unknown' and first!=second:return False
        if data:
            return sum(n['zone']==b['zone'] and role(n)==role(b) for n in application_nodes)==1
        return True
    def connect(source,target,label,kind):
        if source['id']==target['id']:return
        if kind=='traffic' and (source['id'] in templates or target['id'] in templates):return
        key='flow-'+hashlib.sha256((source['id']+'|'+target['id']+'|'+kind).encode()).hexdigest()[:18]
        generated.append({'id':key,'source':source['id'],'target':target['id'],'label':label,'kind':kind,'basis':'pattern'})
    for zone in ('Primary','Recovery'):
        groups={r:[n for n in application_nodes if n['zone']==zone and role(n)==r] for r in ROLES}
        for workload in groups['app']+groups['service_host']:
            for operations in application_nodes:
                if operations['sku'] in ('managed','managed-24') and operations['zone']==zone and operations.get('placement')==workload.get('placement'):
                    connect(workload,operations,'NTT-managed OS operations','dependency')
        for left,right,label in [('internet','firewall','HTTPS'),('firewall','dmz','Partner APIs'),('dmz','load_balancer','Publish APIs'),('load_balancer','app','App traffic'),('app','database','SQL'),('app','messaging','Events')]:
            for a in groups[left]:
                for b in groups[right]:
                    if compatible(a,b,data=left=='app'):
                        connect(a,b,'Database traffic' if right=='database' else label,'traffic')
        if groups['load_balancer']:
            for a in groups['firewall']:
                for b in groups['load_balancer']:connect(a,b,'App ingress','traffic')
        if not groups['load_balancer']:
            for a in groups['dmz'] or groups['firewall']:
                for b in groups['app']:connect(a,b,'Application ingress','traffic')
        for host in groups['service_host']:
            workload=host.get('software') or host['label'].replace('DR · ','').split(' · ')[0]
            services=[n for n in groups['database']+groups['messaging'] if workload.lower() in n['label'].lower()]
            for service in services:connect(service,host,'Runs on','dependency')
            if not services:
                for app in groups['app']:
                    if compatible(app,host,data=True):connect(app,host,'Service traffic','traffic')
        for key in ('app','database','messaging','service_host'):
            for a in groups[key]:
                disk_profile = solution.get('workload_inputs', {}).get(a['id'], {})
                disk_fields = [name for name in disk_profile if name in {
                    'disk_os_node_ids', 'disk_app_node_ids', 'disk_data_node_ids', 'disk_logs_node_ids', 'disk_temp_node_ids'}]
                owned = {ident for name in disk_fields for ident in disk_profile[name]}
                for b in groups['storage']:
                    if disk_fields and b['id'] not in owned:continue
                    if not disk_fields and len(groups['storage'])>1 and not (a.get('application_group') and a.get('application_group')==b.get('application_group')):continue
                    connect(a,b,{'app':'App volumes','database':'DB volumes','messaging':'Broker data','service_host':'Host volumes'}[key],'dependency')
        for service in groups['app']+groups['database']+groups['messaging']:
            for dns in groups['dns']:connect(service,dns,'Name resolution','dependency')
        for key in ('firewall','app','database','messaging'):
            for a in groups[key]:
                for b in groups['logging']:connect(a,b,'Audit logs','logging')
    for controller in [n for n in solution['nodes'] if role(n)=='replication']:
        for app in [n for n in solution['nodes'] if n['zone']=='Recovery' and role(n)=='app']:connect(controller,app,'Recovery coordination','dependency')
    primary={n['id']:n for n in solution['nodes'] if n['zone']=='Primary'}
    for target in solution['nodes']:
        source=primary.get(target.get('recovery_of'))
        if source:
            labels={'database':'Database replication','messaging':'Messaging replication','storage':'Volume replication','app':'Images / configuration','logging':'Protected audit-log copy'}
            connect(source,target,labels.get(role(source),'Configuration sync'),'replication')
    for source in primary.values():
        if platform.get(source['id'],{}).get('generated'):continue
        if role(source) in ('database','messaging','service_host','storage') or role(source)=='app' and solution.get('answers',{}).get('backup_scope'):
            for target in application_nodes:
                if target['zone']=='Primary' and role(target)=='backup':
                    label='Backup protection' if target['sku']=='backup' or 'BKP-CV-LIC' in target['sku'] or platform.get(target['id'],{}).get('role') in ('backup','backup_allocation') else 'Backup copy'
                    connect(source,target,label,'backup')
    for protection in application_nodes:
        if role(protection)=='backup':
            for operations in application_nodes:
                if operations['sku']=='NTT-MS-BKP' and operations['zone']==protection['zone']:
                    connect(protection,operations,'Managed backup operations','dependency')
    manual=[e for e in solution['edges'] if not e['id'].startswith('flow-') or e.get('basis')=='confirmed']
    generated_kinds={(e['source'],e['target']):e['kind'] for e in generated}
    manual=[{**e,'kind':e.get('kind',generated_kinds.get((e['source'],e['target']),'dependency'))} for e in manual]
    manual_pairs={(e['source'],e['target']) for e in manual}
    solution['edges']=manual+[e for e in generated if (e['source'],e['target']) not in manual_pairs]
    return solution


def arrange(solution):
    counts={}
    for node in solution['nodes']:
        key=(node['zone'],role(node));i=counts.get(key,0);counts[key]=i+1
        x,y=POSITIONS[role(node)]
        if node.get('position') in (None,{'x':0,'y':0}):
            node['position']={'x':x,'y':y+i*210}
    return solution


def plan(solution,include_recovery=True):
    from .domain import validate
    result=deepcopy(solution)
    from .design_contract import dr_requested,security_zone
    from .defaults import no_dr
    include_recovery=(include_recovery or dr_requested(result)) and not no_dr(result.get('answers',{}).get('dr_scope','') or result.get('brief',''))
    if include_recovery:result.setdefault('recovery_plan',{})
    result=sync_recovery(result)
    result=arrange(wire(result,replace=True))
    for node in result['nodes']:
        node['architecture_role']=role(node)
        node.setdefault('security_zone',security_zone(node))
        if node['label']=='VMs · sizing pending' and is_vm(node['sku']):node['label']='Application VMs'
    result['topology_version']=1
    result['evidence']={}
    return validate(result)


def findings(solution):
    issues=[]
    def add(key,message):issues.append({'key':key,'message':message,'level':'blocking'})
    nodes={n['id']:n for n in solution['nodes']}
    for edge in solution['edges']:
        if edge.get('kind')=='traffic' and edge['source'] in nodes and edge['target'] in nodes and role(nodes[edge['source']])=='internet' and role(nodes[edge['target']])=='database':
            add('public-database-'+edge['id'],'A database cannot be connected directly to the Internet. Route access through the application and security layers.')
    for zone in ('Primary','Recovery'):
        services=[n for n in solution['nodes'] if n['zone']==zone and role(n) in ('database','messaging')]
        unresolved=[n for n in services if not any(e['target']==n['id'] and e.get('kind')=='traffic' for e in solution['edges'])]
        if unresolved:
            issues.append({'key':'application-relationships-'+zone,'level':'warning','message':'Assign application groups or explicit connections for '+', '.join(n['label'] for n in unresolved[:4])+'. Source VLAN membership does not establish application dependencies.'})
    if any(n['sku']=='dr' for n in solution['nodes']) and 'recovery_plan' not in solution:
        add('dr-service-scope','DR replication alone is not a recovery environment. Define which primary services must recover, their standby mode and capacity.')
    for source in primary_services(solution):
        if 'recovery_plan' not in solution:continue
        entry=solution['recovery_plan'].get(source['id'],{})
        if entry.get('decision') not in ('include','exclude'):add('dr-scope-'+source['id'],'Confirm DR scope for '+source['label']+'.')
        elif entry['decision']=='exclude' and len(entry.get('note','').strip())<10:add('dr-exclusion-'+source['id'],'Record why '+source['label']+' is excluded from DR and how dependent services recover.')
        elif entry['decision']=='include':
            if entry.get('mode','unknown')=='unknown':add('dr-mode-'+source['id'],'Choose the recovery operating mode for '+source['label']+'.')
            if not any(n.get('recovery_of')==source['id'] for n in solution['nodes']):add('dr-missing-'+source['id'],'Add recovery capacity for '+source['label']+'.')
    if solution.get('topology_version'):
        linked={v for e in solution['edges'] for v in (e['source'],e['target'])}
        for n in solution['nodes']:
            if role(n) in RECOVERABLE and n['id'] not in linked:add('disconnected-'+n['id'],n['label']+' has no architecture relationship.')
    return issues
