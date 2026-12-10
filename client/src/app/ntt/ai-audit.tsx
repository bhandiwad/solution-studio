'use client';
import {useEffect,useState,useRef} from 'react';
import {Activity,ArrowLeft,ArrowRight,Clock3,FileSearch,LoaderCircle,Workflow,ShieldCheck,Bot} from 'lucide-react';
import {api,type Customer,type DealSummary,type Role} from './types';
type Run={id:string;owner:string;status:string;purpose:string;subject:string;subject_name?:string;customer_name?:string;subject_kind?:string;outcome?:string;duration_seconds?:number;revision:number;calls:number;input_tokens:number|null;output_tokens:number|null;unconfirmed_calls:number;capture:string;updated_at:string};
type Call={id:string;agent:string;model:string;status:string;input_tokens:number|null;output_tokens:number|null;usage_source:string;seconds?:number;details_available:boolean;error_type?:string;cached_tokens?:number;reasoning_tokens?:number};
type Detail={id:string;owner:string;status:string;subject_name?:string;customer_name?:string;subject_kind?:string;outcome?:string;binding:{subject:string;revision:number;purpose:string};calls:Call[];timeline:{step:number;event:string;agent?:string;at:string}[];truncated:boolean};
type Receipt={call:Call;records:Record<string,Record<string,unknown>>;capture_note?:string};

const purposes:Record<string,{name:string;why:string}>={
 design:{name:'Design Together',why:'Proposed bounded architecture, scope or sizing updates from conversation and published context.'},
 'solution-advice':{name:'Solution Assistant',why:'Answered a read-only question using saved deal context and references.'},
 'rfp-extraction':{name:'RFP Specialists',why:'Delegated document analysis across technical, commercial and legal/delivery specialists.'},
 'rfp-advice':{name:'RFP Assistant',why:'Answered a bid or clause question grounded in extracted RFP sections.'},
 'architecture-review':{name:'Advisory Architecture Review',why:'Generated revision-bound advisory observations against the saved component graph.'},
};
const agentNames:Record<string,string>={
 design:'Solution Design Agent',
 'solution-designer':'Solution Design Agent',
 'architecture-judge':'Advisory Architecture Reviewer',
 'architecture-review':'Advisory Architecture Reviewer',
 'rfp-coordinator':'RFP Coordinator (Deterministic)',
 'rfp-technical':'Technical & Serviceability Specialist',
 'rfp-commercial':'Commercial & Eligibility Specialist',
 'rfp-legal':'Legal & Delivery Specialist',
 'solution-advice':'Solution Assistant',
 'rfp-advice':'RFP Assistant',
};
const eventLabels:Record<string,string>={
 'run.started':'Execution started',
 'run.completed':'Execution completed',
 'delegation.started':'Delegated to specialist agent',
 'context.retrieved':'Scoped context retrieved',
 'model.started':'Model invocation started',
 'model.completed':'Model invocation completed',
 'ntt.model.request':'Redacted model request recorded',
 'ntt.model.response':'Redacted model response recorded',
 'ntt.model.failure':'Model call failure recorded',
};
const tokens=(n:number|null|undefined)=>n==null?'—':n.toLocaleString();
const usage=(value:string)=>({provider_reported:'Provider reported',estimated:'Estimated',legacy_recorded:'Legacy record · basis unavailable',unavailable:'Usage unavailable'}[value]||value);
const agentLabel=(name?:string)=>name?(agentNames[name]||name):'Runtime';
const statusPill=(status:string)=>status==='completed'||status==='returned'?'ntt-pill-ok':status==='failed'?'ntt-pill-danger':'ntt-pill-warning';

