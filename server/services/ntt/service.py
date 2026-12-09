from copy import deepcopy
from datetime import datetime, timezone
import uuid
from services.platform import workspaces as w, versions
from .catalog import CUSTOMERS, catalog, PRICEBOOK
from . import rule_store
from .builder import BASELINE, TEMPLATES
from .targets import executable_rule
from . import blueprints
from .rules import evaluate, blockers, FACTS, FACT_SCHEMA, signature, ENGINEERING
from .domain import ROLES, REQUIREMENTS, validate, price, checks, new_solution, mermaid

WORKSPACE_KEY='ntt-solutions'

def workspace(cur,user,org,manager,*,lock=True):
    cur.execute('SELECT id FROM platform_workspaces WHERE org_id=%s AND key=%s'+(' FOR SHARE' if lock=='shared' else ' FOR UPDATE' if lock else ''),(org,WORKSPACE_KEY))
    row=cur.fetchone()
    if not row:raise w.NotFound('The solution workspace has not been created.')
    wid=str(row[0]);w.get(cur,org,wid,user,manager)
    from services.platform import scoped_access
    if scoped_access.context(cur,user,org,wid).application!='ntt':
        raise w.NotFound('This workspace does not belong to NTT Solution Studio.')
    from .production import enabled
    if enabled():
        cur.execute("SELECT to_regclass('ntt_domain_migrations')")
        if not cur.fetchone()[0]:raise w.Conflict('Install the domain revision migration before enabling production access.')
        cur.execute('SELECT version FROM ntt_domain_migrations WHERE version=3')
        if not cur.fetchone():raise w.Conflict('Complete and reconcile the domain revision migration before enabling production access.')
    return wid

def access(cur,user,org,wid,requested=None):
    from .worker_access import is_worker
    if is_worker(user):raise w.Forbidden('Automation identities cannot use human business roles.')
    cur.execute('SELECT role FROM ntt_members WHERE org_id=%s AND workspace_id=%s AND user_id=%s',(org,wid,user))
    row=cur.fetchone()
    if not row:raise w.Forbidden('You have not been assigned a solution workspace role.')
    assigned=row[0]
    from .production import assert_identity
    assert_identity(assigned)
    from .identity import enforce_request
    enforce_request(user,org,assigned)
    role=requested or ('sales' if assigned=='demo-admin' else assigned)
    if role not in ROLES or (assigned!='demo-admin' and role!=assigned):raise w.Forbidden('This working role is not assigned to you.')
    return role,assigned=='demo-admin'

def customer_scope(cur,user,org,wid,role,admin):
    """Account access is provisioned server-side; an unbound customer fails closed."""
    if role!='customer' or admin:return None
    cur.execute('SELECT customer_id FROM ntt_members WHERE org_id=%s AND workspace_id=%s AND user_id=%s',(org,wid,user))
    row=cur.fetchone()
    if not row or not row[0]:raise w.Forbidden('Your account team must assign your customer account before you can view opportunities.')
    return row[0]

