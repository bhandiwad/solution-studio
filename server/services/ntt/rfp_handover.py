"""Convert a reviewed source assessment into a bounded, server-built design draft."""
from copy import deepcopy
from . import rfp_analysis


def snapshot(row):
    report=rfp_analysis.assess(row['document'],row['results'],row['decisions'])
    meta=report['metadata']
    value=lambda key,default='':meta.get(key,{}).get('value',default)
    customer=value('customer',row['document']['filename'])
    country=value('country')
    onsite=value('delivery_model')!='provider_cloud'
    primary=value('primary_site') or ('Customer DC'+(' · '+country if country else ''))
    recovery=value('recovery_site') or ('Customer DR'+(' · '+country if country else ''))
    return {'id':str(row['id']),'revision':row['revision'],'sha256':row['document']['sha256'],
            'filename':row['document']['filename'],'customer':customer,'project_type':value('project_type','private_cloud'),
            'delivery_model':value('delivery_model','unspecified'),'metadata':meta,'locations':[primary,recovery] if onsite else [],
            'requirements':[{key:c[key] for key in ('id','title','area','mandatory','tag','source_id','location','owner','status','decision','origin') if key in c} for c in report['clauses']],
            'passages':{c['source_id']:c['quote'] for c in report['clauses']},'conflicts':report['conflicts'],'extraction_issues':row['document']['issues'],
            'complete':report['complete'],'analysis_version':report['version'],'recommendation':report['recommendation']}


def build(row):
    from .domain import new_solution
    from .design import compile_solution
    rfp=snapshot(row)
    if not rfp['complete']:
        raise ValueError('Complete all readable document sections before creating a solution. Scanned pages require a searchable source.')
    meta=rfp['metadata'];clauses=[{**c,'quote':rfp['passages'][c['source_id']]} for c in rfp['requirements']]
    customer=rfp['customer']
    name=(customer+' · '+('Migration' if rfp['project_type']=='migration' else 'Private cloud'))[:160]
    solution=new_solution(name,'dedicated','RFP-led solution. Confirm workload sizing, site allocation and target acceptance against the attached source clauses.')
    # No source estate size or deployment target is inferred from a site count.
    solution['rfp']=rfp
    solution['platform']='openshift_virtualization'
    solution['management']={'profile':'ntt_dpc'}
    if rfp['locations']:
        solution['region']=rfp['locations'][0]
        solution['recovery_region']=''
    term=int(meta.get('term_months',{}).get('value','36'))
    if term in (12,24,36,60):solution['term']=term
    tags={r['tag'] for r in clauses}
    count=int(meta.get('vm_count',{}).get('value','0'))
    # Totals spanning primary and DR cannot be allocated entirely to primary.
    node={'id':'rfp-workloads','sku':'custom','label':f'{count} VMs · site allocation required' if count else 'Workloads · inventory required',
          'quantity':count or 1,'zone':'Primary','placement':'dedicated','architecture_role':'app','requirement_kind':'vm_capacity',
          'position':{'x':0,'y':0},'note':'Unallocated RFP estate; this placeholder is not a sized primary deployment. Import RVTools or specify VM sizes, site allocation and exclusions.'}
    solution['nodes']=[node];solution['edges']=[];solution['facts'].pop('vm_count',None)
    solution['answers']['workload']=f'{count} VMs across the source scope; primary/DR allocation and sizing pending.' if count else 'Migration estate described in RFP; host and VM inventory not supplied.'
    solution['answers']['locations']='; '.join(rfp['locations']) or 'Provider location requires customer confirmation.'
    keys={'backup':'backup_scope','dr':'dr_scope','licenses':'licenses','residency':'compliance','managed_services':'management','sla':'availability'}
    for tag,key in keys.items():
        relevant=[r for r in clauses if r['tag']==tag]
        if relevant:solution['answers'][key]='; '.join(dict.fromkeys(r['title'] for r in relevant))[:320]
    # Keep customer-specific procurement absent from the catalog as explicit BoM requests.
    for tag,title in [('tape','Tape library & media'),('hardware_reuse','Existing hardware reuse & support'),('training','Training & knowledge transfer')]:
        if tag in tags:
            solution['nodes'].append({**node,'id':'rfp-'+tag,'label':title,'quantity':1,'architecture_role':'other','requirement_kind':'service',
                                      'note':next(r['quote'][:1000] for r in clauses if r['tag']==tag)})
    if 'dr' in tags and meta.get('recovery_site') and rfp['locations']:
        from .topology import sync_recovery
        solution['recovery_region']=rfp['locations'][1]
        solution['recovery_plan']={}
        solution=sync_recovery(solution)
    if rfp['project_type']=='migration':
        solution['migration']={'version':1,'intent':'migration','source_type':'vmware','settings':{'target':'ntt_dpc','residency':'customer_rfp' if rfp['locations'] else 'india'}}
    solution=compile_solution(solution)
    return solution


