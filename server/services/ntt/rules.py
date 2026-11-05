"""Versioned, bounded rule contracts. No rule executes user-authored code."""
from copy import deepcopy
import json
import math
import re
from pathlib import Path
from .catalog import BY_ID

from .rule_applicability import applicability_fact_schema,APPLICATION_ENGINES

EVALUATOR_VERSION='ntt-rules-2.4'
SEED=json.loads(Path(__file__).with_name('rules_seed.json').read_text())
SCOPES=('all','shared','dedicated','hybrid','gpu','database','dr','backup','protection','immutable','licenses','managed','oracle','sap','openshift','openshift_virtualization','messaging','analytics')
ENGINEERING={'replication','backup_capacity','restore','host_resilience','retained_backup'}
KINDS=('retained_backup','evidence','required','minimum','maximum','requires_sku','replication','backup_capacity','restore','host_resilience','managed_coverage','units','priced','discount')
FACTS={
 'container_sizing_mode':('Container sizing: existing_vms or new_pods','text'),
 'application_inventory_complete':('Application inventory confirmed complete','boolean'),
 'application_engines':('Applications and data services','string_list'),
 'platform_version':('Target platform version','text'),
 'backup_version':('Backup product version','text'),
 'fulls_retained':('Full backups retained per copy','number'),
 'incrementals_retained':('Incremental backups retained per copy','number'),
 'daily_change_pct':('Daily changed data (%)','number'),
 'vm_count':('Requested virtual machines','number'),
 'block_tb':('Requested usable block storage (TB)','number'),
 'object_tb':('Requested object storage (TB)','number'),
 'rpo_minutes':('Recovery point objective (minutes)','number'),
 'availability_percent':('Availability target (%)','number'),
 'peak_multiplier':('Peak traffic multiplier','number'),
 'annual_current_cost_inr':('Current annual operating cost (INR)','number'),
 'cost_reduction_percent':('Target cost reduction (%)','number'),
 'replication_gb':('Busy-window replication payload (GB)','number'),
 'replication_seconds':('Available replication window (seconds)','number'),
 'link_fraction':('Usable replication link fraction (0–1)','number'),
 'link_gbps':('Allocated replication bandwidth (Gb/s)','number'),
 'protected_tb':('Protected source data (TB)','number'),
 'daily_change_tb':('Daily unique changed data (TB)','number'),
 'retention_days':('Retention per copy (days)','number'),
 'backup_copies':('Independent backup copies','number'),
 'reduction_ratio':('Evidence-backed reduction ratio; use 1 without evidence','number'),
 'repository_tb':('Provisioned backup repository total (TB)','number'),
 'restore_gb':('Concurrent restore data (GB)','number'),
 'planned_restore_mbps':('Planned end-to-end restore throughput (MB/s; unmeasured)','number'),
 'restore_mbps':('Measured end-to-end restore throughput (MB/s)','number'),
 'rto_minutes':('Recovery time objective (minutes)','number'),
 'restart_minutes':('Detection, restart and validation time (minutes)','number'),
 'required_vcpu':('Peak workload demand (vCPU)','number'),
 'required_ram_gb':('Committed guest memory (GB)','number'),
 'failed_hosts':('Hosts unavailable under failure / maintenance','number'),
 'cpu_ratio':('Approved vCPU per physical core','number'),
 'overhead_fraction':('Host resources reserved for platform (0–1)','number'),
 'management_model':('Operating model: managed or customer','text'),
 'management_tier':('Operations coverage: business-hours or 24x7','text'),
 'management_exclusions':('Customer-operated instance IDs and reason','text'),
 'quote_validity_days':('Requested quote validity (days)','number'),
}
FACT_SCHEMA={key:{'label':spec[0],'type':spec[1]} for key,spec in FACTS.items()}
FACT_SCHEMA.update(applicability_fact_schema())
FACT_SCHEMA['container_sizing_mode']['values']=['existing_vms','new_pods']
FACT_SCHEMA['quote_validity_days'].update(minimum=1,maximum=365,integer=True)
from .rule_extensions import declarations as _rule_declarations
for _key,_spec in _rule_declarations()['FACT_SCHEMA'].items():
    if _key in FACT_SCHEMA and FACT_SCHEMA[_key]['type'] != _spec['type']:
        raise RuntimeError('Conflicting sizing input type: '+_key)
    FACT_SCHEMA[_key]={**FACT_SCHEMA.get(_key,{}),**_spec}
