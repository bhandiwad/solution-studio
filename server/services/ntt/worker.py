"""Application worker. Runs only within an explicitly configured tenant/workspace."""
import logging
from threading import Event, Thread
from services.platform import workspaces as w
from . import jobs, service, worker_access


class OperationBlocked(ValueError):
    def __init__(self,code):
        self.code=code
        super().__init__(code)


class RetryLater(Exception):
    def __init__(self,message,retry_after=None):
        super().__init__(message)
        self.retry_after=retry_after


def perform(job):
    actor,org,role,payload=job['actor'],job['org'],job['role'],job['payload']
    if job['kind']=='connector_sync':
        from .sync import process
        result=process(job)
        return result,not result['complete']
    if job['kind']=='cpq_delivery':
        from .cpq import dispatch
        result=dispatch(actor,org,payload['release_id'],{'role':role})
        if result.get('status') in ('mismatch','not_configured') or result.get('expired') or result.get('superseded'):
            raise OperationBlocked('cpq_'+('expired' if result.get('expired') else 'superseded' if result.get('superseded') else result['status']))
        if result.get('status')!='reconciled':raise RetryLater('CPQ reconciliation pending.')
        return result,False
    if job['kind']=='review_dispatch':
        from .workflow import dispatch
        with w.transaction(actor,org) as (cur,manager):
            wid=service.workspace(cur,actor,org,manager,lock=False);service.access(cur,actor,org,wid,role)
            deal=service.load(cur,org,wid,payload['deal_id'],lock=False)
            # Review decisions advance the deal revision without starting a new
            # review cycle. The submission revision is stored on every approval.
            if deal['status']!='in_review' or not deal['approvals'] or any(a.get('solution_revision')!=payload['revision'] for a in deal['approvals'].values()):
                return {'superseded':True},False
        dispatch(actor,org,payload['deal_id'],payload['revision'])
        return {'workflow':'active'},False
    if job['kind']=='context_parse':
        from . import context
        with w.transaction(actor,org) as (cur,manager):
            wid,_,_=context.access(cur,actor,org,manager,role)
            doc=context.load(cur,org,wid,payload['document_id'],lock=True)
            if doc['revision']!=payload['revision'] or doc['status'] in ('draft','published','archived'):
                return {'status':doc['status'],'superseded':doc['revision']!=payload['revision']},False
            cur.execute("SELECT 1 FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND id=%s AND claim_id=%s AND status='running' AND lease_until>clock_timestamp() FOR UPDATE",(org,wid,job['id'],job['claim']))
            if not cur.fetchone():raise w.Conflict('Context extraction ownership expired.')
            # Fence a process which was interrupted or lost its worker lease.
            cur.execute("UPDATE ntt_context_documents SET status='processing',updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s",(org,wid,payload['document_id']))
            doc=context.load(cur,org,wid,payload['document_id'])
        context.process(actor,org,payload['document_id'],payload['revision'],role,attempt=doc['updated_at'])
        doc=context.detail(actor,org,payload['document_id'],role)
        if doc['status']=='failed':raise RetryLater('Document extraction failed.')
        return {'document_id':payload['document_id'],'status':doc['status']},False
    if job['kind']=='rfp_analysis':
        from . import rfp
        from datetime import datetime,timezone
        with w.transaction(actor,org) as (cur,manager):
            wid,_,_=rfp.context(cur,actor,org,manager,role,write=True)
            row=rfp.load(cur,org,wid,payload['rfp_id'])
            if row['lease_until'] and row['lease_until']>datetime.now(timezone.utc):
                raise RetryLater('Waiting for the previous analysis lease.',int((row['lease_until']-datetime.now(timezone.utc)).total_seconds())+2)
        result=rfp.step(actor,org,payload['rfp_id'],{'role':role},background=False)
        if result['status']=='failed':raise RetryLater('RFP analysis paused.')
        return {'rfp_id':payload['rfp_id'],'status':result['status']},result['status']!='complete'
    if job['kind']=='rfp_parse':
        from . import rfp,rfp_document
        from services.platform import versions
        ident=payload['rfp_id']
        with w.transaction(actor,org) as (cur,manager):
            wid,_,_=rfp.context(cur,actor,org,manager,role,write=True)
            row=rfp.load(cur,org,wid,ident)
            if not row['document'].get('parse_pending'):return {'rfp_id':ident,'status':'parsed'},False
            cur.execute('SELECT content FROM ntt_rfps WHERE org_id=%s AND workspace_id=%s AND id=%s',(org,wid,ident));raw=bytes(cur.fetchone()[0])
        try:document=rfp_document.parse(raw,row['document']['filename'])
        except Exception:
            with w.transaction(actor,org) as (cur,_):
                cur.execute("SELECT 1 FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND id=%s AND claim_id=%s AND status='running' AND lease_until>clock_timestamp() FOR UPDATE",(org,wid,job['id'],job['claim']))
                if cur.fetchone():
                    cur.execute("UPDATE ntt_rfps SET status='failed',error='Document extraction failed. Review the file or retry in Operations.' WHERE org_id=%s AND workspace_id=%s AND id=%s AND document->>'parse_pending'='true'",(org,wid,ident))
            raise
        for key in ('context_customer_id','context_customer_name'):
            if key in row['document']:document[key]=row['document'][key]
        with w.transaction(actor,org) as (cur,manager):
            rfp.context(cur,actor,org,manager,role,write=True)
            cur.execute("SELECT 1 FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND id=%s AND claim_id=%s AND status='running' AND lease_until>clock_timestamp() FOR UPDATE",(org,wid,job['id'],job['claim']))
            if not cur.fetchone():raise w.Conflict('RFP parsing ownership expired.')
            cur.execute("UPDATE ntt_rfps SET document=%s,status='uploaded',error=NULL,revision=revision+1,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s AND document->>'parse_pending'='true' RETURNING revision",(versions.canonical(document),org,wid,ident))
            changed=cur.fetchone()
            if changed:
                rfp.record(cur,org,wid,ident,changed[0],actor,role,'extracted',{'sha256':document['sha256']})
                jobs.enqueue(cur,org,wid,actor,role,'rfp_analysis',ident+':'+str(changed[0]),{'rfp_id':ident})
        return {'rfp_id':ident,'status':'parsed'},False
    raise ValueError('Unsupported operation.')


