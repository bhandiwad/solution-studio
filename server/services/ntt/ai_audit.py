"""Scoped access to actual harness receipts. Never return private reasoning state."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from types import SimpleNamespace
from uuid import UUID, uuid5, NAMESPACE_URL
from sqlalchemy import text
from services.platform import workspaces as w

PURPOSES={'design','solution-advice','rfp-extraction','rfp-advice','architecture-review'}
SECRET=re.compile(r'(?i)(?:sk-(?:or-v1-)?[a-z0-9_-]{20,}|gh[pousr]_[a-z0-9]{20,}|Bearer\s+[a-z0-9._~+/-]{12,}|(\b(?:api[_ -]?key|password|access_token|refresh_token|authorization)\b["\s]*[:=]["\s]*)([^\s,}"\']+))')


def redact(value):
    if isinstance(value,str):return SECRET.sub(lambda m:(m.group(1) or '')+'[REDACTED]',value)
    if isinstance(value,list):return [redact(v) for v in value]
    if isinstance(value,dict):return {k:('[REDACTED]' if re.sub(r'[^a-z]','',k.lower()) in {'password','apikey','xapikey','authorization','accesstoken','refreshtoken','clientsecret'} else redact(v)) for k,v in value.items()}
    return value


def recorder(store,session_id):
    def record(kind,data):
        if kind not in ('request','response','failure'):raise ValueError('Invalid model audit event.')
        encoded=json.dumps(data,ensure_ascii=False,sort_keys=True)
        if len(encoded.encode())>750_000:raise ValueError('The model request exceeds the audit capture limit.')
        with store.transaction() as conn:
            row=store.get(session_id,conn,lock=True)
            call_id=str(row['state']['run']['id'])+':'+str(row['state']['run']['steps'])
            safe=redact(data)
            store.save(conn,row,'ntt.model.'+kind,'runtime',{
                **safe,'call_id':call_id,'payload_digest':hashlib.sha256(encoded.encode()).hexdigest(),
                'redacted':safe!=data})
            return call_id
    return record


@contextmanager
def authorized(user,org,requested):
    from . import service,ai
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=False)
        role,admin=service.access(cur,user,org,wid,requested)
        if not (admin or role=='architect'):raise w.Forbidden('AI audit requires a workspace administrator or architect.')
    from pandita_harness.agent.storage import Store
    store=Store(ai.engine(),SimpleNamespace(tenant_id=uuid5(NAMESPACE_URL,'ntt-org:'+org),workspace_id=UUID(wid)))
    yield store


def _subject_names(user,org,subjects):
    ids=[s for s in set(subjects) if s]
    if not ids:return {}
    valid=[]
    for ident in ids:
        try:valid.append(str(UUID(str(ident))))
        except (TypeError,ValueError):continue
    if not valid:return {}
    from . import service,catalog
    resolved={}
    try:
        with w.transaction(user,org) as (cur,manager):
            wid=service.workspace(cur,user,org,manager,lock=False)
            customers={c['id']:c['name'] for c in catalog.CUSTOMERS}
            cur.execute("SELECT id::text,customer_id,solution->>'name' FROM ntt_deals WHERE org_id=%s AND workspace_id=%s AND id = ANY(%s::uuid[])",(org,wid,valid))
            for did,cid,name in cur.fetchall():
                resolved[did]={'subject_kind':'deal','subject_name':name or did[:8],'customer_name':customers.get(cid,cid)}
            cur.execute("SELECT id::text,document->>'filename',document->>'context_customer_name' FROM ntt_rfps WHERE org_id=%s AND workspace_id=%s AND id = ANY(%s::uuid[])",(org,wid,valid))
            for rid,filename,cname in cur.fetchall():
                resolved[rid]={'subject_kind':'rfp','subject_name':filename or rid[:8],'customer_name':cname or None}
    except Exception:
        return {}
    return resolved


def listing(user,org,query):
    period=int(query.get('days',30))
    if period not in (7,30,90):raise ValueError('Choose a 7, 30 or 90 day period.')
    purpose=query.get('purpose') or None
    if purpose and purpose not in PURPOSES:raise ValueError('Unknown AI function.')
    before=query.get('before') or None;before_id=None
    if before:
        try:
            stamp,ident=before.rsplit('|',1);before=datetime.fromisoformat(stamp);before_id=str(UUID(ident))
        except (TypeError,ValueError):raise ValueError('Invalid audit cursor.')
        if before.tzinfo is None:raise ValueError('Invalid audit cursor.')
    with authorized(user,org,query.get('role')) as store,store.transaction() as conn:
        rows=conn.execute(text('''SELECT id,owner,updated_at,state->>'status' AS status,
          state->'ntt_binding' AS binding,state->'run'->>'input_tokens' AS input_tokens,
          state->'run'->>'output_tokens' AS output_tokens,
          (SELECT count(*) FROM agent.events e WHERE e.session_id=s.id AND e.kind='model.started' AND e.data->>'agent'<>'rfp-coordinator') AS calls,
          (SELECT count(*) FROM agent.events e WHERE e.session_id=s.id AND e.kind='ntt.model.response') AS captured_calls,
          (SELECT count(*) FROM agent.events e WHERE e.session_id=s.id AND e.kind='model.completed' AND e.data->>'agent'<>'rfp-coordinator') AS completed_calls
          FROM agent.sessions s WHERE state ? 'ntt_binding' AND updated_at>=:since
          AND (:purpose IS NULL OR state->'ntt_binding'->>'purpose'=:purpose)
          AND (:before IS NULL OR (updated_at,id)<(:before,CAST(:before_id AS uuid)))
          ORDER BY updated_at DESC,id DESC LIMIT 51'''),{'since':datetime.now(timezone.utc)-timedelta(days=period),'purpose':purpose,'before':before,'before_id':before_id}).mappings().all()
    names=_subject_names(user,org,[(r['binding'] or {}).get('subject') for r in rows[:50]])
    items=[]
    for r in rows[:50]:
        binding=r['binding'] or {}
        meta=names.get(str(binding.get('subject') or ''),{})
        items.append({'id':str(r['id']),'owner':r['owner'],'updated_at':r['updated_at'].isoformat(),'status':r['status'],
                      **{k:binding.get(k) for k in ('purpose','subject','revision')},**meta,'calls':r['calls'],
                      'input_tokens':int(r['input_tokens'] or 0) if r['completed_calls'] else None,
                      'output_tokens':int(r['output_tokens'] or 0) if r['completed_calls'] else None,
                      'unconfirmed_calls':max(0,r['calls']-r['completed_calls']),
                      'capture':'detailed' if r['captured_calls'] else 'legacy'})
    return {'items':items,'next_before':items[-1]['updated_at']+'|'+items[-1]['id'] if len(rows)>50 else None,'days':period}


def calls(events):
    result={}
    for event in events:
        kind=event['kind'];d=event['data'] or {};meter=d.get('meter') or {}
        ident=d.get('call_id') or meter.get('call_id')
        if not ident or d.get('agent',meter.get('agent'))=='rfp-coordinator':continue
        call=result.setdefault(ident,{'id':ident,'status':'unconfirmed','input_tokens':None,'output_tokens':None,'usage_source':'unavailable','details_available':False})
        if kind=='model.started':call.update(agent=d.get('agent'),model=d.get('configured_model'),started_at=event['created_at'].isoformat(),output_token_limit=d.get('output_token_limit'))
        if kind=='model.completed':call.update(status='completed',input_tokens=d.get('input_tokens'),output_tokens=d.get('output_tokens'),seconds=d.get('elapsed_seconds'),usage_source=call['usage_source'] if call['usage_source']!='unavailable' else 'legacy_recorded')
        if kind=='ntt.model.request':call.update(agent=d.get('agent'),model=d.get('model'),details_available=True)
        if kind=='ntt.model.response':call.update(status='returned',input_tokens=d.get('input_tokens'),output_tokens=d.get('output_tokens'),seconds=d.get('seconds'),usage_source=d.get('usage_source','unavailable'),cached_tokens=d.get('cached_tokens'),reasoning_tokens=d.get('reasoning_tokens'),finish_reason=d.get('finish_reason'))
        if kind=='ntt.model.failure':call.update(status='failed',error_type=d.get('error_type'),seconds=d.get('seconds'))
    return list(result.values())


def detail(user,org,ident,requested=None,call_id=None):
    ident=UUID(w.identity(ident))
    with authorized(user,org,requested) as store:
        from pandita_harness.agent.storage import NotFound
        try:row=store.get(ident)
        except NotFound:raise w.NotFound('AI run not found.')
        if 'ntt_binding' not in row['state']:raise w.NotFound('AI run not found.')
        with store.transaction() as conn:
            # No private reasoning fields, native provider context or credential data.
            events=[dict(r) for r in conn.execute(text('''SELECT revision,kind,created_at,
              CASE WHEN kind LIKE 'ntt.model.%' THEN data
              WHEN kind IN ('model.started','model.completed') THEN data-'native_reasoning_context'
              ELSE jsonb_build_object('agent',data->'agent') END AS data
              FROM agent.events WHERE session_id=:id ORDER BY revision LIMIT 250'''),{'id':ident}).mappings()]
    entries=calls(events)
    if call_id:
        if call_id not in {c['id'] for c in entries}:raise w.NotFound('Model call not found.')
        records={e['kind'].removeprefix('ntt.model.'):redact(e['data']) for e in events if e['kind'].startswith('ntt.model.') and e['data'].get('call_id')==call_id}
        return {'call':next(c for c in entries if c['id']==call_id),'records':records,
                'capture_note':None if records else 'This older run did not capture individual provider payloads. No details have been reconstructed.'}
    binding=row['state']['ntt_binding']
    meta=_subject_names(user,org,[binding.get('subject')]).get(str(binding.get('subject') or ''),{})
    timeline=[{'step':e['revision'],'event':e['kind'],'agent':e['data'].get('agent'),'at':e['created_at'].isoformat()} for e in events]
    return {'id':str(ident),'owner':row['owner'],'status':row['state']['status'],'binding':binding,**meta,'calls':entries,
            'timeline':timeline,'truncated':len(events)==250}