def event(cur,org,wid,deal,rev,user,role,action,detail):
    if action in ('rules_changed','revised') and not detail.get('solution'):
        from .domain_records import installed,commercial
        if installed(cur):
            cur.execute('SELECT solution FROM ntt_deals WHERE org_id=%s AND workspace_id=%s AND id=%s AND revision=%s',(org,wid,deal,rev))
            row=cur.fetchone()
            if row:commercial(cur,org,wid,deal,rev,row[0])
    if detail.get('solution'):
        from .domain_records import commercial
        commercial(cur,org,wid,deal,rev,detail['solution'])
    cur.execute('INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(str(uuid.uuid4()),org,wid,deal,rev,user,role,action,versions.canonical(detail)))

def load(cur,org,wid,ident,*,lock=True):
    cur.execute('SELECT id,customer_id,solution,revision,status,approvals,created_by,updated_at FROM ntt_deals WHERE org_id=%s AND workspace_id=%s AND id=%s'+(' FOR UPDATE' if lock else ''),(org,wid,w.identity(ident)))
    row=cur.fetchone()
    if not row:raise w.NotFound('Opportunity not found.')
    return {'id':str(row[0]),'customer_id':row[1],'solution':row[2],'revision':row[3],'status':row[4],'approvals':row[5],'created_by':row[6],'updated_at':row[7].isoformat()}

def customer_for(customer_id,solution):
    profile=solution.get('customer_profile')
    if isinstance(profile,dict) and profile.get('id')==customer_id:return deepcopy(profile)
    if customer_id.startswith('rfp:'):
        return {'id':customer_id,'name':solution.get('rfp',{}).get('customer','RFP customer'),'industry':'RFP opportunity','discount':0,'brief':'','owner':'Sales'}
    return next(c for c in CUSTOMERS if c['id']==customer_id)

def public(deal,role,book=None):
    from . import launch_scope,production
    selected={x['id'] for x in launch_scope.configured()['capabilities']}
    result=deepcopy(deal)
    result['capabilities']={k:not production.enabled() or k in selected for k in launch_scope.CAPABILITIES}
    result['pricing']=price(deal['solution']);result['checks']=checks(deal['solution'])
    from .migration_journey import context as migration_context
    journey=migration_context(deal['solution'])
    if journey:
        result['migration_context']={k:journey[k] for k in ('intent','source_type','settings') if k in journey}
        from .migration_design import source_for_solution
        try:result['migration_source']=source_for_solution(deal['solution'])
        except ValueError:result['migration_source']=None
    book=book or {'version':0,'rules':rule_store.SEED}
    from .cmdb import delta
    result['change_plan']=delta(deal['solution'])
    result['validation']={'engine_version':'design-contract-1','solution_hash':signature(deal['solution']),'rulebook_version':book['version'],'status':'blocked' if any(c['level']=='blocking' for c in result['checks']) else 'structural_checks_passed','findings':result['checks']}
    result['rule_version']=book['version']
    from .assumptions import collect
    from .pricing import tax_summary
    result['assumptions']=collect(deal['solution'])
    result['tax_summary']=tax_summary(result['pricing'])
    if deal['solution'].get('cloud_snapshot'):
        from decimal import Decimal
        from .catalog import items_for
        config=deal['solution']['cloud_snapshot'];cloud_items=items_for(deal['solution']['pricebook'])
        cost=sum(Decimal(cloud_items.get(n['sku'],{}).get('public_cost_monthly','0'))*n['quantity'] for n in deal['solution']['nodes'])
        result['cloud_estimate']={'currency':'USD','monthly':str(cost),'hours':config['monthly_hours_assumption'],'snapshot':config['id'],'complete':False}
    result['rule_results']=evaluate(deal['solution'],book['rules'])
    from .validation import report as validation_report
    result['validation']=validation_report(deal['solution'],book,result['checks'],result['rule_results'],result['pricing'])
    result['design_state']='indicative_estimate' if blockers(result['rule_results']) or any(c['level']=='blocking' for c in result['checks']) else ('reviews_complete' if deal['status']=='approved' else 'proposal_review' if any(r.get('disposition') for r in result['rule_results']) else 'requirements_confirmed')
    from .review_tasks import packet
    result['review_work']=packet(deal['solution'],result['checks'],result['rule_results'],deal['approvals'],book['version'],role)
    if deal['status']=='approved' and any(t['status']=='accepted_exception' for t in result['review_work']['items']):result['design_state']='approved_with_exceptions'
    accepted=[t for t in result['review_work']['items'] if t['status']=='accepted_exception']
    result['exception_conditions']=deal['approvals'].get('business_head',{}).get('note') if accepted else None
    result['accepted_exceptions']=[{'id':t['id'],'title':t['title'],'finding':t['finding']} for t in accepted]
    result['catalog']=catalog(role!='customer',deal['solution'].get('pricebook'))
    result['customer']=customer_for(deal['customer_id'],deal['solution'])
    result['pending']=[k for k,v in deal['approvals'].items() if v['status']=='pending'] if deal['status']=='in_review' else []
    if role!='customer':
        from .review import prepare
        result['review_plan']=prepare(deal['solution'],book,calculated_checks=result['checks'],calculated_rules=result['rule_results'],calculated_pricing=result['pricing'])
    if role=='customer':
        result.pop('review_work',None)
        result.pop('validation',None)
        from .review_tasks import owner
        result['rule_results']=[r for r in result['rule_results'] if owner(r)!='finance']
        result['approvals']={}
        result['pending']=[]
        for line in result['pricing']['lines']:
            line.pop('floor');line.pop('below_floor')
        result['pricing'].pop('finance_required')
    return result

def bootstrap(user,org):
    with w.transaction(user,org,manage=True) as (cur,_):
        cur.execute('SELECT id FROM organizations WHERE id=%s FOR UPDATE',(org,))
        cur.execute('SELECT id FROM platform_workspaces WHERE org_id=%s AND key=%s',(org,WORKSPACE_KEY))
        existing=cur.fetchone()
        if existing:return {'workspace_id':str(existing[0])}
        wid=str(uuid.uuid4())
        cur.execute('INSERT INTO platform_workspaces(id,org_id,key,name,description,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(wid,org,WORKSPACE_KEY,'NTT DATA · Solution Studio','Infrastructure solution design and commercial review',user))
        cur.execute('INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES(%s,%s,%s,true)',(org,wid,user))
        cur.execute("INSERT INTO platform_access_workspaces(org_id,workspace_id,application,personal_building) VALUES(%s,%s,'ntt',false)",(org,wid))
        from services.platform.access_permissions import application_domain
        scope=application_domain(org,'ntt')
        cur.execute("INSERT INTO casbin_rule(ptype,v0,v1,v2) SELECT 'g',%s,'fabric_solution_manager',%s WHERE NOT EXISTS (SELECT 1 FROM casbin_rule WHERE ptype='g' AND v0=%s AND v1='fabric_solution_manager' AND v2=%s)",(user,scope,user,scope))
        from .production import enabled as production_enabled
        cur.execute('INSERT INTO ntt_members(org_id,workspace_id,user_id,role) VALUES(%s,%s,%s,%s)',(org,wid,user,'architect' if production_enabled() else 'demo-admin'))
        w.event(cur,org,wid,0,user,'created',{'application':'ntt','name':'NTT DATA · Solution Studio'})
        for customer,mode,name in ([] if production_enabled() else [(CUSTOMERS[0],'shared','Business applications & recovery'),(CUSTOMERS[1],'dedicated','Private AI & dedicated infrastructure')]):
            ident=str(uuid.uuid4());solution=new_solution(name,mode,customer['brief'],customer['discount'])
            cur.execute('INSERT INTO ntt_deals(id,org_id,workspace_id,customer_id,solution,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(ident,org,wid,customer['id'],versions.canonical(solution),user))
            event(cur,org,wid,ident,1,user,'sales','created',{'message':'Opportunity created','solution':solution})
    from utils.auth.enforcer import increment_policy_version
    increment_policy_version()
    return {'workspace_id':wid}

def deal_summary(row,role):
    """List data only. Full validation always runs when the deal is opened."""
    ident,customer_id,solution,revision,status,approvals,updated_at=row
    pricing=price(solution)
    return {'summary_only':True,'validation_pending':True,'id':str(ident),'customer_id':customer_id,
            'customer':customer_for(customer_id,solution),
            'revision':revision,'status':status,'updated_at':updated_at.isoformat(),
            'pending':[] if role=='customer' or status!='in_review' else [key for key,value in approvals.items() if value['status']=='pending'],
            'component_count':len(solution['nodes']),
            'solution':{**{key:solution.get(key) for key in ('name','mode','region','pricebook')},
                        'management':{'profile':solution.get('management',{}).get('profile')}},
            'pricing':{key:pricing[key] for key in ('monthly','setup','contract','currency','complete','pricebook')}}


def snapshot(user,org,requested=None):
    with w.transaction(user,org) as (cur,manager):
        try:wid=workspace(cur,user,org,manager,lock=False)
        except w.NotFound:return {'needs_setup':True,'can_setup':manager}
        role,admin=access(cur,user,org,wid,requested)
        account=customer_scope(cur,user,org,wid,role,admin)
        # A single read avoids N+1 row locks and excludes large intake, migration,
        # graph-edge and evidence payloads before PostgreSQL sends the result.
        cur.execute('''SELECT id,customer_id,jsonb_build_object(
            'name',solution->'name','mode',solution->'mode','region',solution->'region','customer_profile',solution->'customer_profile',
            'pricebook',solution->'pricebook','term',solution->'term','discount',solution->'discount',
            'rfp',jsonb_build_object('customer',solution->'rfp'->'customer'),'nodes',solution->'nodes','management',COALESCE(solution->'management','{}'::jsonb)),
            revision,status,approvals,updated_at FROM ntt_deals
            WHERE org_id=%s AND workspace_id=%s AND (%s IS NULL OR customer_id=%s)
            ORDER BY updated_at DESC,id LIMIT 100''',(org,wid,account,account))
        rows=cur.fetchall()
        book=rule_store.current(cur,org,wid)
        from . import tracking
        tracking_data=tracking.read_data(cur,org,wid,[str(row[0]) for row in rows])
        from .accounts import list_accounts
        customers=list_accounts(cur,org,wid)
        result={'active_pricebook':PRICEBOOK,'source_catalog':{'runtime_rules':sum(executable_rule(r) for r in book['rules']),'rules':len(BASELINE['rules']),'skus':len(BASELINE['sku_catalog_template']),'parameters':len(BASELINE['parameters'])},'solution_templates':blueprints.catalog(),'workspace_id':wid,'role':role,'administrator':admin,'catalog':catalog(role!='customer'),'customers':customers,'questions':[{'key':r[0],'label':r[1],'question':r[2]} for r in REQUIREMENTS],'rulebook':book if role!='customer' else None,'builder':{'sku_catalog_template':list(TEMPLATES.values()),'parameters':BASELINE['parameters']},'fact_fields':FACTS,'fact_schema':FACT_SCHEMA}
        if account:result['customers']=[c for c in customers if c['id']==account]
    # Pricing is pure; release the read transaction before assembling list rows.
    result['deals']=[]
    for row in rows:
        item=deal_summary(row,role)
        current={'id':str(row[0]),'solution':row[2],'revision':row[3],'status':row[4],'approvals':row[5]}
        item['tracking']=tracking.present(current,tracking_data,user,role,admin,book,history=False)
        result['deals'].append(item)
    return result

def current_discount_request(cur,org,wid,deal):
    cur.execute("""SELECT revision,detail->>'note',detail->'solution'->>'discount',created_at
        FROM ntt_events WHERE org_id=%s AND workspace_id=%s AND deal_id=%s
        AND action='discount' AND revision<=%s ORDER BY created_at DESC,id DESC LIMIT 1""",
        (org,wid,deal['id'],deal['revision']))
    request=cur.fetchone()
    if request and request[2] is not None and float(request[2])==deal['solution']['discount']:
        return {'revision':request[0],'reason':request[1],
            'percentage':deal['solution']['discount'],'requested_at':request[3].isoformat()}
    return None


def public_with_tracking(cur,org,wid,deal,role,book,user,admin,*,release_state=None):
    from . import tracking
    result=public(deal,role,book)
    if role!='customer':
        request=current_discount_request(cur,org,wid,deal)
        if request:result['discount_request']=request
    data=tracking.read_data(cur,org,wid,[deal['id']])
    return tracking.decorate(result,deal,data,user,role,admin,book,release_state=release_state)


def released_public(cur,org,wid,deal,role,book,user=None,admin=False):
    from .release import summary
    state=summary(cur,org,wid,deal)
    result=public_with_tracking(cur,org,wid,deal,role,book,user,admin,release_state=state)
    result['release_state']=state
    if result['release_state']['quote_ready']:result['design_state']='validated_quote_ready'
    return result

def detail(user,org,ident,requested=None):
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager,lock=False);role,admin=access(cur,user,org,wid,requested)
        account=customer_scope(cur,user,org,wid,role,admin)
        current_deal=load(cur,org,wid,ident,lock=False)
        if account and current_deal['customer_id']!=account:raise w.NotFound('Opportunity not found.')
        book=rule_store.current(cur,org,wid)
        from .release import summary
        release_state=summary(cur,org,wid,current_deal)
        # Immutable audit snapshots stay in the database. The activity/chat view
        # needs messages and only the current proposal, not every historical graph.
        cur.execute('''WITH recent AS (
            SELECT * FROM ntt_events WHERE org_id=%s AND workspace_id=%s AND deal_id=%s AND revision<=%s
            ORDER BY created_at DESC,id DESC LIMIT 100
        ), ranked AS (
            SELECT *,row_number() OVER (PARTITION BY action ORDER BY created_at DESC,id DESC) AS action_rank FROM recent
        ) SELECT revision,actor,role,action,
            detail - ARRAY['solution','approvals','candidate','workloads','source_estate','storage_inventory','license_inventory']::text[]
              - CASE WHEN action='conversation' AND revision=%s AND action_rank=1 THEN ARRAY[]::text[] ELSE ARRAY['preview_solution','proposal']::text[] END
              - CASE WHEN action='migration_preview' AND revision=%s AND action_rank=1 THEN ARRAY[]::text[] ELSE ARRAY['assessment']::text[] END
              - CASE WHEN action='cost_scenario' AND revision=%s THEN ARRAY[]::text[] ELSE ARRAY['scenario']::text[] END,
            created_at,id FROM ranked ORDER BY created_at DESC,id DESC''',
            (org,wid,ident,current_deal['revision'],current_deal['revision'],current_deal['revision'],current_deal['revision']))
        event_rows=cur.fetchall()
        from . import tracking
        tracking_data=tracking.read_data(cur,org,wid,[current_deal['id']])
        discount_request=current_discount_request(cur,org,wid,current_deal) if role!='customer' else None
    # Pure graph/rule processing must not hold a connection or serialize another
    # opportunity's writes. All authorizations above are still performed per read.
    result=public(current_deal,role,book)
    if discount_request:result['discount_request']=discount_request
    tracking.decorate(result,current_deal,tracking_data,user,role,admin,book,release_state=release_state)
    result['release_state']=release_state
    if release_state['quote_ready']:result['design_state']='validated_quote_ready'
    result['events']=[{'revision':r[0],'actor':r[1],'role':r[2],'action':r[3],'detail':r[4],'at':r[5].isoformat(),'id':str(r[6])} for r in event_rows]
    if role=='customer':result['events']=[e for e in result['events'] if e['action'] in ('created','revised')]
    else:
        preview=next((e for e in result['events'] if e['action']=='migration_preview' and 'assessment' in e['detail']),None)
        if preview:result['migration_preview']={'assessment':preview['detail']['assessment'],'assessment_id':preview['id'],'revision':preview['revision']}
        result['cost_scenarios']=[{'id':e['id'], **e['detail']['scenario']} for e in result['events'] if e['action']=='cost_scenario' and e['revision']==current_deal['revision']][:12]
    for event in result['events']:
        event['detail'].pop('assessment',None);event['detail'].pop('scenario',None)
    return result

def create(user,org,payload):
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager);role,admin=access(cur,user,org,wid,payload.get('role'))
        if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
        if payload.get('source','new') not in ('new','cmdb'):raise ValueError('Choose a new environment or current CMDB inventory. RFP scenarios cannot create a deal.')
        from .accounts import get as customer_record
        customer=customer_record(cur,org,wid,payload.get('customer_id'))
        ident=w.identity(payload.get('request_id'));solution=new_solution(payload.get('name'),payload.get('mode'),payload.get('brief',''),customer['discount'])
        if payload.get('template_id'):
            solution=blueprints.build(payload['template_id'],payload.get('template_version'),customer['id'],payload.get('name'),payload.get('parameters'))
            solution['discount']=customer['discount']
        elif payload.get('source')=='cmdb':
            from .production import enabled
            if enabled():raise w.Conflict('Import a verified CMDB snapshot before creating a production change opportunity.')
            from .cmdb import import_solution
            solution=import_solution(customer['id'],payload.get('name'),payload.get('brief',''))
        from .design import compile_solution
        if payload.get('target'):solution['platform']=payload['target']
        if payload.get('target') in ('aws','azure','gcp') and solution.get('migration',{}).get('intent')=='migration':
            solution['migration']['settings']['target']=payload['target']
        if payload.get('entry_intent') not in (None,'migration'):raise ValueError('Unsupported entry journey.')
        if payload.get('entry_intent')=='migration':
            from .migration import TARGETS, SOURCE_TYPES
            target=payload.get('migration_target','ntt_dpc');source_type=payload.get('source_type','vmware')
            if target not in TARGETS or source_type not in SOURCE_TYPES:raise ValueError('Choose a supported migration source and target.')
            solution['migration']={'version':1,'intent':'migration','source_type':source_type,'settings':{'target':target}}
            solution['platform']='openshift_virtualization' if target.startswith('ntt_') else target
            solution['mode']='dedicated' if target=='ntt_dpc' else 'shared'
        if solution['mode']=='dedicated' and solution.get('platform')=='openshift_virtualization':
            solution.setdefault('management',{})['profile']='ntt_dpc'
        solution=compile_solution(solution)
        solution['customer_profile']=deepcopy(customer)
        cur.execute('SELECT id FROM ntt_deals WHERE id=%s AND org_id=%s AND workspace_id=%s',(ident,org,wid))
        if cur.fetchone():
            existing=load(cur,org,wid,ident)
            if existing['customer_id']!=customer['id'] or existing['solution']!=solution:raise w.Conflict('This request ID already belongs to a different opportunity.')
            return public_with_tracking(cur,org,wid,existing,role,rule_store.current(cur,org,wid),user,admin)
        cur.execute('INSERT INTO ntt_deals(id,org_id,workspace_id,customer_id,solution,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(ident,org,wid,customer['id'],versions.canonical(solution),user))
        event(cur,org,wid,ident,1,user,role,'created',{'message':'Opportunity created','solution':solution,**({'template':{'id':payload['template_id'],'version':payload['template_version'],'parameters':payload.get('parameters',{})}} if payload.get('template_id') else {})})
        return public_with_tracking(cur,org,wid,load(cur,org,wid,ident),role,rule_store.current(cur,org,wid),user,admin)

def mutate(user,org,ident,payload):
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager,lock='shared');role,admin=access(cur,user,org,wid,payload.get('role'))
        deal=load(cur,org,wid,ident)
        if type(payload.get('revision')) is not int or payload['revision']!=deal['revision']:raise w.Conflict('This opportunity changed. Reload it before making a decision.')
        action=payload.get('action');solution=deal['solution'];approvals=deal['approvals'];status=deal['status'];rev=deal['revision']+1
        note=w.text(payload.get('note',''), 'Decision note',1000,minimum=0)
        book=rule_store.current(cur,org,wid)
        if action in ('save','apply','reprice','attest','platform_attest','add_template','discount','map_product','intake_apply','architecture','migration_apply','migration_source'):
            if action=='platform_attest':
                from .management import attest_platform
                from .design import compile_solution
                solution=attest_platform(solution,payload.get('kind'),payload.get('fields'),actor=user,role=role,revision=rev)
                solution=compile_solution(solution)
                message='Platform evidence recorded against this architecture. Prior approvals invalidated.'
            elif action=='attest':
                rule=next((r for r in book['rules'] if r['id']==payload.get('rule_id')),None)
                from .review_tasks import owner
                if not rule or role!=owner(rule):raise w.Forbidden('Only the assigned rule reviewer can record this evidence.')
                if not rule or rule['kind'] not in ENGINEERING|{'evidence'}:raise ValueError('Choose an evidence review rule.')
                if len(note)<15 or payload.get('evidence_status') not in ('satisfied','violated'):raise ValueError('Record a specific evidence reference and review finding (at least 15 characters). Applicability is determined by the design inputs.')
                from datetime import date,timedelta
                from .rule_evidence import binding
                try:expiry=date.fromisoformat(payload.get('valid_until',''))
                except (ValueError,TypeError):raise ValueError('Set an evidence expiry date.')
                if not date.today()<=expiry<=date.today()+timedelta(days=366):raise ValueError('Evidence must expire within the next 366 days.')
                evaluated=evaluate(solution,[rule])[0]
                if evaluated['applicability']['status']!='applicable':raise ValueError('Confirm applicability inputs before recording evidence.')
                if evaluated['automation']['mode']=='deterministic' and rule['kind'] not in ENGINEERING and not evaluated.get('review_ready'):raise ValueError('This rule is calculated. Correct its inputs or design; a review cannot override the result.')
                solution=deepcopy(solution)
                solution.setdefault('evidence',{})[rule['id']]={'status':payload['evidence_status'],'note':note,'actor':user,'role':role,'at':datetime.now(timezone.utc).isoformat(),'rule_signature':signature(rule),'valid_until':expiry.isoformat(),'binding':binding(rule,solution,evaluated)}
                if evaluated.get('review_ready'):
                    solution['evidence'][rule['id']]['reviewed_obligations']=evaluated['reviewable_missing']
                if payload.get('measurement_source') is not None or payload.get('measured_reduction_ratio') is not None:
                    from math import isfinite
                    ratio=payload.get('measured_reduction_ratio')
                    if rule['kind'] not in ('retained_backup','backup_capacity') or type(ratio) not in (int,float) or not isfinite(ratio) or not 1<=ratio<=100:raise ValueError('A measured backup reduction ratio must be between 1 and 100.')
                    source=w.text(payload.get('measurement_source'),'Measurement source',1000,minimum=15)
                    solution['evidence'][rule['id']].update(measurement_source=source,measured_reduction_ratio=ratio)
                message='Technical evidence reviewed for '+rule['id']+'. Prior approvals invalidated.'
            else:
                if role not in ('sales','architect') and not (action=='map_product' and role=='product'):raise w.Forbidden('Sales or architect access is required; Product can resolve catalog mappings.')
                if action=='migration_apply':
                    cur.execute("SELECT revision,detail FROM ntt_events WHERE id=%s AND org_id=%s AND workspace_id=%s AND deal_id=%s AND action='migration_preview'",(w.identity(payload.get('assessment_id')),org,wid,ident))
                    record=cur.fetchone()
                    if not record or record[0]!=deal['revision']:raise w.Conflict('The assessment is stale. Recalculate against this revision before applying.')
                    solution=deepcopy(record[1]['candidate'])
                elif action=='migration_source':
                    from .migration import manual_estate
                    from .migration_design import source_for_solution
                    prior=solution.get('migration',{})
                    source=source_for_solution(solution)
                    if source.get('input_format')!='manual':raise ValueError('Imported source inventory is immutable. Upload a new workbook to replace it.')
                    source=manual_estate(source['source_type'],source['workloads'],payload.get('hosts'),evidence='Source hosts entered by '+user)
                    solution=deepcopy(solution)
                    solution['migration']={**prior,'intent':'migration','version':1,'source_estate':source,'confirmations':None}
                    solution['migration'].pop('assessment',None)
                elif action=='discount':
                    if len(note)<5:raise ValueError('Explain the requested discount.')
                    solution=deepcopy(solution);solution['discount']=payload.get('discount')
                elif action=='map_product':
                    from .catalog import items_for
                    if len(note)<15:raise ValueError('Record the catalog mapping / coverage justification.')
                    solution=deepcopy(solution)
                    if payload.get('resolve_catalog_scope') is True:
                        from .management import included
                        if any(n['sku']=='custom' and not included(solution,n['id']) for n in solution['nodes']):raise ValueError('Map every unpriced line before confirming catalog coverage.')
                        solution['answers']['catalog_requests']=''
                    else:
                        node=next((n for n in solution['nodes'] if n['id']==payload.get('node_id') and n['sku']=='custom'),None)
                        if not node or payload.get('sku') not in items_for(solution.get('pricebook')):raise ValueError('Choose an unpriced component and a catalog configuration.')
                        node.update(sku=payload['sku'],quantity=payload.get('quantity'),note=note);node.pop('template_sku',None)
                        from .management import record_product_mapping
                        record_product_mapping(solution,node['id'],actor=user,role=role,revision=rev)
                elif action=='architecture':
                    from .design import compile_solution
                    from .targets import target
                    solution=deepcopy(solution);solution['platform']=target(payload.get('target',solution.get('platform')))
                    from .targets import forbidden_product
                    removed={n['id'] for n in solution['nodes'] if forbidden_product(n)}
                    solution['nodes']=[n for n in solution['nodes'] if n['id'] not in removed]
                    solution['edges']=[e for e in solution['edges'] if e['source'] not in removed and e['target'] not in removed]
                    waiver=None
                    if payload.get('infra_waiver_reason'):
                        if role!='architect':raise w.Forbidden('An infra waiver requires the solution architect.')
                        reason=w.text(payload['infra_waiver_reason'],'Waiver reason',1000,minimum=20)
                        waiver={'approved':True,'owner':user,'reason':reason,'approval_id':str(uuid.uuid4())}
                    solution=compile_solution(solution,infra_waiver=waiver,live_migration=payload.get('live_migration') is True,rwx=payload.get('rwx') is True)
                elif action=='intake_apply':
                    from .design import apply_intake
                    cur.execute("SELECT revision,detail FROM ntt_events WHERE id=%s AND org_id=%s AND workspace_id=%s AND deal_id=%s AND action='intake_preview'",(w.identity(payload.get('intake_id')),org,wid,ident))
                    record=cur.fetchone()
                    if not record or record[0]!=deal['revision']:raise w.Conflict('Inventory preview is stale. Upload against the current revision.')
                    solution=apply_intake(solution,record[1])
                    if record[1].get('source')=='ServiceNow':
                        baseline=deepcopy(solution);baseline.pop('baseline',None)
                        baseline['nodes']=[n for n in baseline['nodes'] if n['id'].startswith('intake-') or n['id']=='inventory-storage']
                        known={n['id'] for n in baseline['nodes']};baseline['edges']=[e for e in baseline['edges'] if e['source'] in known and e['target'] in known]
                        solution['baseline']={'source':'ServiceNow','mode':'connector_snapshot','snapshot_id':record[1]['snapshot_id'],
                            'hash':record[1]['source_sha256'],'customer_id':deal['customer_id'],'solution':baseline,'cost_basis':'Current catalog estimate, not observed billing'}
                elif action=='add_template':
                    from .builder import add_template
                    solution=add_template(solution,payload.get('template_sku'))
                elif action=='apply':
                    from .conversation import apply_proposal
                    cur.execute("SELECT revision,detail FROM ntt_events WHERE id=%s AND org_id=%s AND workspace_id=%s AND deal_id=%s AND action='conversation'",(w.identity(payload.get('proposal_id')),org,wid,ident))
                    proposal=cur.fetchone()
                    if not proposal or proposal[0]!=deal['revision']:raise w.Conflict('This proposal belongs to an older solution. Ask again against the current revision.')
                    if payload.get('use_current_prices') is True and solution.get('platform') not in ('aws','azure','gcp') and solution.get('management',{}).get('profile')!='ntt_dpc':
                        from .catalog import PRICEBOOK
                        solution=deepcopy(solution);solution['pricebook']=PRICEBOOK
                    from . import context as knowledge
                    references=knowledge.retrieve(cur,org,wid,customer_id=deal['customer_id'],deal_id=ident)
                    if proposal[1].get('context_digest') and proposal[1]['context_digest']!=references['digest']:
                        raise w.Conflict('Reference documents changed. Refresh the proposed update before applying it.')
                    solution=apply_proposal(solution,proposal[1]['proposal'])
                    if proposal[1].get('context_sources'):
                        solution['context_sources']=proposal[1]['context_sources']
                    from .migration_journey import apply as capture_journey
                    solution=capture_journey(solution,proposal[1].get('requirement_text',proposal[1].get('query','')))
                    recovery_choice=proposal[1].get('guided_choices',{}).get('recovery')
                    if recovery_choice in ('dr_all','dr_none') and solution.get('migration',{}).get('intent')=='migration':
                        solution['migration'].setdefault('settings',{})['dr_scope']='all' if recovery_choice=='dr_all' else 'none'
                elif action=='reprice':
                    from .catalog import PRICEBOOK
                    solution=deepcopy(solution)
                    if solution.get('platform') not in ('aws','azure','gcp') and solution.get('management',{}).get('profile')!='ntt_dpc':solution['pricebook']=PRICEBOOK
                else:
                    from .requirements import reconcile_vm_count
                    from .topology import sync_recovery,wire
                    from .design import assert_server_fields, SERVER_FIELDS
                    submitted=deepcopy(payload.get('solution'))
                    if not isinstance(submitted,dict):raise ValueError('Send a solution object.')
                    assert_server_fields(submitted,solution)
                    # Browser JSON normalizes whole-valued floats. Preserve the exact
                    # trusted evidence representation after checking semantic equality.
                    for key in SERVER_FIELDS:
                        if key in solution:submitted[key]=deepcopy(solution[key])
                        else:submitted.pop(key,None)
                    solution=validate(reconcile_vm_count(validate(submitted)))
                    from .design_contract import dr_requested
                    if dr_requested(solution):solution.setdefault('recovery_plan',{})
                    if solution.get('topology_version') or 'recovery_plan' in solution:
                        solution=sync_recovery(solution)
                        if solution.get('recovery_plan')!=deal['solution'].get('recovery_plan'):solution=wire(solution)
                        solution=validate(solution)
                    solution['pricebook']=deal['solution'].get('pricebook','INR-2026-10-01')
                if solution.get('baseline')!=deal['solution'].get('baseline') and not (action=='intake_apply' and not deal['solution'].get('baseline') and record[1].get('source')=='ServiceNow'):raise ValueError('The imported baseline is immutable. Create a new change opportunity to refresh inventory.')
                solution['evidence']=deepcopy(deal['solution'].get('evidence',{}))
                if action!='migration_apply' and solution.get('migration'):solution['migration'].pop('assessment',None)
                if solution.get('management') and action not in ('intake_apply','architecture','migration_apply'):
                    from .design import compile_solution
                    solution=compile_solution(solution)
                solution=validate(solution)
                message='Solution revised; evidence scope rechecked and prior approvals invalidated.'
            if action in ('attest','platform_attest') and status=='in_review':
                approvals=deepcopy(approvals)
                reopened_at=datetime.now(timezone.utc).isoformat()
                for reviewer in tuple(approvals):
                    if reviewer in approvals:
                        approval=approvals[reviewer]
                        for field in ('actor','note','decided_at','solution_hash','rulebook_hash','rulebook_version','evaluator_version','pricebook_hash'):approval.pop(field,None)
                        approval.update(status='pending',at=reopened_at,pending_since=reopened_at)
                        if approval.get('assignment'):
                            approval['assignment'].update(at=reopened_at,version=approval['assignment'].get('version',0)+1)
                if 'business_head' in approvals:
                    from .review_tasks import tasks
                    unresolved={t['id'] for t in tasks(solution,checks(solution),evaluate(solution,book['rules']),{},book['version']) if t['blocking'] and t['status']=='open'}
                    if not any(t['id'] in unresolved for t in approvals['business_head'].get('items',[])):approvals.pop('business_head')
                message='Evidence recorded. Reviewers must reconfirm the updated evidence before release.'
            else:approvals={};status='draft'
        elif action=='reopen_review':
            if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required to reopen a reviewed proposal.')
            if status!='approved':raise w.Conflict('Only an approved proposal can be reopened for fresh review.')
            approvals={};status='draft';message='Proposal reopened for fresh review. Previous approvals and releases are superseded.'
        elif action=='submit':
            if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
            if status not in ('draft','changes_requested'):raise w.Conflict('This revision is already in review.')
            requirements=[c for c in checks(solution) if c['level']=='blocking' and not c['key'].startswith('custom-')]
            from .review import prepare
            plan=prepare(solution,book)
            if payload.get('review_token'):
                if payload['review_token']!=plan['token']:raise w.Conflict('The review assumptions changed. Reopen the review summary and confirm again.')
                if plan['assumptions'] and payload.get('confirm_defaults') is not True:raise w.Conflict('Confirm the listed planning assumptions before continuing.')
                if plan['assumptions']:
                    from .conversation import apply_proposal
                    solution=apply_proposal(solution,plan['proposal'])
            elif requirements:
                raise w.Conflict('Review preparation needed: '+'; '.join(c['message'] for c in requirements)+' Open Submit for review to confirm planning assumptions and assign unresolved checks.')
            from .review import review_roles
            from .review_tasks import tasks
            results=evaluate(solution,book['rules'])
            gates=review_roles(solution,price(solution),results,tasks(solution,checks(solution),results,{},book['version']))
            approvals={g:{'status':'pending','requested_by':user,'at':datetime.now(timezone.utc).isoformat(),'solution_revision':rev} for g in gates}
            status='in_review';message='Solution submitted for '+', '.join(gates)+' review.'
            if payload.get('review_token') and plan['assumptions']:message+=' Confirmed planning assumptions: '+' '.join(plan['assumptions'])
        elif action=='request_price_exception':
            if role!='finance' or status!='in_review' or approvals.get('finance',{}).get('status')!='pending':
                raise w.Forbidden('The assigned Finance reviewer must escalate pricing during review.')
            from .tracking import decision_owner
            decision_owner(cur,org,wid,approvals,user,role,admin)
            if len(note)<15:raise ValueError('Explain the requested price acceptance and commercial justification.')
            pricing=price(solution)
            if not pricing['complete']:raise w.Conflict('Map and price every component before requesting price acceptance.')
            if not solution['discount'] and not any(line['below_floor'] for line in pricing['lines']):
                raise ValueError('There is no discount or below-floor price to escalate.')
            from .review_tasks import design_hash
            approvals=deepcopy(approvals)
            prior=approvals.get('business_head',{})
            approvals['business_head']={'status':'pending','requested_by':user,'at':datetime.now(timezone.utc).isoformat(),
                'solution_revision':next(iter(approvals.values())).get('solution_revision',rev),
                'design_hash':design_hash(solution),'rule_version':book['version'],'items':prior.get('items',[]),
                'justification':note,'price_acceptance':{'discount':solution['discount'],'pricing_hash':signature(pricing),
                    'monthly':pricing['monthly'],'setup':pricing['setup'],'contract':pricing['contract'],
                    'currency':pricing['currency'],'below_floor_nodes':[line['node'] for line in pricing['lines'] if line['below_floor']]}}
            message='Price acceptance requested from Business Head. Finance review remains required.'
        elif action=='request_exception':
            from .review_tasks import tasks,design_hash
            if role not in ('sales','architect','product','delivery','finance') or status!='in_review':raise w.Forbidden('Submit this revision for review before requesting a Business Head exception.')
            if len(note)<15:raise ValueError('Explain the business justification and proposed mitigation.')
            selected=payload.get('finding_ids')
            if not isinstance(selected,list) or not selected or len(selected)>300 or any(not isinstance(k,str) for k in selected) or len(set(selected))!=len(selected):raise ValueError('Select the exact findings to escalate.')
            available={t['id']:t for t in tasks(solution,checks(solution),evaluate(solution,book['rules']),approvals,book['version']) if t['waivable'] and t['status']=='open'}
            if set(selected)-available.keys():raise ValueError('Only current eligible evidence or requirement findings can be escalated. Pricing, catalog and calculated integrity checks cannot be bypassed.')
            approvals=deepcopy(approvals)
            approvals['business_head']={**({'price_acceptance':approvals['business_head']['price_acceptance']} if approvals.get('business_head',{}).get('price_acceptance') else {}),'status':'pending','requested_by':user,'at':datetime.now(timezone.utc).isoformat(),'solution_revision':next(iter(approvals.values())).get('solution_revision',rev),'design_hash':design_hash(solution),'rule_version':book['version'],'items':[available[k] for k in selected],'justification':note}
            message='Selected findings sent to Business Head for explicit risk acceptance.'
        elif action in ('approve','approve_exception','return'):
            if status!='in_review' or role not in approvals or approvals[role]['status']!='pending':raise w.Forbidden('No pending review is assigned to this role.')
            if not admin and approvals[role]['requested_by']==user:raise w.Forbidden('An independent reviewer must approve this request.')
            from .tracking import decision_owner
            approvals=decision_owner(cur,org,wid,approvals,user,role,admin)
            if len(note)<5:raise ValueError('Record the reason for this decision.')
            from .review_tasks import tasks,design_hash
            work=tasks(solution,checks(solution),evaluate(solution,book['rules']),approvals,book['version'])
            if action=='approve_exception':
                if role!='business_head':raise w.Forbidden('Only the assigned Business Head can accept risk exceptions.')
                decision=approvals[role]
                if decision.get('price_acceptance') and decision['price_acceptance'].get('pricing_hash')!=signature(price(solution)):
                    raise w.Conflict('The requested prices changed. Finance must request fresh price acceptance.')
                current={t['id']:t['fingerprint'] for t in work if t['waivable']}
                if len(note)<15:raise ValueError('Record acceptance conditions, mitigation and the follow-up owner.')
                if decision.get('design_hash')!=design_hash(solution) or decision.get('rule_version')!=book['version'] or any(current.get(t['id'])!=t['fingerprint'] for t in decision.get('items',[])):raise w.Conflict('The exception scope changed. Request fresh Business Head approval.')
            elif action=='approve':
                if role=='business_head':raise ValueError('Use Accept risk exceptions and record the conditions.')
                remaining=[t for t in work if t['owner']==role and t['blocking'] and t['status']=='open']
                if remaining:raise w.Conflict('Your review has '+str(len(remaining))+' unresolved actions. Open My review actions to resolve or escalate them.')
            approvals=deepcopy(approvals)
            approvals[role]={**approvals[role],'status':'changes_requested' if action=='return' else 'approved','actor':user,'note':note,'decided_at':datetime.now(timezone.utc).isoformat()}
            from .release import approval_binding
            if action!='return':approvals[role].update(approval_binding(solution,book))
            complete=all(a['status']=='approved' for a in approvals.values())
            if complete:
                remaining=[t for t in tasks(solution,checks(solution),evaluate(solution,book['rules']),approvals,book['version']) if t['blocking'] and t['status']=='open']
                if remaining:raise w.Conflict('The quote still has unresolved mandatory findings. Complete their assigned actions before release.')
            status='changes_requested' if action=='return' else ('approved' if complete else 'in_review')
            message=role.replace('_',' ').title()+(' accepted the recorded price / risk exceptions.' if action=='approve_exception' else ' approved its review.' if action=='approve' else ' requested changes.')
        else:raise ValueError('Unsupported opportunity action.')
        if action in ('submit','request_exception','request_price_exception'):
            from .tracking import assign_defaults
            approvals=assign_defaults(cur,org,wid,ident,rev,approvals,user,role)
        cur.execute('UPDATE ntt_deals SET solution=%s,revision=%s,status=%s,approvals=%s,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s',(versions.canonical(solution),rev,status,versions.canonical(approvals),org,wid,ident))
        event(cur,org,wid,ident,rev,user,role,action,{'message':message,'note':note,'solution':solution,'approvals':approvals,'pricebook':price(solution)['pricebook'],'rule_version':book['version'],'lifecycle_state':status})
        from . import jobs
        review_job=jobs.enqueue(cur,org,wid,user,role,'review_dispatch',ident+':'+str(rev),{'deal_id':ident,'revision':rev}) if action=='submit' else None
        result=public_with_tracking(cur,org,wid,load(cur,org,wid,ident),role,rule_store.current(cur,org,wid),user,admin)
    if action=='submit' and review_job:
        result['workflow']='dispatch_pending'
    elif action=='submit':
        try:
            from .workflow import dispatch
            dispatch(user,org,ident,rev)
            result['workflow']='active'
        except Exception:
            result['workflow']='dispatch_pending'
    return result

def chat_text(value):
    if not isinstance(value,str):raise ValueError('Enter a message of 1–1500 characters.')
    value=value.replace('\r\n','\n').replace('\r','\n').strip()
    if not 1<=len(value)<=1500:raise ValueError('Enter a message of 1–1500 characters.')
    if any(ord(c)<32 and c not in ('\n','\t') or ord(c)==127 for c in value):raise ValueError('Remove unsupported control characters from your message.')
    return value


def research(user,org,ident,payload):
    import os, requests
    deal=detail(user,org,ident,payload.get('role'))
    query=chat_text(payload.get('query',''))
    from . import context as knowledge, ai
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager,lock=False)
        active_role,_=access(cur,user,org,wid,payload.get('role'))
        if active_role=='customer':raise w.Forbidden('The solution assistant is available to internal workspace roles.')
        context_query=deal['solution']['brief'] if payload.get('analyze_brief') is True else query
        deal['reference_context']=knowledge.retrieve(cur,org,wid,customer_id=deal['customer_id'],deal_id=ident,query=context_query)
    execution=ai.Scope(user,org,wid,active_role,ident,deal['revision'])
    if payload.get('analyze_brief') is True:
        query='Analyze the full customer brief, capture supplied requirements and propose the next design steps. Ask only about material missing details.'
    if payload.get('kind')=='design':
        from . import guided_choices
        selections=guided_choices.validate(payload.get('guided_choices',{}))
        with w.transaction(user,org) as (cur,manager):
            wid=workspace(cur,user,org,manager,lock=False)
            role,_=access(cur,user,org,wid,payload.get('role'))
        if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required for collaborative design.')
        from .conversation import design
        history=[{'query':e['detail'].get('query'),'message':e['detail'].get('message')} for e in reversed(deal['events']) if e['action']=='conversation']
        result=guided_choices.direct_response(deal['solution'],selections,query,deal['revision']) if payload.get('draft')=='' and payload.get('analyze_brief') is not True else None
        if result is None:
            with ai.bound(execution):
                result=design(query,deal,history,requirement_text=deal['solution']['brief'] if payload.get('analyze_brief') is True else query)
        result['context_sources']=deal['reference_context']['sources']
        result['context_digest']=deal['reference_context']['digest']
        from .conversation import apply_proposal,validate_proposal
        from .migration_journey import apply as capture_journey
        requirement_text=deal['solution']['brief'] if payload.get('analyze_brief') is True else query
        if selections:
            result['proposal']=validate_proposal(guided_choices.proposal(deal['solution'],result['proposal'],selections),deal['solution'])
            result['guided_choices']=selections
        result['requirement_text']=requirement_text
        result['preview_solution']=capture_journey(apply_proposal(deal['solution'],result['proposal']),requirement_text)
    elif payload.get('kind')=='web':
        base=os.getenv('SEARXNG_URL')
        if not base:raise w.Conflict('Public research is not configured.')
        response=requests.get(base.rstrip('/')+'/search',params={'q':query,'format':'json','safesearch':1},timeout=20)
        response.raise_for_status()
        from urllib.parse import urlsplit
        sources=[{'title':str(r.get('title',''))[:300],'url':r['url'],'summary':str(r.get('content',''))[:1200]} for r in response.json().get('results',[])[:8] if urlsplit(r.get('url','')).scheme in ('http','https')]
        result={'message':('Public research gathered. Confirm relevance with the customer before changing requirements.' if sources else 'The search returned no sources. Refine the public search terms or try again later.'),'sources':sources,'query':query}
    else:
        from .intelligence import advise
        if active_role=='customer':
            raise w.Forbidden('The solution assistant is available to internal workspace roles.')
        with w.transaction(user,org) as (cur,manager):
            access(cur,user,org,wid,payload.get('role'))
            cur.execute("SELECT jsonb_build_object('name',solution->'name','brief',solution->'brief','mode',solution->'mode','facts',solution->'facts') FROM ntt_deals WHERE org_id=%s AND workspace_id=%s AND customer_id=%s AND status='approved' AND id<>%s ORDER BY updated_at DESC LIMIT 3",(org,wid,deal['customer_id'],ident))
            approved=[{'solution':row[0]} for row in cur.fetchall()]
        evidence=[e['detail'] for e in deal['events'] if e['action']=='research' and e['detail'].get('sources')][:3]
        with ai.bound(execution):
            result=advise(query,deal,approved,evidence)
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager);role,_=access(cur,user,org,wid,payload.get('role'));current=load(cur,org,wid,ident)
        if payload.get('kind')=='design':
            if current['revision']!=deal['revision']:raise w.Conflict('The solution changed during this conversation. Reload and try again.')
            proposal_id=str(uuid.uuid4())
            cur.execute('INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',(proposal_id,org,wid,ident,current['revision'],user,role,'conversation',versions.canonical(result)))
            result['proposal_id']=proposal_id
        else:event(cur,org,wid,ident,current['revision'],user,role,'research',result)
    return result

