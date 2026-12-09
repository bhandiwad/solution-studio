"""Workspace-scoped, resumable RFP assessments and audited reviewer decisions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from copy import deepcopy
import uuid
import logging
from threading import BoundedSemaphore

_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rfp-analysis")
_slots = BoundedSemaphore(4)
from services.platform import workspaces as w, versions
from . import rfp_document, rfp_analysis


def form_text(value, label, limit, minimum=1):
    if isinstance(value, str):
        value = value.replace('\r', ' ').replace('\n', ' ').replace('\t', ' ')
    return w.text(value, label, limit, minimum=minimum)

TABLES = {
    'ntt_rfps': '''CREATE TABLE IF NOT EXISTS ntt_rfps (
      id UUID PRIMARY KEY, org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL,
      document JSONB NOT NULL, content BYTEA NOT NULL, results JSONB NOT NULL DEFAULT '[]',
      decisions JSONB NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 1,
      status TEXT NOT NULL DEFAULT 'uploaded', error TEXT, lease_id UUID, lease_until TIMESTAMPTZ,
      deal_id UUID, created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
      UNIQUE(org_id,workspace_id,id), UNIQUE(org_id,workspace_id,document_hash),
      document_hash TEXT NOT NULL,
      FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id),
      FOREIGN KEY(org_id,workspace_id,deal_id) REFERENCES ntt_deals(org_id,workspace_id,id));''',
    'ntt_rfp_events': '''CREATE TABLE IF NOT EXISTS ntt_rfp_events (
      id UUID PRIMARY KEY, org_id VARCHAR(255) NOT NULL, workspace_id UUID NOT NULL, rfp_id UUID NOT NULL,
      revision INTEGER NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL, action TEXT NOT NULL,
      detail JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
      FOREIGN KEY(org_id,workspace_id,rfp_id) REFERENCES ntt_rfps(org_id,workspace_id,id));
      CREATE INDEX IF NOT EXISTS ntt_rfp_events_scope ON ntt_rfp_events(org_id,workspace_id,rfp_id,created_at);
      DROP TRIGGER IF EXISTS ntt_rfp_events_immutable ON ntt_rfp_events;
      CREATE TRIGGER ntt_rfp_events_immutable BEFORE UPDATE OR DELETE ON ntt_rfp_events FOR EACH ROW EXECUTE FUNCTION platform_version_immutable();'''
}


def context(cur, user, org, manager, requested=None, *, write=False):
    from . import service
    wid = service.workspace(cur,user,org,manager,lock=False)
    role, admin = service.access(cur,user,org,wid,requested)
    if role == 'customer' or write and role not in ('sales','architect'):
        raise w.Forbidden('RFP intake requires Sales or Architect access; internal reviewers can inspect assessments.')
    return wid, role, admin


def load(cur, org, wid, ident, *, lock=False):
    cur.execute('SELECT id,document,results,decisions,revision,status,error,lease_id,lease_until,deal_id,created_at,updated_at FROM ntt_rfps WHERE org_id=%s AND workspace_id=%s AND id=%s'+(' FOR UPDATE' if lock else ''), (org,wid,w.identity(ident)))
    row = cur.fetchone()
    if not row:
        raise w.NotFound('RFP assessment not found.')
    keys = ('id','document','results','decisions','revision','status','error','lease_id','lease_until','deal_id','created_at','updated_at')
    return dict(zip(keys,row))


def record(cur, org, wid, ident, revision, user, role, action, detail):
    cur.execute('INSERT INTO ntt_rfp_events(id,org_id,workspace_id,rfp_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (str(uuid.uuid4()),org,wid,ident,revision,user,role,action,versions.canonical(detail)))


def present(row):
    doc = row['document']
    assessment = rfp_analysis.assess(doc, row['results'], row['decisions'])
    from .agent_activity import combine
    contributions=combine([r['harness'] for r in row['results'] if r.get('harness')])
    return {'id':str(row['id']), 'revision':row['revision'], 'status':row['status'], 'error':row['error'],
            'deal_id':str(row['deal_id']) if row['deal_id'] else None,
            'document':{k:v for k,v in doc.items() if k not in ('units','chunks')},
            'progress':{'completed':len(row['results']), 'total':len(doc['chunks'])},
            'specialists':[{'name':name,'status':'complete' if row['status']=='complete' else 'pending'} for name in ('Technical & serviceability','Commercial & eligibility','Legal & delivery')] if any(r.get('harness') for r in row['results']) else [],
            'agent_contributions':contributions, 'context_customer_id':doc.get('context_customer_id'), 'context_customer_name':doc.get('context_customer_name'),
            'agent_runs':[r['harness'] for r in row['results'] if r.get('harness')],
            'assessment':assessment, 'created_at':row['created_at'].isoformat(), 'updated_at':row['updated_at'].isoformat()}


def listing(user, org, requested=None):
    with w.transaction(user,org) as (cur,manager):
        wid,role,_ = context(cur,user,org,manager,requested)
        cur.execute("SELECT id,document->>'filename',document->>'page_count',status,revision,deal_id,created_at,updated_at,jsonb_array_length(results),jsonb_array_length(document->'chunks') FROM ntt_rfps WHERE org_id=%s AND workspace_id=%s ORDER BY updated_at DESC LIMIT 100",(org,wid))
        return {'items':[{'id':str(r[0]),'filename':r[1],'pages':int(r[2]) if r[2] else None,'status':r[3], 'revision':r[4], 'deal_id':str(r[5]) if r[5] else None,
                          'created_at':r[6].isoformat(),'updated_at':r[7].isoformat(),'completed':r[8],'total':r[9]} for r in cur.fetchall()]}


def detail(user, org, ident, requested=None):
    with w.transaction(user,org) as (cur,manager):
        wid,role,_ = context(cur,user,org,manager,requested)
        row = load(cur,org,wid,ident)
        cur.execute('SELECT role,name FROM ntt_review_personas WHERE org_id=%s AND workspace_id=%s AND enabled=true',(org,wid))
        owners=dict(cur.fetchall())
        cur.execute('SELECT actor,role,action,detail,created_at FROM ntt_rfp_events WHERE org_id=%s AND workspace_id=%s AND rfp_id=%s ORDER BY created_at DESC LIMIT 50',(org,wid,ident))
        history=[{'actor':r[0],'role':r[1],'action':r[2],'detail':r[3],'at':r[4].isoformat()} for r in cur.fetchall()]
    return {**present(row),'history':history,'owners':owners}


def upload(user, org, data, filename, requested=None, customer_id=None):
    with w.transaction(user,org) as (cur,manager):
        wid,_,_=context(cur,user,org,manager,requested,write=True)
        from .accounts import get as customer_record
        customer=customer_record(cur,org,wid,customer_id) if customer_id else None
        from . import jobs
        durable=jobs.installed(cur)
    if durable:
        from pathlib import PurePath
        from hashlib import sha256
        if not data or len(data)>rfp_document.MAX_BYTES or PurePath(filename).suffix.lower() not in ('.pdf','.docx'):
            raise ValueError('Choose a PDF or DOCX up to 12 MB.')
        doc={'filename':PurePath(filename).name[:200],'sha256':sha256(data).hexdigest(),'page_count':None,
             'units':[],'chunks':[],'issues':[{'location':'Document','message':'Extraction pending'}],'parse_pending':True}
    else:doc = rfp_document.parse(data, filename)
    if customer:doc.update(context_customer_id=customer['id'],context_customer_name=customer['name'])
    from hashlib import sha256
    upload_key=sha256((doc['sha256']+'|'+customer_id).encode()).hexdigest() if customer_id else doc['sha256']
    ident = str(uuid.uuid4())
    with w.transaction(user,org) as (cur,manager):
        wid,role,_ = context(cur,user,org,manager,requested,write=True)
        cur.execute('INSERT INTO ntt_rfps(id,org_id,workspace_id,document,content,created_by,document_hash) VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(org_id,workspace_id,document_hash) DO NOTHING RETURNING id',
                    (ident,org,wid,versions.canonical(doc),data,user,upload_key))
        if cur.fetchone():
            record(cur,org,wid,ident,1,user,role,'uploaded',{'filename':doc['filename'],'sha256':doc['sha256'],'pages':doc['page_count']})
        else:
            cur.execute('SELECT id FROM ntt_rfps WHERE org_id=%s AND workspace_id=%s AND document_hash=%s',(org,wid,upload_key))
            ident=str(cur.fetchone()[0])
        row = load(cur,org,wid,ident)
        if durable and row['document'].get('parse_pending'):
            jobs.enqueue(cur,org,wid,user,role,'rfp_parse',str(ident),{'rfp_id':str(ident)})
    return present(row)


def step(user, org, ident, payload, *, extractor=None, background=False):
    """One bounded batch, committed progress, lease protection and safe retry.

    No connection is held while calling the provider. A refreshed browser can
    resume completed batches; abandoned requests can resume after lease expiry.
    """
    with w.transaction(user,org) as (cur,manager):
        wid,role,_ = context(cur,user,org,manager,payload.get('role'),write=True)
        row = load(cur,org,wid,ident,lock=True)
        if row['status']=='complete':
            return present(row)
        from . import jobs
        if row['document'].get('parse_pending'):
            return {**present(row),'status':'analysing' if not row['error'] else 'failed'}
        if background and jobs.installed(cur):
            cur.execute("SELECT id FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND kind='rfp_analysis' AND payload->>'rfp_id'=%s AND status IN ('queued','running','retry') ORDER BY created_at DESC LIMIT 1",(org,wid,str(ident)))
            active=cur.fetchone()
            job_id=str(active[0]) if active else jobs.enqueue(cur,org,wid,user,role,'rfp_analysis',str(ident)+':'+str(row['revision']),{'rfp_id':str(ident)})
            return {**present(row),'job_id':job_id,'status':'analysing'}
        if row['lease_until'] and row['lease_until'] > datetime.now(timezone.utc):
            if background:return present(row)
            raise w.Conflict('This RFP is already being analysed. Refresh its progress shortly.')
        start = len(row['results'])
        chunks = row['document']['chunks'][start:start+2]
        if not chunks:
            raise w.Conflict('No remaining sections. Refresh the assessment.')
        lease = str(uuid.uuid4())
        cur.execute("UPDATE ntt_rfps SET lease_id=%s,lease_until=%s,status='analysing',error=NULL,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s",
                    (lease,datetime.now(timezone.utc)+timedelta(seconds=660),org,wid,ident))
    if background:
        if not _slots.acquire(blocking=False):
            with w.transaction(user,org) as (cur,_):
                cur.execute("UPDATE ntt_rfps SET status='uploaded',lease_id=NULL,lease_until=NULL WHERE org_id=%s AND workspace_id=%s AND id=%s AND lease_id=%s",(org,wid,ident,lease))
            raise w.Conflict('Analysis capacity is busy. Resume shortly; your progress is saved.')
        def run():
            try:
                _analyse_batch(user,org,ident,payload,row,wid,role,lease,chunks,extractor)
            except Exception as exc:
                logging.getLogger(__name__).warning('RFP background task stopped error_type=%s',type(exc).__name__)
                with w.transaction(user,org) as (cur,_):
                    cur.execute("UPDATE ntt_rfps SET status='failed',error='Analysis paused. Resume to retry this section.',lease_id=NULL,lease_until=NULL WHERE org_id=%s AND workspace_id=%s AND id=%s AND lease_id=%s",(org,wid,ident,lease))
            finally:
                _slots.release()
        _workers.submit(run)
        row.update(status='analysing',error=None)
        return present(row)
    return _analyse_batch(user,org,ident,payload,row,wid,role,lease,chunks,extractor)


def _analyse_batch(user,org,ident,payload,row,wid,role,lease,chunks,extractor):
    lookup = {u['id']:u for u in row['document']['units']}
    from . import context as knowledge
    with w.transaction(user,org) as (cur,manager):
        context(cur,user,org,manager,payload.get('role'))
        references=knowledge.retrieve(cur,org,wid,customer_id=row['document'].get('context_customer_id'),query=' '.join(lookup[key]['text'] for chunk in chunks for key in chunk))
    completed, error = [], None
    try:
        from . import ai
        execution=ai.Scope(user,org,wid,role,ident,row['revision'])
        def extract_chunk(chunk):
            with ai.bound(execution):
                return extractor([lookup[key] for key in chunk]) if extractor else rfp_analysis.extract([lookup[key] for key in chunk],reference_context=references)
        with ThreadPoolExecutor(max_workers=2,thread_name_prefix='rfp-extract') as executor:
            futures = [executor.submit(extract_chunk,chunk) for chunk in chunks]
            for future in futures:
                completed.append(future.result())
    except Exception as exc:
        logging.getLogger(__name__).warning('RFP section failed error_type=%s',type(exc).__name__)
        error = str(exc) if isinstance(exc,ValueError) else 'Analysis could not complete this section. Check the model connection and resume.'
    with w.transaction(user,org) as (cur,manager):
        current_wid,current_role,_ = context(cur,user,org,manager,payload.get('role'),write=True)
        current = load(cur,org,current_wid,ident,lock=True)
        if str(current['lease_id']) != lease:
            raise w.Conflict('A newer analysis attempt owns this section. Refresh the assessment.')
        results = row['results'] + completed
        status = 'failed' if error else 'complete' if len(results)==len(row['document']['chunks']) else 'uploaded'
        revision = current['revision']+1
        cur.execute('UPDATE ntt_rfps SET results=%s,status=%s,error=%s,revision=%s,lease_id=NULL,lease_until=NULL,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s',
                    (versions.canonical(results),status,error,revision,org,current_wid,ident))
        record(cur,org,current_wid,ident,revision,user,current_role,'analysed',{'completed':len(results),'total':len(row['document']['chunks']),'status':status,'version':rfp_analysis.VERSION})
        current = load(cur,org,current_wid,ident)
    return present(current)


def decide(user, org, ident, payload):
    with w.transaction(user,org) as (cur,manager):
        wid,role,admin = context(cur,user,org,manager,payload.get('role'))
        row = load(cur,org,wid,ident,lock=True)
        if payload.get('revision') != row['revision']:
            raise w.Conflict('The assessment changed. Reload before recording a decision.')
        if row['status'] != 'complete':
            raise w.Conflict('Complete document analysis before recording decisions.')
        clause = next((c for c in present(row)['assessment']['clauses'] if c['id']==payload.get('clause_id')),None)
        if not clause:
            raise ValueError('Choose a source clause.')
        kind = payload.get('kind')
        if kind not in ('evidence','amendment','risk','reopen'):
            raise ValueError('Choose evidence, customer amendment, risk acceptance or reopen.')
        if kind=='risk':
            if role!='business_head' or clause['mandatory']:
                raise w.Forbidden('Only Business Head may accept a non-mandatory risk. Mandatory conditions require evidence or a customer amendment.')
        elif role!=clause['owner']:
            raise w.Forbidden('Switch to the assigned reviewer role to record this decision.')
        if kind=='evidence' and clause['status']=='gap' and clause['tag'] in ('vmware_target','deadline'):
            raise ValueError('A contradicted requirement needs a customer amendment; a note cannot make the supported target satisfy it.')
        note = form_text(payload.get('note'),'Review note',2000,minimum=15)
        reference = w.text(payload.get('reference',''),'Evidence reference',1000,minimum=0 if kind=='reopen' else 8)
        decisions = deepcopy(row['decisions'])
        if kind=='reopen':
            decisions.pop(clause['id'],None)
        else:
            decisions[clause['id']]={'kind':kind,'note':note,'reference':reference,'actor':user,'role':role,'at':datetime.now(timezone.utc).isoformat()}
        revision=row['revision']+1
        cur.execute('UPDATE ntt_rfps SET decisions=%s,revision=%s,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s',
                    (versions.canonical(decisions),revision,org,wid,ident))
        record(cur,org,wid,ident,revision,user,role,'decision',{'clause_id':clause['id'],'kind':kind,'note':note,'reference':reference})
        result=load(cur,org,wid,ident)
        if row['deal_id']:
            from . import service, rfp_handover
            deal=service.load(cur,org,wid,str(row['deal_id']))
            if deal['status'] not in ('draft','in_review','changes_requested'):
                raise w.Conflict('This solution has reached approval or release. Create a new bid revision before changing its RFP decisions.')
            solution=deal['solution'];solution['rfp']=rfp_handover.snapshot(result)
            next_revision=deal['revision']+1
            cur.execute("UPDATE ntt_deals SET solution=%s,revision=%s,status='draft',approvals='{}',updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s",
                        (versions.canonical(solution),next_revision,org,wid,row['deal_id']))
            service.event(cur,org,wid,str(row['deal_id']),next_revision,user,role,'revised',{'message':'RFP review updated; solution approvals reset','rfp_id':ident,'rfp_revision':revision})
    return present(result)


def source(user, org, ident, unit_id, requested=None):
    with w.transaction(user,org) as (cur,manager):
        wid,role,_=context(cur,user,org,manager,requested)
        row=load(cur,org,wid,ident)
    unit=next((u for u in row['document']['units'] if u['id']==unit_id),None)
    if not unit:
        raise w.NotFound('Source section not found.')
    return unit


def chat(user, org, ident, payload):
    row=detail(user,org,ident,payload.get('role'))
    if row['status']!='complete':
        raise w.Conflict('Complete the document analysis before asking the analyst.')
    question=form_text(payload.get('question'),'Question',1500,minimum=1)
    from . import ai, context as knowledge
    with w.transaction(user,org) as (cur,manager):
        wid,role,_=context(cur,user,org,manager,payload.get('role'))
        row['assessment']['reference_context']=knowledge.retrieve(cur,org,wid,customer_id=row.get('context_customer_id'),query=question)
    try:
        with ai.bound(ai.Scope(user,org,wid,role,ident,row['revision'])):
            result=rfp_analysis.answer(question,row['assessment'])
    except ValueError:raise
    except Exception:raise w.Conflict('The analyst could not answer. Check the model connection and retry.') from None
    with w.transaction(user,org) as (cur,manager):
        wid,role,_=context(cur,user,org,manager,payload.get('role'))
        record(cur,org,wid,ident,row['revision'],user,role,'question',{'question':question,**result})
    return result


def handover(user, org, ident, payload, *, apply=False):
    from . import service, rule_store, rfp_handover
    from .domain import price, checks
    with w.transaction(user,org) as (cur,manager):
        wid,role,admin=context(cur,user,org,manager,payload.get('role'),write=True)
        row=load(cur,org,wid,ident,lock=apply)
        if row['deal_id']:
            return {'deal_id':str(row['deal_id'])}
        if payload.get('revision')!=row['revision']:
            raise w.Conflict('The RFP assessment changed. Refresh the handover preview.')
        solution=rfp_handover.build(row)
        if not apply:
            return {'solution':solution,'pricing':price(solution),'checks':checks(solution),
                    'next':'Import inventory' if solution['rfp']['project_type']=='migration' else 'Confirm scope & sizing'}
        deal_id=str(uuid.uuid4());customer_id=row['document'].get('context_customer_id') or 'rfp:'+ident
        if row['document'].get('context_customer_id'):
            from .accounts import get as customer_record
            solution['customer_profile']=customer_record(cur,org,wid,customer_id)
        cur.execute('INSERT INTO ntt_deals(id,org_id,workspace_id,customer_id,solution,created_by) VALUES(%s,%s,%s,%s,%s,%s)',
                    (deal_id,org,wid,customer_id,versions.canonical(solution),user))
        service.event(cur,org,wid,deal_id,1,user,role,'created',{'message':'Solution created from RFP assessment','rfp_id':ident,'rfp_revision':row['revision'],'source_sha256':row['document']['sha256'],'solution':solution})
        cur.execute('UPDATE ntt_rfps SET deal_id=%s,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s',(deal_id,org,wid,ident))
        record(cur,org,wid,ident,row['revision'],user,role,'handover',{'deal_id':deal_id,'source_sha256':row['document']['sha256']})
    return {'deal_id':deal_id}
