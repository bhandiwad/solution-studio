from flask import Blueprint, request, jsonify, g
from time import perf_counter
from werkzeug.exceptions import RequestEntityTooLarge
from utils.auth.rbac_decorators import require_permission
from utils.auth.stateless_auth import get_org_id_from_request
from services.platform import workspaces as w
from services.ntt import service

ntt_bp=Blueprint('ntt',__name__,url_prefix='/ntt')
JSON_REQUEST_LIMIT=200000
# A canvas save round-trips the bounded graph plus immutable intake/assessment evidence.
SOLUTION_REQUEST_LIMIT=4*1024*1024

@ntt_bp.before_request
def begin_timing():
    g.ntt_request_started=perf_counter()

@ntt_bp.after_request
def finish_timing(response):
    started=getattr(g,'ntt_request_started',None)
    if started is not None:
        response.headers.add('Server-Timing',f'ntt;dur={(perf_counter()-started)*1000:.1f}')
    return response

def respond(fn):
    try:return jsonify(fn())
    except w.Forbidden as e:return jsonify(error=str(e)),403
    except w.NotFound as e:return jsonify(error=str(e)),404
    except w.Conflict as e:return jsonify(error=str(e)),409
    except RequestEntityTooLarge:return jsonify(error='Upload exceeds the allowed request size.'),413
    except ValueError as e:return jsonify(error=str(e)),400

def body(limit=JSON_REQUEST_LIMIT):
    # Read one sentinel byte: a capped chunked stream can otherwise truncate after
    # a valid JSON object and silently accept its oversized trailing whitespace.
    request.max_content_length=limit+1
    if request.content_length is not None and request.content_length>limit:raise RequestEntityTooLarge()
    # This also bounds chunked WSGI streams before JSON decoding, without trusting a length header.
    raw=request.get_data(cache=True)
    if len(raw)>limit:raise RequestEntityTooLarge()
    data=request.get_json(silent=True)
    if not isinstance(data,dict):raise ValueError('Send a JSON object.')
    return data

@ntt_bp.get('')
@require_permission('platform','read')
def snapshot(user_id):return respond(lambda:service.snapshot(user_id,get_org_id_from_request(),request.args.get('role')))

@ntt_bp.post('/setup')
@require_permission('platform','manage_workspaces')
def setup(user_id):return respond(lambda:service.bootstrap(user_id,get_org_id_from_request()))

@ntt_bp.post('/deals')
@require_permission('platform','read')
def create(user_id):return respond(lambda:service.create(user_id,get_org_id_from_request(),body()))

@ntt_bp.get('/deals/<ident>')
@require_permission('platform','read')
def detail(user_id,ident):return respond(lambda:service.detail(user_id,get_org_id_from_request(),ident,request.args.get('role')))

@ntt_bp.post('/deals/<ident>')
@require_permission('platform','read')
def update(user_id,ident):return respond(lambda:service.mutate(user_id,get_org_id_from_request(),ident,body(SOLUTION_REQUEST_LIMIT)))

@ntt_bp.post('/deals/<ident>/review-assignment')
@require_permission('platform','read')
def review_assignment(user_id,ident):
    from services.ntt.tracking import assign
    return respond(lambda:assign(user_id,get_org_id_from_request(),ident,body()))

@ntt_bp.post('/deals/<ident>/research')
@require_permission('platform','read')
def research(user_id,ident):return respond(lambda:service.research(user_id,get_org_id_from_request(),ident,body()))

@ntt_bp.get('/deals/<ident>/export')
@require_permission('platform','read')
def export(user_id,ident):return respond(lambda:service.export(user_id,get_org_id_from_request(),ident,request.args.get('role')))

@ntt_bp.post('/rules')
@require_permission('platform','read')
def save_rule(user_id):
    from services.ntt import rule_store
    return respond(lambda:rule_store.save(user_id,get_org_id_from_request(),body()))


@ntt_bp.route('/context', methods=['GET', 'POST'])
@require_permission('platform','read')
def context_library(user_id):
    from services.ntt import context
    def run():
        if request.method=='GET':
            return context.listing(user_id,get_org_id_from_request(),request.args)
        request.max_content_length=context.MAX_BYTES+65536
        request.max_form_memory_size=256*1024
        request.max_form_parts=12
        upload=request.files.get('file')
        if upload is None:raise ValueError('Choose a context document.')
        return context.upload(user_id,get_org_id_from_request(),upload.read(context.MAX_BYTES+1),upload.filename or '',request.form)
    return respond(run)