def export(user,org,ident,role):
    deal=detail(user,org,ident,role)
    from .targets import forbidden_product
    if deal['solution'].get('platform') in ('vmware','mixed') or any(forbidden_product(n) for n in deal['solution']['nodes']):raise w.Conflict('Choose a supported target and replace retired components before exporting the design.')
    return {'artifact_type':'design_export','is_quote':False,'status':'Draft design export; release and CPQ reconciliation are separate.','deal':deal,'mermaid':mermaid(deal['solution'])}


def intake_preview(user,org,ident,data,filename,requested,target,revision):
    from .intake import parse_rvtools
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager);role,_=access(cur,user,org,wid,requested)
        if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
        deal=load(cur,org,wid,ident)
        if revision!=deal['revision']:raise w.Conflict('The opportunity changed. Reload before importing inventory.')
        result=parse_rvtools(data,target=target,filename=filename)
        event_id=str(uuid.uuid4())
        cur.execute("INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,'intake_preview',%s)",(event_id,org,wid,ident,revision,user,role,versions.canonical(result)))
        return {**result,'intake_id':event_id,'solution_revision':revision}


def migration_preview(user,org,ident,payload):
    from .migration_design import prepare
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager);role,admin=access(cur,user,org,wid,payload.get('role'))
        if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
        deal=load(cur,org,wid,ident)
        if type(payload.get('revision')) is not int or payload['revision']!=deal['revision']:raise w.Conflict('The opportunity changed. Recalculate against the current revision.')
        try:
            candidate,assessment=prepare(deal['solution'],payload.get('options'),actor=user,role='demo_admin' if admin else role,confirmed_at=datetime.now(timezone.utc).isoformat())
        except PermissionError as exc:raise w.Forbidden(str(exc)) from None
        ident_preview=str(uuid.uuid4())
        record={'candidate':candidate,'assessment':assessment,'message':'Migration assessment calculated'}
        cur.execute("INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,'migration_preview',%s)",(ident_preview,org,wid,ident,deal['revision'],user,role,versions.canonical(record)))
        return {'assessment':assessment,'assessment_id':ident_preview,'revision':deal['revision']}