def run_once(user, org, *, handler=None, heartbeat=True):
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=False)
        worker_access.authorize(cur,user,org,wid)
        job=jobs.claim(cur,org,wid,user)
    if not job:return False
    stopped=Event()
    def pulse():
        while not stopped.wait(30):
            try:
                with w.transaction(user,org) as (cur,_):
                    worker_access.authorize(cur,user,org,wid)
                    if not jobs.renew(cur,job):return
            except Exception:
                logging.getLogger(__name__).warning('Worker lease renewal failed job=%s',job['id'])
                return
    thread=Thread(target=pulse,daemon=True)
    if heartbeat:thread.start()
    result={};error=None;permanent=False;again=False;retry_after=None
    try:result,again=(handler or perform)(job)
    except RetryLater as exc:
        error=type(exc).__name__;retry_after=exc.retry_after
    except OperationBlocked as exc:
        error=exc.code;permanent=True
    except (w.Forbidden,w.NotFound,ValueError) as exc:
        error=type(exc).__name__;permanent=True
    except Exception as exc:
        error=type(exc).__name__
    finally:
        stopped.set()
        if heartbeat:thread.join(timeout=2)
    with w.transaction(user,org) as (cur,manager):
        service.workspace(cur,user,org,manager,lock=False);worker_access.authorize(cur,user,org,wid)
        jobs.finish(cur,job,user,result,error=error,permanent=permanent,again=again,retry_after=retry_after)
    return True
