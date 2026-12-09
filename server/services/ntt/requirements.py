from .catalog import is_vm
"""Keep explicit capacity and named-product requirements visible in draft inventory."""
import re
import uuid


def capture_explicit(solution,text):
    from .migration_journey import apply as capture_journey
    capture_journey(solution,text)
    from .defaults import no_dr
    if no_dr(text):solution.setdefault('answers',{})['dr_scope']='No DR requested.'
    cities=r'(Mumbai|Chennai|Bengaluru|Bangalore)'
    for field, purpose in (('region',r'primary'),('recovery_region',r'(?:DR|disaster recovery|recovery)')):
        if field=='recovery_region' and no_dr(text):continue
        match=re.search(r'\b'+cities+r'\s+(?:(?:as|for)\s+)?'+purpose+r'\b',text,re.I)
        if not match:
            match=re.search(r'\b'+purpose+r'(?:\s+site)?\s+(?:in|at)\s+'+cities+r'\b',text,re.I)
        if match:
            city=match[1].title()
            solution[field]='Bengaluru' if city=='Bangalore' else city

    storage=re.search(r'\b(\d+)\s*TB\s+(?:of\s+)?(?:block\s+)?storage\b',text,re.I)
    if storage:
        solution.setdefault('facts',{})['block_tb']=int(storage[1])
        for n in solution['nodes']:
            if n['sku']=='block' and n['zone']=='Primary':n['quantity']=int(storage[1])
    os_label=r'(?:Linux|Windows(?:\s+Server)?|RHEL|Ubuntu|Debian|CentOS|Rocky\s+Linux|AlmaLinux|Red\s+Hat(?:\s+Enterprise\s+Linux)?|SUSE(?:\s+Linux)?)'
    # Consume the OS and its version together so 'RHEL 9 VMs' cannot mean nine VMs.
    qualifier=r'(?:(?:application|app|production|non[- ]?production|database|web|test|development)\s+)?'
    pattern=r'\b(?:(?P<count>\d{1,5})\s+)?(?:'+os_label+r'(?:\s+(?:version\s+)?\d+(?:\.\d+){0,2}(?:\s+LTS)?)?\s+)?'+qualifier+r'(?:VMs?|virtual machines?)\b'
    counts=[m['count'] for m in re.finditer(pattern,text,re.I) if m['count']]
    if len(set(counts))==1 and 0<int(counts[0])<=10000:
        solution.setdefault('facts',{})['vm_count']=int(counts[0])
    # Explicit customer recovery objectives take precedence over planning defaults.
    for key in ('rpo','rto'):
        match=re.search(r'\b'+key+r'\s*(?:of|:|=|under|below|less than)?\s*(\d+(?:\.\d+)?)\s*(minutes?|mins?|hours?|hrs?|days?)\b',text,re.I)
        if match:
            minutes=float(match[1])*(1440 if match[2].lower().startswith('day') else 60 if match[2].lower().startswith(('hour','hr')) else 1)
            solution.setdefault('facts',{})[key+'_minutes']=minutes
            solution.setdefault('answers',{})[key]=f'{minutes:g} minutes requested; delivery must validate achievable recovery.'
    virtual_palo=bool(re.search(r'\bvirtual\s+(?:HA\s+)?Palo\s+Alto\b|\bPalo\s+Alto\s+(?:HA\s+)?virtual\b',text,re.I))
    bundled_virtual=virtual_palo and solution.get('mode')=='dedicated' and solution.get('platform')=='openshift_virtualization' and not re.search(r'\b(?:additional|extra|another|physical|hardware)\b',text,re.I)
    if not bundled_virtual and re.search(r'\bPalo\s+Alto\b',text,re.I) and not re.search(r'(?:no|not|without|exclude)\s+(?:\w+\s+){0,2}Palo\s+Alto',text,re.I):
        dedicated=bool(re.search(r'dedicated\s+(?:(?:physical|virtual)\s+)?Palo\s+Alto',text,re.I))
        physical=bool(re.search(r'\b(?:physical|hardware)\s+(?:(?:dedicated|HA)\s+)?Palo\s+Alto\b|\bPalo\s+Alto\s+(?:dedicated\s+)?(?:physical|hardware)\b',text,re.I))
        additional=bool(re.search(r'\b(?:additional|extra|another|new)\s+(?:(?:physical|virtual|dedicated)\s+)?Palo\s+Alto\b',text,re.I))
        ha=bool(re.search(r'\bHA\b|high availability',text,re.I)) and not re.search(r'\b(?:no|without)\s+(?:HA|high availability)\b',text,re.I)
        ensure_request(solution,'palo-alto-firewall',('Additional ' if additional else '')+'Palo Alto '+('dedicated ' if dedicated else '')+('physical ' if physical else '')+'firewall'+(' · HA pair' if ha else ''),1,'Named-vendor requirement. '+('One HA pair; both members and subscriptions need sizing. ' if ha else '')+'Model, appliance type, throughput, deployment scope and approved NTT price are pending. Generic firewall pricing does not cover this request.','firewall')
    result=reconcile_vm_count(solution)
    if result.get('platform')=='openshift_virtualization':
        from .defaults import apply
        result=apply(result)
    return result