@ntt_bp.route('/context/<ident>', methods=['GET', 'POST'])
@require_permission('platform','read')
def context_document(user_id,ident):
    from services.ntt import context
    return respond(lambda:context.detail(user_id,get_org_id_from_request(),ident,request.args.get('role')) if request.method=='GET'
                   else context.mutate(user_id,get_org_id_from_request(),ident,body()))

@ntt_bp.get('/rules/drafts')
@require_permission('platform','read')
def rule_drafts(user_id):
    from services.ntt import rule_drafts as drafts
    return respond(lambda:drafts.listing(user_id,get_org_id_from_request(),request.args.get('role')))


@ntt_bp.post('/deals/<ident>/dependencies')
@require_permission('platform','read')
def dependency_preview(user_id,ident):
    def preview():
        from services.ntt.builder import dependency_plan
        payload=body()
        deal=service.detail(user_id,get_org_id_from_request(),ident,payload.get('role'))
        return dependency_plan(deal['solution'],payload.get('template_sku'))
    return respond(preview)


@ntt_bp.post('/deals/<ident>/architecture-plan')
@require_permission('platform','read')
def architecture_preview(user_id,ident):
    def preview():
        from services.ntt.topology import plan
        payload=body()
        deal=service.detail(user_id,get_org_id_from_request(),ident,payload.get('role'))
        state=service.snapshot(user_id,get_org_id_from_request(),payload.get('role'))
        if state['role'] not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
        if payload.get('revision')!=deal['revision']:raise w.Conflict('The solution changed. Reload before planning its architecture.')
        return {'solution':plan(deal['solution'],include_recovery=any(n['sku']=='dr' for n in deal['solution']['nodes']) or bool(deal['solution'].get('recovery_region')))}
    return respond(preview)

@ntt_bp.post('/voice')
@require_permission('platform','read')
def voice_input(user_id):
    def run():
        from services.ntt import voice
        from services.platform import workspaces as w
        request.max_content_length=voice.MAX_AUDIO+8192
        request.max_form_memory_size=256*1024
        request.max_form_parts=3
        if request.content_length is not None and request.content_length>request.max_content_length:raise RequestEntityTooLarge()
        with w.transaction(user_id,get_org_id_from_request()) as (cur,manager):
            wid=service.workspace(cur,user_id,get_org_id_from_request(),manager)
            role,_=service.access(cur,user_id,get_org_id_from_request(),wid,request.form.get('role'))
            if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
        audio=request.files.get('audio')
        if not audio:raise ValueError('Provide a recorded audio clip.')
        return voice.transcribe(audio.read(voice.MAX_AUDIO+1),audio.mimetype)
    return respond(run)

@ntt_bp.route('/customers',methods=['GET','POST'])
@require_permission('platform','read')
def customers(user_id):
    from services.ntt.accounts import manage
    return respond(lambda:manage(user_id,get_org_id_from_request(),body() if request.method=='POST' else None,request.args.get('role')))

@ntt_bp.route('/connections',methods=['GET','POST'])
@require_permission('platform','read')
def connections(user_id):
    from services.ntt.connectors import manage
    return respond(lambda:manage(user_id,get_org_id_from_request(),body() if request.method=='POST' else None,request.args.get('role')))

@ntt_bp.post('/connections/preview')
@require_permission('platform','read')
def connection_preview(user_id):
    from services.ntt.connectors import preview_records
    return respond(lambda:preview_records(user_id,get_org_id_from_request(),body()))

@ntt_bp.post('/connections/sync')
@require_permission('platform','read')
def connection_sync(user_id):
    from services.ntt.sync import enqueue
    return respond(lambda:enqueue(user_id,get_org_id_from_request(),body()))

@ntt_bp.get('/connections/snapshots')
@require_permission('platform','read')
def connection_snapshots(user_id):
    from services.ntt.sync import listing
    return respond(lambda:listing(user_id,get_org_id_from_request(),request.args.get('role')))

@ntt_bp.post('/connections/customer-mapping')
@require_permission('platform','read')
def connection_customer_mapping(user_id):
    from services.ntt.sync import map_customer
    return respond(lambda:map_customer(user_id,get_org_id_from_request(),body()))

@ntt_bp.route('/connections/accounts',methods=['GET','POST'])
@require_permission('platform','read')
def connection_accounts(user_id):
    from services.ntt.sync import crm_accounts
    return respond(lambda:crm_accounts(user_id,get_org_id_from_request(),request.args.get('role'),body() if request.method=='POST' else None))

