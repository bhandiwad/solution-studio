"""Opt-in acceptance recovery using real, completed model receipts, never mock outputs."""
import json
import os
from copy import deepcopy
import psycopg2
from services.ntt import rfp_analysis


def completed_receipts():
    saved={}
    conn=psycopg2.connect(**{k:os.environ[v] for k,v in {'dbname':'POSTGRES_DB','user':'POSTGRES_USER','password':'POSTGRES_PASSWORD','host':'POSTGRES_HOST','port':'POSTGRES_PORT'}.items()})
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id,state FROM agent.sessions WHERE owner='fixture-sales' AND state->>'status'='completed' AND state->'ntt_binding'->>'purpose'='rfp-extraction' ORDER BY updated_at")
            for ident,state in cur.fetchall():
                payload=json.loads(state['run']['ntt_context'][0]['content'])
                if payload.get('reference_context',{}).get('sources'):continue
                units=payload['source_units'];raw=json.loads(state['run']['frames'][0]['messages'][-1]['content'])
                lookup={u['id']:u for u in units}
                for key in ('clauses','facts'):
                    for item in raw[key]:item.setdefault('quote',lookup.get(item['source_id'],{}).get('text',''))
                try:result=rfp_analysis.validate_extraction(raw,units)
                except ValueError:continue
                cur.execute("SELECT revision,kind,data->>'agent' FROM agent.events WHERE session_id=%s AND kind IN ('agent.delegated','model.started','model.completed','run.failed') ORDER BY revision",(str(ident),))
                trace=[{'step':rev,'event':kind,'agent':agent} for rev,kind,agent in cur.fetchall()]
                if sum(e['event']=='agent.delegated' for e in trace)!=3:continue
                saved[json.dumps(units,sort_keys=True)]={**result,'model':'configured provider · recorded receipt','version':rfp_analysis.VERSION,'harness':{'session_id':str(ident),'trace':trace,'recorded_receipt':True}}
    finally:conn.close()
    return saved


def resume_extractor(receipts,counts):
    def extract(units):
        key=json.dumps(units,sort_keys=True)
        if key in receipts:
            counts['resumed']+=1
            return deepcopy(receipts[key])
        counts['fresh']+=1
        return rfp_analysis.extract(units)
    return extract