def ensure_request(solution,key,label,quantity,note,kind):
    if kind=='firewall' and 'dedicated' in label.lower() and solution['mode']=='shared':solution['mode']='hybrid'
    placement='dedicated' if solution['mode']=='dedicated' or (kind=='firewall' and 'dedicated' in label.lower()) else 'shared'
    existing=next((n for n in solution['nodes'] if n['sku']=='custom' and (n['id']=='req-'+key or (kind=='vm_capacity' and n.get('requirement_kind')==kind))),None)
    if existing:
        existing.update(label=label,quantity=quantity,note=note,placement=placement)
        return
    ident='req-'+key
    if any(n['id']==ident for n in solution['nodes']):ident+='-'+uuid.uuid4().hex[:8]
    solution['nodes'].append({'id':ident,'sku':'custom','requirement_kind':kind,'label':label,'quantity':quantity,'zone':'Primary','placement':placement,'position':{'x':40,'y':800+len(solution['nodes'])*50},'note':note})


def reconcile_vm_count(solution):
    if solution.get('intake'):
        return solution
    requested=solution.get('facts',{}).get('vm_count')
    if type(requested) not in (int,float) or requested<=0 or requested%1:return solution
    allocated=sum(n['quantity'] for n in solution['nodes'] if is_vm(n['sku']) and n['zone']=='Primary')
    remainder=max(0,int(requested)-allocated)
    from .catalog import items_for
    default_sku=items_for(solution.get('pricebook')).get('vm-m',{})
    placement='dedicated' if solution['mode']=='dedicated' else 'shared'
    if remainder and solution.get('platform')=='openshift_virtualization' and default_sku.get('tenancy') in ('both',placement):
        from .defaults import node
        default=next((n for n in solution['nodes'] if n['sku']=='vm-m' and n['zone']=='Primary' and not n.get('software')),None)
        if default:default['quantity']+=remainder
        else:
            default=node('vm-m',remainder);default['placement']=placement;solution['nodes'].append(default)
        default['note']='Planning default: 4 vCPU / 16 GB RAM per VM. Confirm or change in the architecture.'
        remainder=0
    if remainder:
        ensure_request(solution,'vm-capacity','VMs · sizing pending',remainder,f'{int(requested)} VMs requested; {allocated} currently mapped to VM sizes; {remainder} awaiting CPU/RAM and storage sizing. Unpriced capacity, not an omitted requirement.','vm_capacity')
    else:
        removed={n['id'] for n in solution['nodes'] if n['sku']=='custom' and n.get('requirement_kind')=='vm_capacity'}
        solution['nodes']=[n for n in solution['nodes'] if n['id'] not in removed]
        solution['edges']=[e for e in solution['edges'] if e['source'] not in removed and e['target'] not in removed]
    return solution