@ntt_bp.post('/connections/inventory-preview')
@require_permission('platform','read')
def connection_inventory_preview(user_id):
    from services.ntt.sync import inventory_preview
    return respond(lambda:inventory_preview(user_id,get_org_id_from_request(),body()))

@ntt_bp.route('/operations',methods=['GET','POST'])
@require_permission('platform','read')
def operations(user_id):
    from services.ntt.jobs import manage
    return respond(lambda:manage(user_id,get_org_id_from_request(),request.args.get('role'),body() if request.method=='POST' else None))

@ntt_bp.get('/monitoring')
@require_permission('platform','read')
def monitoring(user_id):
    from services.ntt.monitoring import report
    return respond(lambda:report(user_id,get_org_id_from_request(),request.args.get('role')))

@ntt_bp.get('/readiness')
@require_permission('platform','read')
def readiness(user_id):
    from services.ntt.readiness import report
    return respond(lambda:report(user_id,get_org_id_from_request(),request.args.get('role')))

@ntt_bp.post('/connections/test')
@require_permission('platform','read')
def connection_test(user_id):
    from services.ntt.connectors import test_read
    return respond(lambda:test_read(user_id,get_org_id_from_request(),body()))


@ntt_bp.post('/templates/preview')
@require_permission('platform','read')
def template_preview(user_id):
    def run():
        from services.ntt import blueprints
        from services.ntt.domain import price, checks
        payload=body();org=get_org_id_from_request()
        with w.transaction(user_id,org) as (cur,manager):
            wid=service.workspace(cur,user_id,org,manager);role,_=service.access(cur,user_id,org,wid,payload.get('role'))
            if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
            from services.ntt.accounts import get as customer_record
            customer=customer_record(cur,org,wid,payload.get('customer_id'))
        solution=blueprints.build(payload.get('template_id'),payload.get('template_version'),payload['customer_id'],payload.get('name'),payload.get('parameters'))
        from services.ntt.design import compile_solution
        if payload.get('target'):solution['platform']=payload['target']
        if solution['mode']=='dedicated' and solution.get('platform')=='openshift_virtualization':solution.setdefault('management',{})['profile']='ntt_dpc'
        solution=compile_solution(solution)
        solution['discount']=customer['discount']
        solution['customer_profile']=customer
        from services.ntt.catalog import catalog
        return {'solution':solution,'pricing':price(solution),'checks':checks(solution),'catalog':catalog(role!='customer',solution.get('pricebook'))}
    return respond(run)


@ntt_bp.post('/deals/<ident>/intake')
@require_permission('platform','read')
def intake(user_id,ident):
    def run():
        from services.ntt.intake import MAX_BYTES
        # Bound multipart parsing even when the authenticated proxy streams chunked input.
        request.max_content_length=MAX_BYTES+65536
        request.max_form_memory_size=256*1024
        request.max_form_parts=10
        if request.content_length is not None and request.content_length>request.max_content_length:raise RequestEntityTooLarge()
        upload=request.files.get('file')
        if upload is None:raise ValueError('Choose an RVTools .xlsx workbook.')
        try:revision=int(request.form.get('revision',''))
        except ValueError:raise ValueError('Current solution revision is required.')
        return service.intake_preview(user_id,get_org_id_from_request(),ident,upload.read(MAX_BYTES+1),upload.filename or '',request.form.get('role'),request.form.get('target'),revision)
    return respond(run)


@ntt_bp.post('/deals/<ident>/release')
@require_permission('platform','read')
def release_deal(user_id,ident):
    return respond(lambda:service.release_deal(user_id,get_org_id_from_request(),ident,body()))


@ntt_bp.post('/deals/<ident>/migration/assess')
@require_permission('platform','read')
def migration_assessment(user_id,ident):
    return respond(lambda:service.migration_preview(user_id,get_org_id_from_request(),ident,body()))


@ntt_bp.post('/releases/<ident>/cpq')
@require_permission('platform','read')
def reconcile_cpq(user_id,ident):
    from services.ntt.cpq import dispatch
    return respond(lambda:dispatch(user_id,get_org_id_from_request(),ident,body()))


@ntt_bp.post('/deals/<ident>/cost-scenarios')
@require_permission('platform','read')
def cost_scenario(user_id,ident):
    return respond(lambda:service.cost_scenario(user_id,get_org_id_from_request(),ident,body()))