FACTS.update({key:(spec['label'],spec['type']) for key,spec in FACT_SCHEMA.items()})


def validate_facts(raw):
    if not isinstance(raw,dict) or set(raw)-FACTS.keys():raise ValueError('Unknown sizing input.')
    clean={}
    for key,value in raw.items():
        if FACTS[key][1]=='number':
            if type(value) not in (int,float) or not math.isfinite(value) or not FACT_SCHEMA[key].get('minimum',0)<=value<=1e12:raise ValueError('Sizing inputs must be finite numbers within the declared range.')
        elif FACTS[key][1]=='boolean':
            if type(value) is not bool:raise ValueError('Choose true or false for the confirmation.')
        elif FACTS[key][1]=='string_list':
            choices=FACT_SCHEMA[key].get('values')
            if not isinstance(value,list) or len(value)>500 or any(not isinstance(v,str) or not v.strip() or len(v)>200 or any(ord(c)<32 for c in v) or choices is not None and v not in choices for v in value) or len(value)!=len(set(value)):raise ValueError('Choose valid values without duplicates.')
            value=list(value) if FACT_SCHEMA[key].get('ordered') else sorted(value)
        elif not isinstance(value,str) or len(value)>1000:raise ValueError('Invalid sizing evidence.')
        if FACTS[key][1]=='text' and FACT_SCHEMA[key].get('values') and value not in FACT_SCHEMA[key]['values']:raise ValueError('Choose a supported value for '+key+'.')
        if FACTS[key][1]=='number' and not FACT_SCHEMA[key].get('minimum',0)<=value<=FACT_SCHEMA[key].get('maximum',1e9):raise ValueError('Sizing input is outside the supported range.')
        if FACTS[key][1]=='number' and FACT_SCHEMA[key].get('integer') and type(value) is not int:raise ValueError('Choose a whole number for '+key+'.')
        if key=='management_model' and value not in ('managed','customer'):raise ValueError('Choose managed or customer for the operating model.')
        if key=='management_tier' and value not in ('24x7','business-hours'):raise ValueError('Choose 24x7 or business-hours support.')
        clean[key]=value
    return clean