function extractPromptSummary(request?:Record<string,unknown>){
 const messages=Array.isArray(request?.messages)?request.messages as {role?:string;content?:unknown}[]:[];
 const user=[...messages].reverse().find(m=>m.role==='user'||!m.role);
 if(!user)return null;
 return typeof user.content==='string'?user.content:JSON.stringify(user.content);
}
function extractResponseSummary(response?:Record<string,unknown>){
 if(!response)return null;
 const raw=response.response;
 if(typeof raw==='string')return {summary:raw,proposed:[] as string[],accepted:null as string|null};
 if(raw&&typeof raw==='object'){
  const obj=raw as Record<string,unknown>;
  return {
   summary:typeof obj.summary==='string'?obj.summary:typeof obj.message==='string'?obj.message:null,
   proposed:Array.isArray(obj.proposed_changes)?obj.proposed_changes.map(String):[],
   accepted:typeof obj.accepted_status==='string'?obj.accepted_status:null,
  };
 }
 return null;
}

export function AuditCall({receipt}:{receipt:Receipt}){
 const request=receipt.records.request,response=receipt.records.response;
 const promptSummary=extractPromptSummary(request);
 const respSummary=extractResponseSummary(response);
 return <section className="ntt-panel ntt-audit-receipt" aria-label="Model call receipt">
  <header>
   <div><h2><Bot size={17} style={{display:'inline',verticalAlign:'middle',marginRight:6}}/>{agentLabel(receipt.call.agent)}</h2><small>{usage(receipt.call.usage_source)} · Model: {receipt.call.model}</small></div>
   <span className={'ntt-pill '+statusPill(receipt.call.status)}>{receipt.call.status}</span>
  </header>
  <div className="ntt-audit-facts">
   <div><small>Model</small><strong>{receipt.call.model}</strong></div>
   <div><small>Input tokens</small><strong>{tokens(receipt.call.input_tokens)}</strong></div>
   <div><small>Output tokens</small><strong>{tokens(receipt.call.output_tokens)}</strong></div>
   <div><small>Duration</small><strong>{receipt.call.seconds==null?'—':`${receipt.call.seconds.toFixed(2)}s`}</strong></div>
  </div>
  {receipt.capture_note&&<p className="ntt-muted">{receipt.capture_note}</p>}
  {promptSummary&&<div className="ntt-audit-summary-card"><b>Trigger / Input:</b> {promptSummary}</div>}
  {respSummary&&(respSummary.summary||respSummary.proposed.length>0||respSummary.accepted)&&<div className="ntt-panel" style={{marginBottom:12,background:'var(--ntt-subtle)'}}>
   <h3>Contribution &amp; Outcome</h3>
   {respSummary.summary&&<p>{respSummary.summary}</p>}
   {respSummary.proposed.length>0&&<ul>{respSummary.proposed.map((p,i)=><li key={i}>{p}</li>)}</ul>}
   {respSummary.accepted&&<span className="ntt-pill ntt-pill-ok"><ShieldCheck size={12}/>{respSummary.accepted}</span>}
  </div>}
  {receipt.records.failure&&<p role="alert" className="ntt-alert">Call failed · {String(receipt.records.failure.error_type)}</p>}
  {Boolean(request?.redacted||response?.redacted)&&<small><ShieldCheck size={12} style={{display:'inline',verticalAlign:'middle',marginRight:4}}/>Credential-like values were redacted. Private provider reasoning is never stored or displayed.</small>}
  <details><summary>Advanced details · Raw redacted payloads &amp; digests</summary>
   {request&&<><details><summary>Request · instructions and context</summary><pre>{JSON.stringify(request.messages,null,2)}</pre></details><details><summary>Output contract and settings</summary><pre>{JSON.stringify({temperature:request.temperature,max_output_tokens:request.max_output_tokens,timeout_seconds:request.timeout_seconds,schema:request.output_schema},null,2)}</pre></details></>}
   {response&&<details open><summary>Model response</summary><pre>{typeof response.response==='string'?response.response:JSON.stringify(response.response,null,2)}</pre></details>}
   <details><summary>Receipt identifiers</summary><pre>{JSON.stringify({call_id:receipt.call.id,request_digest:request?.payload_digest,response_digest:response?.payload_digest,finish_reason:response?.finish_reason,cached_tokens:receipt.call.cached_tokens,reasoning_tokens:receipt.call.reasoning_tokens},null,2)}</pre></details>
  </details>
 </section>;
}

