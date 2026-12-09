from .catalog import is_vm
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
import math
from .catalog import BY_ID, PRICEBOOK, template, items_for
from .targets import forbidden_product, reject_target_request

SELF_HOSTED_SERVICES=('MySQL','MongoDB','Kafka','RabbitMQ','Redis')

ROLES=['sales','architect','product','finance','delivery','business_head','customer']
REQUIREMENTS=[
 ('platform','Target platform','OpenShift Virtualization, AWS, Azure or GCP?'),
 ('database_replication','Database replication','For each database: primary/replica or cluster, replica count, sync/async, failover and DR strategy?'),
 ('dr_scope','Disaster recovery scope','Should all services run in DR? Propose all, then confirm exclusions and hot/warm/cold capacity.'),
 ('locations','Primary and recovery locations','Where should primary and recovery services run?'),
 ('services','Platform services','Which database, messaging and cache services are required?'),
 ('catalog_requests','Services awaiting catalog mapping','Which requested services need approved catalog mappings?'),
 ('compliance','Security and compliance','Which controls, network isolation and compliance scope are required?'),
 ('network','Application exposure','Which applications need public or private access?'),
 ('timeline','Migration deadline','What is the target go-live date, including year?'),
 ('budget','Cost objective','What is the baseline cost and target reduction?'),
 ('workload','Workload and scale','What applications, user concurrency and growth must this design support?'),
 ('tenancy','Isolation','Is logical isolation sufficient, or are dedicated physical hosts mandatory?'),
 ('availability','Availability','Which failures must the application tolerate?'),
 ('storage','Storage performance','How much usable storage, IOPS and throughput are required?'),
 ('rpo','Recovery point','What is the maximum acceptable data loss, in minutes?'),
 ('rto','Recovery time','How quickly must the application recover, in minutes?'),
 ('backup_scope','Backup scope','Which application data, persistent volumes, databases and system configurations must be backed up?'),
 ('retention','Backup retention','How long must backups be retained? Is immutability required?'),
 ('licenses','Software entitlement','Which OS and database editions are needed, and who owns the licenses?'),
 ('management','Service responsibilities','Who manages the OS, database, security and application?'),
 ('gpu','AI workload','Model, precision, context length, concurrency and latency target?'),
]

def clean_text(v,limit=1000):
    if not isinstance(v,str) or len(v)>limit or '\x00' in v:raise ValueError('Invalid text field.')
    return v.strip()