def validate_rule(raw):
    keys={'id','name','category','scope','kind','field','threshold','sku','severity','enabled','question','rationale','source','basis'}
    if not isinstance(raw,dict) or set(raw)-{'definition','owner','review_due','review_note','parameter_values','condition','execution_parameters','reference_records','gate_stage'}!=keys:raise ValueError('Invalid rule contract.')
    r=deepcopy(raw)
    if not isinstance(r['id'],str) or not re.fullmatch(r'[A-Z][A-Z0-9-]{1,39}',r['id']):raise ValueError('Use a stable uppercase rule ID.')
    for k in ('name','category','field','sku','question','rationale','source','basis'):
        if not isinstance(r[k],str) or len(r[k])>2000:raise ValueError('Invalid rule text.')
    if not all(r[k].strip() for k in ('name','question','rationale','source','basis')):raise ValueError('A rule needs a name, question, rationale and source.')
    if r['scope'] not in (*SCOPES,'vmware') or r['kind'] not in KINDS or r['severity'] not in ('blocking','warning','info') or type(r['enabled']) is not bool:raise ValueError('Unsupported rule configuration.')
    if type(r['threshold']) not in (int,float) or not math.isfinite(r['threshold']) or not 0<=r['threshold']<=1e9:raise ValueError('Invalid rule threshold.')
    if r['kind'] in ('minimum','maximum') and (r['field'] not in FACTS or FACTS[r['field']][1]!='number'):raise ValueError('Choose a numeric sizing input.')
    from .domain import REQUIREMENTS
    if r['kind']=='required' and r['field'] not in FACTS and r['field'] not in {x[0] for x in REQUIREMENTS}:raise ValueError('Choose a known requirement or sizing input.')
    if r['kind']=='requires_sku' and r['sku'] not in BY_ID:raise ValueError('Choose a catalog SKU.')
    if r['kind']=='discount' and (r['id']!='F01' or not r['enabled'] or r['threshold']>50):raise ValueError('The Finance routing rule must stay active with a 0–50% limit.')
    if r['id']=='F01' and (r['kind']!='discount' or r['scope']!='all'):raise ValueError('Finance routing cannot change rule type.')
    if r['id']=='F01' and (r.get('condition') is not None or r.get('gate_stage','review')!='review'):raise ValueError('Finance routing cannot be narrowed or deferred.')
    for k in ('owner','review_due','review_note'):
        if k in r and (not isinstance(r[k],str) or len(r[k])>1000):raise ValueError('Invalid rule ownership or review details.')
    if r.get('review_due'):
        from datetime import date
        try:date.fromisoformat(r['review_due'])
        except ValueError:raise ValueError('Choose a valid review date.')
    if 'definition' in r:
        from .builder import BASELINE
        expected=set(BASELINE['rules'][0])
        if not isinstance(r['definition'],dict) or set(r['definition'])!=expected or r['definition']['id']!=r['id']:raise ValueError('Invalid imported rule definition.')
        if any(not isinstance(r['definition'][k],str) for k in ('id','name','category','rule_type','severity','source_type','when','then')) or any(not isinstance(r['definition'][k],list) or any(not isinstance(v,str) for v in r['definition'][k]) for k in ('bom_impact','ask_if_missing','params')):raise ValueError('Invalid imported rule text or references.')
        if r['definition']['verify_before_production'] is not None and not isinstance(r['definition']['verify_before_production'],str):raise ValueError('Invalid production verification requirement.')
        if len(json.dumps(r['definition']))>20000:raise ValueError('Rule definition is too long.')
        params=r.get('parameter_values',{})
        allowed={p['key'] for p in BASELINE['parameters']}
        if not isinstance(params,dict) or set(params)-allowed or len(json.dumps(params))>10000:raise ValueError('Invalid rule parameters.')
        def valid_parameter(value):
            return value is None or type(value) in (int,float) and math.isfinite(value) and abs(value)<=1e9 or isinstance(value,dict) and len(value)<=20 and all(isinstance(k,str) and valid_parameter(v) for k,v in value.items())
        if any(not valid_parameter(v) for v in params.values()):raise ValueError('Parameter defaults must be finite numbers, numeric scenarios or unset.')
    if r.get('condition') is not None:
        from .rule_applicability import validate_condition
        r['condition']=validate_condition(r['condition'])
    if 'execution_parameters' in r:
        if not r.get('definition') and r['execution_parameters']:raise ValueError('Execution parameters require a registered imported calculator.')
        from .rule_parameters import validate
        r['execution_parameters']=validate(r['id'],r['execution_parameters'])
    if 'reference_records' in r:
        from .rule_references import validate
        r['reference_records']=validate(r['reference_records'])
    if 'gate_stage' in r and r['gate_stage'] not in ('design','review','release'):raise ValueError('Choose design, review or release as the gate stage.')
    return r


def applicable(rule,solution):
    ids={n['sku'] for n in solution['nodes']};scope=rule['scope']
    from .builder import TEMPLATES
    families={TEMPLATES.get(n.get('template_sku'),{}).get('family') for n in solution['nodes']}
    dpc=solution.get('management',{}).get('profile')=='ntt_dpc'
    if dpc:
        families.update(BY_ID.get(n['sku'],{}).get('family') for n in solution['nodes'])
        # MediaAgent/DDB is a Commvault topology, not a Rubrik architecture requirement.
        if rule['id']=='BKP-008' and 'dpc-rubrik' in ids and not any('BKP-CV' in sku or sku=='backup' for sku in ids):return False
        if scope in ('dr','protection') and solution.get('recovery_region') and any(n['zone']=='Recovery' for n in solution['nodes']):return rule['enabled']
    template_scopes={'backup':{'backup'},'dr':{'dr'},'database':{'database'},'licenses':{'licence','openshift_licence'},'managed':{'managed_service'},'gpu':{'compute_gpu'},'protection':{'backup','dr'}}
    if rule['enabled'] and families & template_scopes.get(scope,set()):return True
    text=json.dumps({'brief':solution.get('brief'),'answers':solution['answers'],'nodes':solution['nodes']}).lower()
    technologies={'oracle':['oracle','ntt-dh-ora'],'sap':['sap','hana'],'openshift':['openshift','ntt-ocp'],'openshift_virtualization':['openshift_virtualization','openshift virtualization','ntt-ocv'],'messaging':['kafka','rabbitmq','redis'],'analytics':['analytics','gpu','llm','ntt-ai']}
    if scope in technologies:return rule['enabled'] and any(t in text for t in technologies[scope])
    if rule['kind']=='host_resilience' and not ids&{'host','host-xl'} and not any(
        entry.get('role')=='worker' for entry in solution.get('management',{}).get('nodes',{}).values()):return False
    return rule['enabled'] and (scope=='all' or scope==solution['mode'] or
        solution['mode']=='hybrid' and scope in ('shared','dedicated') and any(n.get('placement',BY_ID.get(n['sku'],{}).get('tenancy'))==scope for n in solution['nodes']) or
        scope=='gpu' and bool(ids&{'gpu','gpu-cluster'}) or
        scope=='database' and bool(ids&{'db','sql'}) or scope=='dr' and 'dr' in ids or
        scope=='backup' and 'backup' in ids or scope=='immutable' and 'immutable' in ids or
        scope=='protection' and bool(ids&{'backup','dr'}) or
        scope=='licenses' and any(BY_ID.get(x,{}).get('category')=='Licenses' for x in ids) or
        scope=='managed' and solution.get('facts',{}).get('management_model')=='managed')