def findings(solution):
    source=solution.get('rfp')
    if not source:return []
    groups={}
    for clause in source['requirements']:
        if clause['status'] not in ('reviewed','risk_accepted'):
            groups.setdefault(clause['owner'],[]).append(clause)
    result=[{'key':'rfp-'+owner,'owner':owner,'level':'blocking',
             'message':f"RFP: {len(rows)} open {owner.replace('_',' ')} clauses. Review source requirements, evidence and amendments."} for owner,rows in groups.items()]
    if source.get('conflicts') or source.get('extraction_issues') or not source.get('complete'):
        result.append({'key':'rfp-source','owner':'sales','level':'blocking','message':'RFP source contains conflicting or unreadable requirements; obtain clarification before release.'})
    expected=source.get('metadata',{}).get('vm_count',{}).get('value')
    if expected and solution.get('workloads') and len(solution['workloads'])!=int(expected) and not any(c['tag']=='vms' and (c.get('decision') or {}).get('kind')=='amendment' for c in source['requirements']):
        result.append({'key':'rfp-estate-scope','owner':'architect','level':'blocking','message':f"RFP estate lists {expected} VMs; imported scope contains {len(solution['workloads'])}. Confirm the remaining estate or a customer scope amendment."})
    if source.get('locations') and (solution.get('region') not in source['locations'] or solution.get('recovery_region') and solution['recovery_region'] not in source['locations']):
        result.append({'key':'rfp-residency','owner':'architect','level':'blocking','message':'The design location differs from the RFP customer-site scope. Restore the source locations or obtain an amended RFP.'})
    if source.get('locations') and solution.get('platform') in ('aws','azure','gcp'):
        result.append({'key':'rfp-deployment-model','owner':'architect','level':'blocking','message':'Customer-site scope cannot use a hosted hyperscaler design without an amended deployment requirement.'})
    term=source.get('metadata',{}).get('term_months',{}).get('value')
    if term and int(term)!=solution['term'] and not any(c['area']=='Commercial' and (c.get('decision') or {}).get('kind')=='amendment' for c in source['requirements']):
        result.append({'key':'rfp-term','owner':'finance','level':'blocking','message':f"The RFP specifies {term} months; this design uses {solution['term']}. Confirm a customer amendment or restore the term."})
    return result


def assistant_context(solution, question):
    """Keep the full record in storage, but retrieve bounded clauses for design chat."""
    import re
    value=deepcopy(solution)
    rfp=value.get('rfp')
    if not rfp:return value
    words=set(re.findall(r'[a-z]{3,}',question.lower()))
    passages=rfp.pop('passages',{})
    rows=[{**c,'quote':passages.get(c['source_id'],c.get('quote',''))} for c in rfp['requirements']]
    priority={'vmware_target','residency','onsite','vms','block_storage','dr','sla','hardware_reuse'}
    ranked=sorted(rows,key=lambda c:-(len(words & set(re.findall(r'[a-z]{3,}',(c['title']+' '+c['quote']).lower())))*3+int(c['tag'] in priority)))
    rfp['requirements']=[{k:c[k] for k in ('id','title','tag','quote','location','status','owner')} for c in ranked[:24]]
    rfp['retrieval']={'selected':len(rfp['requirements']),'total':len(rows),'basis':'Current question and architecture constraints; full assessment remains in RFP Analyst.'}
    return value