def validate(raw):
    if not isinstance(raw,dict):raise ValueError('A solution object is required.')
    data=deepcopy(raw)
    if data.get('mode') not in ('shared','dedicated','hybrid'):raise ValueError('Choose shared, dedicated or hybrid infrastructure.')
    if data.get('region') not in ('Mumbai','Chennai','Bengaluru',*data.get('rfp',{}).get('locations',[])):raise ValueError('Choose a supported location.')
    data['recovery_region']=data.get('recovery_region','')
    if data['recovery_region'] not in ('','Mumbai','Chennai','Bengaluru',*data.get('rfp',{}).get('locations',[])):raise ValueError('Choose a supported recovery location.')
    data['name']=clean_text(data.get('name'),160)
    if not data['name']:raise ValueError('Opportunity name is required.')
    data['brief']=clean_text(data.get('brief',''),6000)
    reject_target_request(data['brief'])
    if type(data.get('discount')) not in (int,float) or not math.isfinite(data['discount']) or not 0<=data['discount']<=50:raise ValueError('Discount must be between 0 and 50 percent.')
    if data.get('term') not in (12,24,36,60):raise ValueError('Choose a 12, 24, 36 or 60 month term.')
    if not isinstance(data.get('answers'),dict) or any(k not in {r[0] for r in REQUIREMENTS} for k in data['answers']):raise ValueError('Invalid requirements.')
    data['answers']={k:clean_text(v) for k,v in data['answers'].items()}
    nodes=data.get('nodes');edges=data.get('edges')
    if not isinstance(nodes,list) or not 1<=len(nodes)<=500 or not isinstance(edges,list) or len(edges)>5000:raise ValueError('A solution needs 1–500 components and at most 5000 connections.')
    seen=set()
    for n in nodes:
        if forbidden_product(n):raise ValueError('VMware products are out of scope for a target design.')
        if not isinstance(n,dict) or set(n)-{'application_group','placement','commitment_months','software','template_sku','requirement_kind','architecture_role','recovery_of','security_zone','platform','database_config','cmdb_ci'}!={'id','sku','label','quantity','zone','position','note'}:raise ValueError('Invalid component fields.')
        from .topology import ROLES
        if n.get('architecture_role') is not None and n['architecture_role'] not in ROLES:raise ValueError('Invalid architecture role.')
        if n.get('recovery_of') is not None and (not isinstance(n['recovery_of'],str) or n['zone']!='Recovery'):raise ValueError('Recovery links belong to recovery components.')
        if n.get('requirement_kind') not in (None,'vm_capacity','firewall','network','logging','service'):raise ValueError('Invalid unresolved requirement kind.')
        if n.get('template_sku'):
            from .builder import TEMPLATES
            if n['template_sku'] not in TEMPLATES or n['sku']!='custom':raise ValueError('SKU templates remain unpriced product requests until catalog mapping.')
        if 'application_group' in n:n['application_group']=clean_text(n['application_group'],80).strip()
        if 'cmdb_ci' in n:n['cmdb_ci']=clean_text(n['cmdb_ci'],160)
        n['id']=clean_text(n['id'],80)
        if not n['id'] or n['id'] in seen:raise ValueError('Component identifiers must be unique.')
        seen.add(n['id'])
        if n['sku'] not in BY_ID and n['sku']!='custom':raise ValueError('Unknown catalog item.')
        if type(n['quantity']) is not int or not 1<=n['quantity']<=10000:raise ValueError('Component quantity must be 1–10000.')
        software=n.get('software')
        if software is not None and (software not in SELF_HOSTED_SERVICES or not is_vm(n['sku'])):raise ValueError('A manual software alternative needs a supported workload and a catalog VM.')
        commitment=n.get('commitment_months',0)
        if type(commitment) is not int or commitment not in (0,12,36):raise ValueError('Choose on-demand, 12-month or 36-month reserved capacity.')
        if commitment and (str(commitment) not in items_for(data.get('pricebook')).get(n['sku'],{}).get('reservation_rates',{}) or commitment>data['term']):raise ValueError('Reserved capacity needs an eligible SKU and a contract at least as long as the commitment.')
        tenancy=BY_ID.get(n['sku'],{}).get('tenancy','both')
        n['placement']=n.get('placement',tenancy if tenancy in ('shared','dedicated') else ('shared' if data['mode']=='hybrid' else data['mode']))
        if n['placement'] not in ('shared','dedicated'):raise ValueError('Choose shared or dedicated placement for each component.')
        n['label']=clean_text(n['label'],120);n['note']=clean_text(n['note'],1000)
        if not n['label']:raise ValueError('Component name is required.')
        if n['zone'] not in ('Primary','Recovery','Edge'):raise ValueError('Invalid deployment zone.')
        if not isinstance(n['position'],dict) or set(n['position'])!={'x','y'} or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>20000 for v in n['position'].values()):raise ValueError('Invalid canvas position.')
    from .design_contract import validate_decisions
    validate_decisions(data)
    baseline_nodes={n['id']:n for n in data.get('baseline',{}).get('solution',{}).get('nodes',[])}
    if any(n['id'] in baseline_nodes and n.get('cmdb_ci')!=baseline_nodes[n['id']].get('cmdb_ci') for n in nodes):raise ValueError('Imported CI identity cannot change. Model replacement as an explicit removal and addition.')
    edge_ids=set()
    for e in edges:
        if not isinstance(e,dict) or set(e)-{'kind','basis'}!={'id','source','target','label'}:raise ValueError('Invalid connection.')
        if e.get('kind','dependency') not in ('traffic','dependency','replication','backup','logging'):raise ValueError('Invalid relationship type.')
        if e.get('basis') not in (None,'pattern','confirmed'):raise ValueError('Invalid relationship provenance.')
        e['id']=clean_text(e['id'],80);e['label']=clean_text(e['label'],100)
        if e['id'] in edge_ids or e['source'] not in seen or e['target'] not in seen or e['source']==e['target']:raise ValueError('Connections must join distinct existing components with unique IDs.')
        edge_ids.add(e['id'])
    primary_ids={n['id'] for n in nodes if n['zone']=='Primary'}
    recovery_sources=[n['recovery_of'] for n in nodes if n.get('recovery_of')]
    if any(i not in primary_ids for i in recovery_sources) or len(recovery_sources)!=len(set(recovery_sources)):raise ValueError('Recovery components need unique existing primary counterparts.')
    if 'recovery_plan' in data:
        plan=data['recovery_plan']
        if not isinstance(plan,dict) or len(plan)>500 or set(plan)-primary_ids:raise ValueError('Recovery scope must refer to current primary components.')
        for entry in plan.values():
            if not isinstance(entry,dict) or set(entry)!={'decision','mode','note'} or entry['decision'] not in ('pending','include','exclude') or entry['mode'] not in ('unknown','hot','warm','cold'):raise ValueError('Invalid recovery scope decision.')
            entry['note']=clean_text(entry['note'])
    if data.get('topology_version') not in (None,1):raise ValueError('Unsupported topology version.')
    from .rules import validate_facts
    data['facts']=validate_facts(data.get('facts',{}))
    if 'workload_inputs' in data:
        from .rule_extensions import declarations
        workload_fields=declarations()['WORKLOAD_FIELDS']
        profiles=data['workload_inputs']
        if not isinstance(profiles,dict) or len(profiles)>500 or set(profiles)-seen:
            raise ValueError('Workload inputs must belong to existing architecture components.')
        for ident,values in profiles.items():
            if not isinstance(values,dict) or set(values)-workload_fields:
                raise ValueError('Use registered workload sizing inputs; approvals and prices are not design facts.')
            profiles[ident]=validate_facts(values)
    data['evidence']=data.get('evidence',{})
    if not isinstance(data['evidence'],dict):raise ValueError('Invalid evidence.')
    data['pricebook']=data.get('pricebook','INR-2026-10-01')
    active_items=items_for(data['pricebook'])
    if any(n['sku']!='custom' and n['sku'] not in active_items for n in nodes):raise ValueError('This offering requires the current pricebook. Apply current catalog prices in Commercials before adding it.')
    return {k:data[k] for k in ('customer_profile','context_sources','architecture_pattern','rfp','workload_inputs','guest_clusters','migration','management','workloads','intake','assumptions','cloud_snapshot','platform','baseline','recovery_plan','topology_version','facts','evidence','pricebook','name','brief','mode','region','recovery_region','term','discount','answers','nodes','edges') if k in data}

