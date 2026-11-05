from .catalog import is_vm
"""Explicit planning defaults; these do not establish measured sizing or entitlement."""
import re
from .catalog import BY_ID

NO_DR=r'\b(?:no|without|exclude)\s+(?:any\s+)?(?:DR|disaster recovery)\b|\b(?:DR|disaster recovery)\s+(?:is\s+)?not\s+(?:needed|required)\b'

def no_dr(text):
    return bool(re.search(NO_DR,text,re.I))


def node(sku,quantity=1):
    return dict(id='initial-'+sku,sku=sku,label=BY_ID[sku]['name'],quantity=quantity,zone='Primary',placement='shared',position={'x':0,'y':0},note='')


def initial(solution):
    text=solution['brief']
    skus=['internet','firewall','lb']
    if re.search(r'\bVMs?\b|virtual machines?',text,re.I):skus+=['vm-m']
    if re.search(r'\bPostgreSQL\b|\bPostgres\b',text,re.I):skus+=['db']
    if re.search(r'\bstorage\b',text,re.I):skus+=['block']
    if re.search(r'\bbackup\b',text,re.I):skus+=['backup']
    solution['nodes']=[node(sku) for sku in skus];solution['edges']=[]
    for n in solution['nodes']:
        if n['sku']=='vm-m':n['quantity']=solution.get('facts',{}).get('vm_count',1);n['note']='Planning default: Medium VM, 4 vCPU / 16 GB RAM. Confirm or change in the architecture.'
        n['placement']='dedicated' if solution['mode']=='dedicated' else 'shared'
    return apply(solution)


def apply(solution):
    if solution.get('platform') in ('aws','azure','gcp'):return solution
    solution['platform']='openshift_containers' if solution.get('platform')=='openshift_containers' else 'openshift_virtualization'
    solution.setdefault('facts',{})['management_model']='managed'
    solution.setdefault('answers',{})['management']='NTT-managed infrastructure and OS; application operations and specialist services require scope validation.'
    solution['answers']['platform']='OpenShift Virtualization for VM workloads; OpenShift for containers.'
    for n in solution['nodes']:
        if n.get('platform') in ('unknown',):n['platform']='openshift_virtualization'
    if no_dr(solution['answers'].get('dr_scope','')) or (not solution['answers'].get('dr_scope') and no_dr(solution.get('brief',''))):
        solution['answers']['dr_scope']='No DR requested.'
        solution.pop('recovery_plan',None);solution.pop('recovery_region',None)
        for n in solution['nodes']:
            if n['sku']=='backup':
                n['zone']='Primary';n.pop('recovery_of',None)
        removed={n['id'] for n in solution['nodes'] if n['zone']=='Recovery' or n['sku']=='dr'}
        solution['nodes']=[n for n in solution['nodes'] if n['id'] not in removed]
        if 'workload_inputs' in solution:
            solution['workload_inputs']={k:v for k,v in solution['workload_inputs'].items() if k not in removed}
        solution['edges']=[e for e in solution['edges'] if e['source'] not in removed and e['target'] not in removed]
    for placement in ('shared','dedicated'):
        for zone in ('Primary','Recovery'):
            platform_nodes=solution.get('management',{}).get('nodes',{})
            compute=[n for n in solution['nodes'] if n['zone']==zone and n.get('placement',solution['mode'])==placement and not platform_nodes.get(n['id'],{}).get('generated') and (is_vm(n['sku']) or n['sku'] in ('host','host-xl','gpu','gpu-cluster'))]
            count=sum(n['quantity'] for n in compute)
            managed=[n for n in solution['nodes'] if n['sku'] in ('managed','managed-24') and n['zone']==zone and n.get('placement',solution['mode'])==placement]
            if count and not managed:
                item=node('managed-24',count);item.update(id='operations-'+zone+'-'+placement,zone=zone,placement=placement,note='NTT-managed 24×7 OS operations for listed compute. Application operations require separate scope.');solution['nodes'].append(item)
            elif managed:
                managed[0]['quantity']=max(1,count)
    return solution


def compilation_defaults(solution):
    """Reapply the declared NTT service policy without claiming entitlement."""
    if solution.get('platform')!='openshift_virtualization':return solution
    # Shared firewall tenants and load-balancer VIPs are not appliance counts.
    # HA is required, while the supporting deployment remains a separate check.
    solution.setdefault('facts',{})['ha_required']=True
    from .guest_os_policy import assess_guest_os
    records={record.get('node_id') or f'intake-{index+1}':record
             for index,record in enumerate(solution.get('workloads',[]))}
    metadata=solution.get('management',{}).get('nodes',{})
    guests=[n for n in solution['nodes'] if (is_vm(n['sku']) or n.get('requirement_kind')=='vm_capacity')
            and metadata.get(n['id'],{}).get('role') not in ('control_plane','infra')]
    rhel9=[]
    for guest in guests:
        record=records.get(guest['id']) or records.get(guest.get('recovery_of'),{})
        policy=assess_guest_os(record.get('guest_os'))
        if policy['family']=='rhel' and str(policy['version']).split('.')[0]=='9':rhel9.append(guest)
    if not rhel9:return solution
    facts=solution['facts'];answers=solution.setdefault('answers',{})
    facts.update(management_model='managed',management_tier='24x7',managed_service_hours='24x7')
    answers['management']='NTT-managed 24×7 infrastructure and guest OS, including RHEL 9 patching and monitoring. Application operations and specialist services remain separately scoped.'
    if len(rhel9)==len(guests) and not answers.get('licenses'):
        answers['licenses']='RHEL 9 guest subscriptions are required for every guest. Product must confirm subscription rights, commercial mapping and prices; managed operations do not grant entitlement.'
    removed=set()
    for zone,placement in sorted({(n['zone'],n.get('placement',solution['mode'])) for n in rhel9}):
        group=[n for n in guests if n['zone']==zone and n.get('placement',solution['mode'])==placement]
        count=sum(n['quantity'] for n in group)
        services=[n for n in solution['nodes'] if n['sku'] in ('managed','managed-24') and n['zone']==zone
                  and n.get('placement',solution['mode'])==placement]
        generated=[n for n in services if n['id'].startswith(('operations-','managed-rhel9-','initial-managed'))]
        explicit=[n for n in services if n not in generated]
        needed=max(0,count-sum(n['quantity'] for n in explicit))
        if needed:
            service=generated[0] if generated else node('managed-24',needed)
            if not generated:
                service['id']='managed-rhel9-'+zone.lower()+'-'+placement
                solution['nodes'].append(service)
            service.update(sku='managed-24',quantity=needed,zone=zone,placement=placement,
                           label=BY_ID['managed-24']['name'],
                           note='NTT-managed 24×7 guest OS operations; includes RHEL 9 patching and monitoring. Subscription rights, price and contractual SLA remain separate checks.')
            removed.update(n['id'] for n in generated[1:])
        else:removed.update(n['id'] for n in generated)
    if removed:
        solution['nodes']=[n for n in solution['nodes'] if n['id'] not in removed]
        if 'workload_inputs' in solution:
            solution['workload_inputs']={k:v for k,v in solution['workload_inputs'].items() if k not in removed}
        solution['edges']=[e for e in solution['edges'] if e['source'] not in removed and e['target'] not in removed]
    return solution