def cost_scenario(user,org,ident,payload):
    from .cost_explorer import calculate
    if set(payload)-{'role','revision','assessment_id','inputs','save'}:
        raise ValueError('Cost scenarios accept financial assumptions only.')
    if 'save' in payload and type(payload['save']) is not bool:
        raise ValueError('Save must be true or false.')
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager);role,_=access(cur,user,org,wid,payload.get('role'))
        if role=='customer':raise w.Forbidden('Internal cost scenarios require a workspace role.')
        deal=load(cur,org,wid,ident)
        if type(payload.get('revision')) is not int or payload['revision']!=deal['revision']:
            raise w.Conflict('The solution changed. Reload before comparing costs.')
        candidate=deal['solution']
        assessment_id=payload.get('assessment_id')
        if assessment_id:
            cur.execute("SELECT revision,detail FROM ntt_events WHERE id=%s AND org_id=%s AND workspace_id=%s AND deal_id=%s AND action='migration_preview'",(w.identity(assessment_id),org,wid,ident))
            row=cur.fetchone()
            if not row or row[0]!=deal['revision']:
                raise w.Conflict('The assessment changed. Recalculate migration before comparing costs.')
            candidate=row[1]['candidate']
        result=calculate(candidate,payload.get('inputs'))
        result.update(revision=deal['revision'],assessment_id=assessment_id,
                      source_fingerprint=candidate.get('migration',{}).get('source_estate',{}).get('fingerprint'))
        if payload.get('save'):
            scenario_id=str(uuid.uuid4())
            record={'scenario':result,'message':'Cost scenario saved: '+result['name']}
            cur.execute("INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,'cost_scenario',%s)",(scenario_id,org,wid,ident,deal['revision'],user,role,versions.canonical(record)))
            result['id']=scenario_id
        return result


def release_deal(user,org,ident,payload):
    from .release import commit
    with w.transaction(user,org) as (cur,manager):
        wid=workspace(cur,user,org,manager);role,_=access(cur,user,org,wid,payload.get('role'))
        deal=load(cur,org,wid,ident);book=rule_store.current(cur,org,wid)
        record=commit(cur,org,wid,deal,book,user,role,payload.get('revision'))
    # The database transaction has completed before any external write is attempted.
    from .cpq import dispatch
    dispatch(user,org,record['id'],{'role':role})
    return detail(user,org,ident,role)


def diagram_export(user,org,ident,role):
    from .diagram import export
    deal=detail(user,org,ident,role)
    return {**export(deal['solution']),'deal_revision':deal['revision'],'is_quote':False}