def _evaluate_legacy(solution,rules=None):
    facts=solution.get('facts',{});answers=solution['answers'];nodes=solution['nodes'];evidence=solution.get('evidence',{})
    results=[]
    for rule in rules if rules is not None else SEED:
        from .targets import executable_rule
        if not executable_rule(rule):continue
        r={**rule,'status':'unknown','finding':'Evidence is required before this rule can be validated.','calculation':None,'missing':[]}
        kind=rule['kind']
        def needs(*fields):
            r['missing']=[k for k in fields if k not in facts]
            return not r['missing']
        def result(ok,msg,calculation=None):r.update(status='satisfied' if ok else 'violated',finding=msg,calculation=calculation)
        if kind=='evidence':
            review=evidence.get(rule['id'])
            from .rule_evidence import inspect
            if inspect(review,rule,solution)['status']=='current':
                r.update(status=review['status'],finding=review['note'],evidence=review)
        elif kind=='retained_backup' and needs('protected_tb','fulls_retained','daily_change_pct','incrementals_retained','backup_copies','reduction_ratio','repository_tb'):
            full,count,change,increments,copies,reduction,available=(facts[k] for k in ('protected_tb','fulls_retained','daily_change_pct','incrementals_retained','backup_copies','reduction_ratio','repository_tb'))
            if count<1 or count%1 or increments%1 or copies<1 or copies%1 or reduction<1 or change>100:result(False,'Fulls and copies must be positive integers; increments whole; change 0–100%; reduction at least 1.')
            else:
                need=(full*count+full*change/100*increments)*copies/reduction
                result(available>=need,f'Retained fulls plus incremental changes require {need:.3f} TB across {copies:g} equal-policy copies. Validate full schedules, exclusions and compression evidence.',{'formula':'(full TB × fulls retained + full TB × daily change % ÷ 100 × increments retained) × copies ÷ reduction ratio','required':round(need,3),'available':available,'unit':'TB'})
                if reduction>1:
                    measurement=evidence.get(rule['id'],{})
                    measured=(measurement.get('rule_signature')==signature(rule)
                              and measurement.get('status')=='satisfied' and bool(measurement.get('actor'))
                              and measurement.get('role') in ('architect','delivery')
                              and isinstance(measurement.get('measurement_source'),str)
                              and len(measurement['measurement_source'].strip())>=10
                              and measurement.get('measured_reduction_ratio')==reduction)
                    if not measured:r.update(status='unknown',finding=r['finding']+' Use reduction ratio 1 until an authenticated technical review records the matching measured ratio and its source.')
        elif kind=='required':
            field=rule['field'];value=facts.get(field,answers.get(field))
            if value is not None and str(value).strip():result(True,'Requirement recorded; technical suitability remains subject to review.')
            else:r['missing']=[field]
        elif kind in ('minimum','maximum'):
            if needs(rule['field']):
                v=facts[rule['field']];ok=v>=rule['threshold'] if kind=='minimum' else v<=rule['threshold']
                result(ok,f"{FACTS[rule['field']][0]}: {v}; required {'at least' if kind=='minimum' else 'at most'} {rule['threshold']}.")
        elif kind=='requires_sku':
            aliases={'backup':'dpc-rubrik','firewall':'dpc-palo','lb':'dpc-f5','internet':'dpc-internet'} if solution.get('management',{}).get('profile')=='ntt_dpc' else {}
            expected=aliases.get(rule['sku'],rule['sku'])
            result(any(n['sku']==expected for n in nodes),'Required catalog dependency: '+BY_ID[expected]['name'])
        elif kind=='replication' and needs('replication_gb','replication_seconds','link_fraction','link_gbps'):
            p,t,u,available=(facts[k] for k in ('replication_gb','replication_seconds','link_fraction','link_gbps'))
            if t<=0 or not 0<u<=1:result(False,'Transfer window must be positive and usable fraction must be in (0,1].')
            else:
                need=p*8/t/u
                result(available>=need,f'Required {need:.3f} Gb/s; allocated {available:g} Gb/s. Check seeding and catch-up separately.',{'formula':'payload GB × 8 ÷ seconds ÷ usable fraction','required':round(need,6),'available':available,'unit':'Gb/s'})
        elif kind=='backup_capacity' and needs('protected_tb','daily_change_tb','retention_days','backup_copies','reduction_ratio','repository_tb'):
            source,delta,days,copies,ratio,available=(facts[k] for k in ('protected_tb','daily_change_tb','retention_days','backup_copies','reduction_ratio','repository_tb'))
            if ratio<1 or days<1 or copies<1 or days%1 or copies%1:result(False,'Retention and copies must be positive whole numbers; reduction ratio must be at least 1.')
            else:
                need=(source+delta*max(days-1,0))*copies/ratio
                result(available>=need,f'Indicative incremental-forever repository {need:.2f} TB for {int(copies)} equal-policy copies. Excludes periodic fulls, metadata and legal holds; validate product policy.',{'formula':'(source + daily unique change × (retention days − 1)) × copies ÷ measured reduction','required':round(need,3),'available':available,'unit':'TB'})
                if ratio>1:r.update(status='unknown',finding=r['finding']+' Use ratio 1 until a product-specific, evidence-backed reduction adapter is configured.')
        elif kind=='restore' and needs('restore_gb','restore_mbps','rto_minutes','restart_minutes'):
            gb,mbps,rto,restart=(facts[k] for k in ('restore_gb','restore_mbps','rto_minutes','restart_minutes'))
            if mbps<=0 or rto<=0:result(False,'Restore throughput and RTO must be positive.')
            else:
                minutes=gb*1000/mbps/60+restart
                result(minutes<=rto,f'Estimated restore and restart {minutes:.1f} minutes against {rto:g}-minute RTO. Requires representative throughput evidence.',{'formula':'GB × 1000 ÷ MB/s ÷ 60 + restart minutes','required':round(minutes,2),'available':rto,'unit':'minutes'})
        elif kind=='host_resilience' and needs('required_vcpu','required_ram_gb','failed_hosts','cpu_ratio','overhead_fraction'):
            lost=facts['failed_hosts'];ratio=facts['cpu_ratio'];overhead=facts['overhead_fraction']
            if lost%1 or not 0<=overhead<1 or ratio<=0:result(False,'Host losses must be whole numbers, CPU ratio positive and overhead in [0,1).')
            else:
                management=solution.get('management',{})
                profiles=management.get('nodes',{}) if management.get('version')==4 else {}
                hosts=[];missing=[]
                for node in nodes:
                    if node['zone']!='Primary':continue
                    entry=profiles.get(node['id'],{})
                    if entry.get('role')=='worker':
                        profile=entry.get('host_profile',{})
                        physical=profile.get('physical_cores');memory=profile.get('allocatable_memory_gib')
                        if any(type(value) not in (int,float) or not math.isfinite(value) or value<=0 for value in (physical,memory)):
                            missing.append(node['id']);continue
                        allocatable=profile.get('allocatable_vcpu')
                        if allocatable is not None and (type(allocatable) not in (int,float) or not math.isfinite(allocatable) or allocatable<=0):
                            missing.append(node['id']);continue
                        host={'cpu':allocatable if allocatable is not None else physical*ratio*(1-overhead),'memory':memory,'reserved':True,
                              'net_cpu':allocatable is not None}
                    elif node['sku'] in ('host','host-xl'):
                        legacy=BY_ID[node['sku']]
                        host={'cpu':legacy['cpu']*ratio*(1-overhead),'memory':legacy['memory']*(1-overhead),'reserved':False}
                    else:continue
                    hosts.extend([host]*node['quantity'])
                if missing:
                    r.update(status='unknown',missing=['host_profile:'+ident for ident in missing],finding='Confirm physical cores and allocatable RAM for every worker host before resilience can be calculated.')
                else:
                    cpu=sum(sorted((h['cpu'] for h in hosts),reverse=True)[int(lost):])
                    ram=sum(sorted((h['memory'] for h in hosts),reverse=True)[int(lost):])
                    suffix=' Allocatable host RAM already includes the OpenShift reserve; it is not reserved twice.' if any(h['reserved'] for h in hosts) else ''
                    if any(h.get('net_cpu') for h in hosts):suffix+=' Explicit allocatable vCPU already includes overcommit and platform overhead; neither is applied again.'
                    result(bool(hosts) and len(hosts)>lost and cpu>=facts['required_vcpu'] and ram>=facts['required_ram_gb'],f'Surviving capacity: {cpu:g} vCPU and {ram:g} GiB RAM after {int(lost)} host losses.'+suffix+' Individual VM placement still requires review.',{'surviving_vcpu':cpu,'surviving_ram_gib':ram,'failed_hosts':int(lost),'cpu_overhead_fraction':overhead})
        elif kind=='managed_coverage':
            from .catalog import is_vm
            dpc=solution.get('management',{}).get('profile')=='ntt_dpc'
            def managed_compute(n):return is_vm(n['sku']) or not dpc and n['sku'] in ('host','host-xl','gpu','gpu-cluster')
            count=sum(n['quantity'] for n in nodes if managed_compute(n))
            tier=facts.get('management_tier');sku='managed-24' if tier=='24x7' else 'managed'
            included=sum(n['quantity'] for n in nodes if n['sku']==sku)
            def placement(n):return n.get('placement',solution['mode'] if solution['mode']!='hybrid' else BY_ID.get(n['sku'],{}).get('tenancy','shared'))
            covered=all(sum(n['quantity'] for n in nodes if n['sku']==sku and n['zone']==zone and placement(n)==location)>=sum(n['quantity'] for n in nodes if n['zone']==zone and placement(n)==location and managed_compute(n)) for zone in ('Primary','Recovery','Edge') for location in ('shared','dedicated'))
            if dpc:
                physical_zones={n['zone'] for n in nodes if solution['management']['nodes'].get(n['id'],{}).get('role') in ('worker','management_host')}
                covered=covered and all(any(n['sku']=='dpc-operations' and n['zone']==zone for n in nodes) for zone in physical_zones)
            if tier not in ('24x7','business-hours'):r['missing']=['management_tier']
            else:result(covered,f'{included} managed instances cover {count} compute instances at {tier}; quantities must cover each deployment zone and placement. Explicitly review exclusions; database/firewall operations are bundled in their own services.')
        elif kind=='units':result(all(type(n['quantity']) is int and n['quantity']>0 for n in nodes),'Quantities use whole purchasable catalog units.')
        elif kind=='priced':
            from .domain import price
            result(price(solution)['complete'],'Every component must have an approved price and floor; supplied templates are unpriced.')
        elif kind=='discount':
            from .domain import price
            p=price(solution);required=solution['discount']>rule['threshold'] or any(x['below_floor'] for x in p['lines'])
            result(not required,'Finance approval required for this revision.' if required else 'Within delegated discount and unit floors.')
        results.append(r)
    return results