def price(data):
    from .management import included
    priced_items=items_for(data.get('pricebook'))
    billable=[n for n in data['nodes'] if not included(data,n['id'])]
    factor=(Decimal(100)-Decimal(str(data['discount'])))/100
    lines=[]
    for n in billable:
        sku=priced_items.get(n['sku'])
        from .catalog import is_priced
        if not is_priced(sku):continue
        commitment=n.get('commitment_months',0)
        if commitment and (str(commitment) not in sku.get('reservation_rates',{}) or commitment>data['term']):raise ValueError('Invalid reserved-capacity commitment.')
        base=sku.get('reservation_rates',{}).get(str(commitment),sku['price'])
        if not commitment and sku.get('annual_price') is not None and not sku['one_time']:
            base=Decimal(str(sku['annual_price']))/12
        discounted=Decimal(str(base))*factor
        floor=(Decimal(str(sku['annual_floor']))/12 if sku.get('annual_floor') is not None and not sku['one_time'] else Decimal(str(sku['floor'])))
        unit=discounted.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        total=(Decimal(str(base))*factor*n['quantity']).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        lines.append({'commitment_months':commitment,'committed_unit_price':float(base),'node':n['id'],'sku':sku['sku'],'name':n['label'],'quantity':n['quantity'],'unit':sku['unit'],'unit_price':float(unit),'list_price':sku['price'],'floor':float(floor),'total':float(total),'one_time':sku['one_time'],'below_floor':discounted<floor,'estimated':sku.get('price_status',sku.get('status'))=='estimated'})
    recurring=sum((Decimal(str(x['total'])) for x in lines if not x['one_time']),Decimal(0))
    setup=sum((Decimal(str(x['total'])) for x in lines if x['one_time']),Decimal(0))
    contract_total=recurring*data['term']+setup
    from .catalog import currency_for
    return {'complete':all(is_priced(priced_items.get(n['sku'])) for n in billable),'unpriced_nodes':[{'id':n['id'],'name':n['label'],'sku':n.get('template_sku'),'unit_price':None} for n in billable if not is_priced(priced_items.get(n['sku']))],'lines':lines,'monthly':float(recurring),'setup':float(setup),'contract':float(contract_total.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)),'rounding_policy':'monthly_line_half_up_contract_from_schedule_v1','finance_required':data['discount']>10 or any(x['below_floor'] for x in lines),'pricebook':data.get('pricebook','INR-2026-10-01'),'currency':currency_for(data.get('pricebook'))}