export default function AiAudit({role,deals=[],customers=[]}:{role:Role;deals?:DealSummary[];customers?:Customer[]}){
 const generation=useRef(0);
 const [rows,setRows]=useState<Run[]>([]),[days,setDays]=useState(30),[purpose,setPurpose]=useState(''),[next,setNext]=useState<string|null>(null),[selected,setSelected]=useState<string|null>(null),[detail,setDetail]=useState<Detail|null>(null),[callId,setCallId]=useState<string|null>(null),[receipt,setReceipt]=useState<Receipt|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const resolveSubject=(subject?:string,subjectName?:string,customerName?:string)=>{
  const matchedDeal=deals.find(d=>d.id===subject);
  const title=subjectName||matchedDeal?.solution.name||(subject?`Record ${subject.slice(0,8)}`:'Workspace record');
  const customer=customerName||matchedDeal?.customer.name||(matchedDeal?customers.find(c=>c.id===matchedDeal.customer_id)?.name:undefined);
  return {title,customer};
 };
 useEffect(()=>{let active=true;generation.current++;setBusy(true);setRows([]);setNext(null);setSelected(null);setDetail(null);setReceipt(null);setError('');api<{items:Run[];next_before:string|null}>(`/ai-audit?role=${role}&days=${days}&purpose=${encodeURIComponent(purpose)}`).then(r=>{if(active){setRows(r.items);setNext(r.next_before)}}).catch(e=>{if(active)setError(e.message)}).finally(()=>{if(active)setBusy(false)});return()=>{active=false;generation.current++}},[role,days,purpose]);
 useEffect(()=>{if(!selected)return;let active=true;setDetail(null);setCallId(null);setReceipt(null);setError('');api<Detail>(`/ai-audit/${selected}?role=${role}`).then(r=>{if(active){setDetail(r);if(r.calls.length===1)setCallId(r.calls[0].id)}}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[role,selected]);
 useEffect(()=>{if(!selected||!callId)return;let active=true;setReceipt(null);setError('');api<Receipt>(`/ai-audit/${selected}/calls/${encodeURIComponent(callId)}?role=${role}`).then(r=>{if(active)setReceipt(r)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[role,selected,callId]);
 async function more(){if(!next)return;const version=generation.current;setBusy(true);try{const r=await api<{items:Run[];next_before:string|null}>(`/ai-audit?role=${role}&days=${days}&purpose=${encodeURIComponent(purpose)}&before=${encodeURIComponent(next)}`);if(version!==generation.current)return;setRows(current=>[...current,...r.items.filter(x=>!current.some(c=>c.id===x.id))]);setNext(r.next_before)}catch(e){if(version===generation.current)setError((e as Error).message)}finally{if(version===generation.current)setBusy(false)}}
 const detailSubject=detail?resolveSubject(detail.binding.subject,detail.subject_name,detail.customer_name):null;
 const detailPurpose=detail?purposes[detail.binding.purpose]:null;
 const totalDuration=detail?detail.calls.reduce((sum,c)=>sum+(c.seconds||0),0):0;
 return <div className="ntt-audit"><div className="ntt-page-title"><div><small className="ntt-eyebrow">TRACEABLE AI</small><h1><FileSearch size={22}/>AI Audit</h1></div>{selected&&<button type="button" onClick={()=>{setSelected(null);setDetail(null);setReceipt(null)}}><ArrowLeft size={15}/>All Runs</button>}</div>
 {error&&<p className="ntt-alert" role="alert">{error}</p>}
 {!selected?<>
  <div className="ntt-audit-filters"><label>Period<select value={days} onChange={e=>setDays(Number(e.target.value))}><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option></select></label><label>AI Function<select value={purpose} onChange={e=>setPurpose(e.target.value)}><option value="">All functions</option>{Object.entries(purposes).map(([k,v])=><option value={k} key={k}>{v.name}</option>)}</select></label><span>Recorded executions · {rows.length}{next?'+':''}</span></div>
  <section className="ntt-panel"><div className="ntt-table-wrap"><table className="ntt-table"><thead><tr><th>Opportunity / RFP</th><th>Function</th><th>Status</th><th className="ntt-num">Calls</th><th className="ntt-num">Tokens (In / Out)</th><th>Updated</th><th/></tr></thead><tbody>{rows.map(r=>{const subj=resolveSubject(r.subject,r.subject_name,r.customer_name);return <tr key={r.id}><td><strong>{subj.title}</strong><small>{[subj.customer,`Revision ${r.revision}`,r.outcome].filter(Boolean).join(' · ')}</small></td><td><span className="ntt-pill ntt-pill-info">{purposes[r.purpose]?.name||r.purpose}</span></td><td><span className={'ntt-pill '+statusPill(r.status)}>{r.status}</span>{r.unconfirmed_calls>0&&<small>{r.unconfirmed_calls} unconfirmed</small>}</td><td className="ntt-number">{r.calls}</td><td className="ntt-number">{tokens(r.input_tokens)} / {tokens(r.output_tokens)}</td><td>{new Date(r.updated_at).toLocaleString()}</td><td><button type="button" aria-label={`Inspect ${subj.title}`} onClick={()=>setSelected(r.id)}>Inspect<ArrowRight size={14}/></button></td></tr>})}</tbody></table></div>{busy&&<p role="status"><LoaderCircle className="ntt-spin" size={16}/>Loading recorded executions…</p>}{!busy&&!rows.length&&<p className="ntt-muted">No recorded AI executions in this period.</p>}{next&&<div className="ntt-actions"><button type="button" disabled={busy} onClick={()=>void more()}>Load More</button></div>}</section>
 </>:!detail?<p role="status"><LoaderCircle className="ntt-spin" size={16}/>Loading execution record…</p>:<>
  <section className="ntt-panel">
   <header className="ntt-audit-heading">
    <div>
     <div style={{display:'flex',alignItems:'center',gap:8,flexWrap:'wrap'}}><span className="ntt-pill ntt-pill-info">{detailPurpose?.name||detail.binding.purpose}</span>{detailSubject?.customer&&<span className="ntt-pill">{detailSubject.customer}</span>}<span className="ntt-pill">Rev {detail.binding.revision}</span></div>
     <h2 style={{marginTop:6}}>{detailSubject?.title}</h2>
     <small>{detailPurpose?.why} · Requested by {detail.owner}{totalDuration>0?` · Total recorded duration: ${totalDuration.toFixed(1)}s`:''}</small>
    </div>
    <span className={'ntt-pill '+statusPill(detail.status)}>{detail.status}</span>
   </header>
   {detail.outcome&&<div className="ntt-audit-summary-card"><b>Recorded outcome:</b> {detail.outcome}</div>}
   <h3 style={{marginTop:14}}>Agent &amp; Specialist Calls ({detail.calls.length})</h3>
   <div className="ntt-audit-calls">{detail.calls.map(c=><button type="button" className={callId===c.id?'active':''} key={c.id} onClick={()=>setCallId(c.id)}><Activity size={18}/><div><strong>{agentLabel(c.agent)}</strong><small>{c.model}{c.seconds!=null?` · ${c.seconds.toFixed(2)}s`:''}</small><span>{tokens(c.input_tokens)} in · {tokens(c.output_tokens)} out · {c.status}</span><small>{usage(c.usage_source)}</small></div><ArrowRight size={15}/></button>)}</div>
   <details open><summary><Workflow size={15}/>Execution Sequence ({detail.timeline.length} steps)</summary>{detail.timeline.map(e=><div className="ntt-audit-step" key={e.step}><Clock3 size={13}/><span><b>{eventLabels[e.event]||e.event}</b></span><small>{agentLabel(e.agent)} · {new Date(e.at).toLocaleTimeString()}</small></div>)}</details>
   {detail.truncated&&<p className="ntt-muted">Timeline reached its display limit.</p>}
  </section>
  {callId&&!receipt&&<p role="status"><LoaderCircle className="ntt-spin" size={16}/>Loading call receipt…</p>}
  {receipt&&<AuditCall receipt={receipt}/>}
 </>}</div>;
}