@ntt_bp.get('/deals/<ident>/proposal')
@require_permission('platform','read')
def proposal_document(user_id,ident):
    def run():
        from services.ntt.proposal import build,export_html
        deal=service.detail(user_id,get_org_id_from_request(),ident,request.args.get('role'))
        file_format=request.args.get('format')
        if file_format in ('pdf','docx'):
            from services.ntt.proposal_files import export
            return export(deal,file_format)
        if file_format not in (None,'html','json'):raise ValueError('Choose PDF, Word or HTML export.')
        return export_html(deal) if file_format=='html' else {'document':build(deal)}
    return respond(run)


@ntt_bp.post('/deals/<ident>/billing-delta')
@require_permission('platform','read')
def billing_delta(user_id,ident):
    from services.ntt.billing_delta import preview
    return respond(lambda:preview(user_id,get_org_id_from_request(),ident,body()))


@ntt_bp.get('/deals/<ident>/diagram')
@require_permission('platform','read')
def diagram(user_id,ident):
    return respond(lambda:service.diagram_export(user_id,get_org_id_from_request(),ident,request.args.get('role')))


@ntt_bp.route('/rfps',methods=['GET','POST'])
@require_permission('platform','read')
def rfp_intake(user_id):
    from services.ntt import rfp, rfp_document
    def run():
        org=get_org_id_from_request()
        if request.method=='GET':return rfp.listing(user_id,org,request.args.get('role'))
        request.max_content_length=rfp_document.MAX_BYTES+65536
        # Multipart decoder also buffers file boundaries; leave room above its 64 KiB read size.
        request.max_form_memory_size=256*1024
        request.max_form_parts=5
        if request.content_length is not None and request.content_length>request.max_content_length:raise RequestEntityTooLarge()
        file=request.files.get('file')
        if file is None:raise ValueError('Choose an RFP in PDF or DOCX format.')
        return rfp.upload(user_id,org,file.read(rfp_document.MAX_BYTES+1),file.filename or '',request.form.get('role'),request.form.get('customer_id') or None)
    return respond(run)


@ntt_bp.get('/rfps/<ident>')
@require_permission('platform','read')
def rfp_detail(user_id,ident):
    from services.ntt import rfp
    return respond(lambda:rfp.detail(user_id,get_org_id_from_request(),ident,request.args.get('role')))


@ntt_bp.post('/rfps/<ident>/<action>')
@require_permission('platform','read')
def rfp_action(user_id,ident,action):
    from services.ntt import rfp
    def run():
        payload=body();org=get_org_id_from_request()
        if action=='step':return rfp.step(user_id,org,ident,payload,background=True)
        if action=='decision':return rfp.decide(user_id,org,ident,payload)
        if action=='chat':return rfp.chat(user_id,org,ident,payload)
        if action in ('preview','handover'):return rfp.handover(user_id,org,ident,payload,apply=action=='handover')
        raise w.NotFound('Unknown RFP action.')
    return respond(run)


@ntt_bp.get('/rfps/<ident>/source/<unit_id>')
@require_permission('platform','read')
def rfp_source(user_id,ident,unit_id):
    from services.ntt import rfp
    return respond(lambda:rfp.source(user_id,get_org_id_from_request(),ident,unit_id,request.args.get('role')))


@ntt_bp.get('/ai-audit')
@require_permission('platform','read')
def ai_audit_list(user_id):
    from services.ntt.ai_audit import listing
    return respond(lambda:listing(user_id,get_org_id_from_request(),request.args))


@ntt_bp.get('/ai-audit/<ident>')
@require_permission('platform','read')
def ai_audit_detail(user_id,ident):
    from services.ntt.ai_audit import detail
    return respond(lambda:detail(user_id,get_org_id_from_request(),ident,request.args.get('role')))


@ntt_bp.get('/ai-audit/<ident>/calls/<call_id>')
@require_permission('platform','read')
def ai_audit_call(user_id,ident,call_id):
    from services.ntt.ai_audit import detail
    return respond(lambda:detail(user_id,get_org_id_from_request(),ident,request.args.get('role'),call_id))


@ntt_bp.post('/deals/<ident>/architecture-review')
@require_permission('platform','read')
def architecture_review(user_id,ident):
    from services.ntt.architecture_judge import review
    return respond(lambda:review(user_id,get_org_id_from_request(),ident,body()))