def checks(data):
    items=[]
    def add(key,message,level='warning'):items.append({'key':key,'message':message,'level':level})
    requested=data.get('facts',{}).get('vm_count')
    allocated=sum(n['quantity'] for n in data['nodes'] if is_vm(n['sku']) and n['zone']=='Primary')
    if requested and allocated!=requested:add('vm-capacity',f'{int(requested)} primary VMs requested; {allocated} mapped to VM sizes. Resolve the difference before approval.','blocking')
    answers=data['answers'];skus={n['sku'] for n in data['nodes']}
    if answers.get('catalog_requests','').strip():add('catalog-requests','Product mapping required: '+answers['catalog_requests'],'blocking')
    for key,label,_ in REQUIREMENTS:
        if key not in ('workload','management'):continue
        if not answers.get(key):add('question-'+key,f'Confirm {label.lower()}.','blocking')
    for n in data['nodes']:
        from .management import included
        if included(data,n['id']):continue
        if forbidden_product(n):
            add('target-'+n['id'],'VMware target components are out of scope. Select a supported target and replace this historical component.','blocking');continue
        sku=items_for(data.get('pricebook')).get(n['sku'])
        if n.get('software'):add('manual-'+n['id'],f"{n['software']} is a manually deployed VM workload. Validate edition/license, deployment effort, operations owner, storage, backup and HA/DR; the VM price covers compute only.")
        code=n.get('template_sku') or (sku or {}).get('sku')
        if n.get('template_sku') or (sku or {}).get('provenance')=='supplied_source':
            from .builder import dependency_plan
            plan=dependency_plan(data,code,n['zone'])
            missing=[i['sku'] for i in plan['items'] if i['sku']!=code and not i['existing_node']]
            missing += [d['requirement'] for d in plan['open_items']]
            for requirement in sorted(set(missing)):add('dependency-'+n['id']+'-'+requirement,'Resolve dependency '+requirement+' for '+n['label']+' at '+n['zone']+'.','blocking')
        from .catalog import is_priced
        if sku and not is_priced(sku):add('catalog-price-'+n['id'],f"Price and floor approval required for {sku['sku']}; no commercial rate is supplied.",'blocking')
        if sku and sku.get('quantity_conversion'):add('catalog-unit-'+n['id'],sku['quantity_conversion'],'blocking')
        if not sku:add('custom-'+n['id'],f"Product review required: {n['label']}.",'blocking');continue
        if sku['tenancy'] not in ('both',n.get('placement',data['mode'])) or (data['mode']!='hybrid' and n.get('placement',data['mode'])!=data['mode']):add('tenancy-'+n['id'],f"{n['label']} is not eligible for this environment.",'blocking')
    if not any(n['sku']=='backup' or n.get('architecture_role')=='backup' for n in data['nodes']):add('backup','No managed backup included. Confirm the protection plan.','blocking')
    if not any(n['sku']=='firewall' or n.get('requirement_kind')=='firewall' or n.get('architecture_role')=='firewall' for n in data['nodes']):add('firewall','No firewall included. Confirm network protection.','blocking')
    if ('dr' in skus or any(n['zone']=='Recovery' for n in data['nodes'])) and not data.get('recovery_region'):add('dr-location','Confirm the recovery site location.','blocking')
    if 'dr' in skus and not any(n['zone']=='Recovery' and (is_vm(n['sku']) or n['sku'] in ('host','host-xl')) for n in data['nodes']):add('dr-compute','DR replication is included, but recovery compute has not been allocated.','blocking')
    if data['mode'] in ('dedicated','hybrid') and data.get('facts',{}).get('failed_hosts',0)>0 and any(n['sku'] in ('host','host-xl') for n in data['nodes']) and sum(n['quantity'] for n in data['nodes'] if n['sku'] in ('host','host-xl'))<=data['facts']['failed_hosts']:add('host-resilience','A single host cannot provide host-failure resilience.','blocking')
    if skus.intersection({'gpu','gpu-cluster'}):add('gpu-benchmark','GPU sizing and site capacity require delivery validation.')
    if skus.intersection({'sql','windows'}):add('license','Validate core coverage, edition and entitlement before technical approval.')
    if not data['edges']:add('connections','Components are not connected. Document the architecture dependencies.','blocking')
    from .topology import findings
    from .design_contract import findings as decision_findings
    extra=[]
    if data.get('management'):
        from .management import findings as management_findings
        extra=management_findings(data)
    if data.get('platform') in ('vmware','mixed'):
        add('target-platform','Select OpenShift Virtualization, AWS, Azure or GCP before this historical design can proceed.','blocking')
    from .rfp_handover import findings as rfp_findings
    return items+findings(data)+decision_findings(data)+extra+rfp_findings(data)