def evaluate(solution,rules=None,*,as_of=None,release_context=None):
    """Technical outcomes, policy assurance and release gates remain independent."""
    from datetime import date
    from .targets import executable_rule
    from .rule_applicability import assess
    from . import rule_automation,rule_evidence,rule_references
    from .rule_context import Context
    today=as_of or date.today()
    if isinstance(today,str):today=date.fromisoformat(today)
    results=[];context=Context(solution);fallback_hash=rule_evidence.input_hash(solution)
    for rule in rules if rules is not None else SEED:
        if not executable_rule(rule):continue
        applicability=assess(rule,solution,context=context)
        metadata=rule_automation.describe(rule) if rule.get('definition') else {
            'mode':'manual' if rule['kind']=='evidence' else 'deterministic',
            'adapter':rule['kind'],'version':EVALUATOR_VERSION,'supported':rule['kind']!='evidence'}
        r={**deepcopy(rule),'status':'unknown','finding':applicability['reason'],
           'calculation':None,'missing':applicability['missing'],
           'applicability':applicability,'automation':metadata}
        applicable_now=applicability['status']=='applicable'
        if applicability['status']=='not_applicable':r['status']='not_applicable'
        elif applicable_now:
            calculated=rule_automation.evaluate(rule,solution)
            if calculated is None:calculated=_evaluate_legacy(solution,[rule])[0]
            r.update(calculated)
        issues=[]
        if rule.get('definition') and applicability['status']!='not_applicable':
            if not rule.get('owner','').strip():issues.append({'kind':'policy','status':'missing','reason':'Assign a named policy owner.'})
            try:due=date.fromisoformat(rule.get('review_due',''))
            except (TypeError,ValueError):due=None
            if due is None or due<today:issues.append({'kind':'policy','status':'expired' if due else 'missing','reason':'Publish a current policy review date.'})
            if rule['definition'].get('verify_before_production') and not rule.get('review_note','').strip():
                issues.append({'kind':'policy','status':'missing','reason':'Record the contract-backed policy sign-off.'})
        review=solution.get('evidence',{}).get(rule['id'])
        input_digest=rule_evidence.input_hash(solution,r) if r.get('trace',{}).get('inputs_complete') is True else fallback_hash
        evidence_state=rule_evidence.inspect(review,rule,solution,r,as_of=today,input_digest=input_digest)
        assurance={'status':'not_required','issues':issues}
        mode=r['automation']['mode']
        residual_review=bool(r.get('review_ready'))
        evidence_required=rule['kind'] in ENGINEERING or mode in ('manual','reference','customer_confirmation') or residual_review
        # A published reference is reusable only inside its declared product/version scope.
        reference=rule_references.match(rule,solution,as_of=today) if applicable_now and mode=='reference' and not issues else None
        if reference:
            r.update(status='satisfied',finding='Covered by published reference '+reference['id']+'.',missing=[])
            assurance['reference']=reference
        elif applicable_now and evidence_required:
            assurance['evidence']=evidence_state
            if evidence_state['status']=='current':
                r['evidence']=deepcopy(review)
                if residual_review:
                    reviewed=review.get('reviewed_obligations',[])
                    if reviewed!=r['reviewable_missing']:
                        issues.append({'kind':'evidence','status':'stale','reason':'The review does not cover the remaining obligations.'})
                    else:
                        assurance['reviewed_obligations']=reviewed
                if review['status']=='violated':
                    issues.append({'kind':'evidence','status':'rejected','reason':review['note']})
                    if mode in ('manual','reference','customer_confirmation'):r.update(status='violated',finding=review['note'],missing=[])
                elif mode in ('manual','reference','customer_confirmation') and not r['automation'].get('definition_drift'):
                    r.update(status=review['status'],finding=review['note'],missing=[])
            else:issues.append({'kind':'evidence',**evidence_state})
        if applicability['status']=='not_applicable':assurance['status']='not_required'
        elif issues:assurance['status']=next((v for v in ('rejected','expired','stale','missing') if any(i['status']==v for i in issues)),'missing')
        else:assurance['status']='current' if evidence_required or rule.get('definition') else 'not_required'
        r['assurance']=assurance
        r['missing']=list(dict.fromkeys(k[6:] if k.startswith('facts.') and k[6:] in FACTS else k for k in r['missing']))
        # Neither a missing policy owner nor an accepted risk hides a failed calculation.
        r['gate_status']=r['status']
        if residual_review and assurance.get('reviewed_obligations'):
            r['gate_status']='satisfied' if review['status']=='satisfied' else 'violated'
        if r['gate_status']=='satisfied' and issues:r['gate_status']='violated' if any(i['status']=='rejected' for i in issues) else 'unknown'
        r['evaluation']={'version':EVALUATOR_VERSION,'as_of':today.isoformat(),'input_hash':input_digest}
        from .proposal_policy import disposition
        condition = disposition(r, solution)
        if condition:
            r['disposition'] = condition
        results.append(r)
    from .rule_lifecycle import finalize
    return finalize(results,solution,release_context=release_context)


def signature(rule):
    import hashlib
    return hashlib.sha256(json.dumps(rule,sort_keys=True).encode()).hexdigest()


def blockers(results):
    return [r for r in results if r['enabled'] and r['severity']=='blocking' and not r.get('disposition') and r.get('gate_status',r['status']) in ('unknown','violated')]