def new_solution(name,mode,brief,discount=0):
    from .requirements import capture_explicit
    from .defaults import initial
    from .topology import wire,arrange
    from .planning_defaults import apply as planning_defaults
    return validate(planning_defaults(arrange(wire(capture_explicit(initial({'name':name,'brief':brief,'mode':mode,'region':'Mumbai','term':36,'discount':discount,'answers':{'workload':brief[:1000]} if brief.strip() else {},'facts':{},'evidence':{},'pricebook':PRICEBOOK}),brief)))))

def mermaid(data):
    ids={n['id']:'n'+str(i) for i,n in enumerate(data['nodes'])}
    escape=lambda s:s.replace('&','&amp;').replace('"','&quot;').replace('<','&lt;').replace('>','&gt;').replace('\n',' ')
    lines=['flowchart LR']
    for zone in ('Edge','Primary','Recovery'):
        ns=[n for n in data['nodes'] if n['zone']==zone]
        if ns:
            lines.append('  subgraph '+zone+'["'+zone+' · '+escape(data['region'] if zone=='Primary' else data.get('recovery_region') or 'Location to confirm')+'"]')
            from .design_contract import security_zone,ZONES
            for segment in ZONES:
                members=[n for n in ns if security_zone(n)==segment]
                if not members:continue
                lines.append('    subgraph '+zone+'_'+segment+'["'+segment.replace('_',' ').title()+'"]')
                lines.extend('      '+ids[n['id']]+'["'+escape(n['label'])+' ('+n.get('placement',data['mode'])+') × '+str(n['quantity'])+'"]' for n in members)
                lines.append('    end')
            lines.append('  end')
    for e in data['edges']:lines.append('  '+ids[e['source']]+(' -.->|"' if e.get('kind') in ('replication','backup') else ' -->|"')+escape(e['label'])+'"| '+ids[e['target']])
    return '\n'.join(lines)
