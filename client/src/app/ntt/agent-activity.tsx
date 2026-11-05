'use client';
import {Bot,BookOpen,CheckCircle2,AlertTriangle} from 'lucide-react';
import './agent-activity.css';

export type ContextNote={source_id:string;effect:string;summary:string;title:string;scope:string;version:number;location:string;excerpt:string;document_id:string};
export type AgentContribution={id:string;name:string;status:string;seconds:number;summary:string;finding_count:number;fact_count:number;sections?:number;findings:{title:string;source_id:string;area:string}[];context_notes:ContextNote[]};
export type HarnessReceipt={session_id:string;purpose?:string;contributions?:AgentContribution[]};

export default function AgentActivity({agents,receipt}:{agents?:AgentContribution[];receipt?:HarnessReceipt}){
 const rows=agents||receipt?.contributions||[];
 if(!rows.length)return null;
 const references=new Set(rows.flatMap(a=>a.context_notes.map(n=>n.document_id))).size;
 return <details className="ntt-agent-activity"><summary><Bot size={16}/><strong>Agents &amp; sources</strong><span>{rows.length} {rows.length===1?'agent':'agents'}{references?` · ${references} references`:''}</span></summary>
  <div className="ntt-agent-cards">{rows.map(a=><article key={a.id}><header><Bot size={18}/><strong>{a.name}</strong><span><CheckCircle2 size={14}/>{a.seconds.toFixed(1)}s</span></header><p>{a.id==='design'?`Proposed design updates · ${a.context_notes.length} context observations`:a.summary}</p>
   {!!a.findings.length&&<details><summary>Extracted findings</summary><ul>{a.findings.map((f,i)=><li key={f.source_id+'-'+i}>{f.title}<small>{f.area} · {f.source_id}</small></li>)}</ul>{a.finding_count>a.findings.length&&<small>{a.finding_count} findings in the assessment</small>}</details>}
   {a.context_notes.map((n,i)=><section className={'ntt-context-effect '+n.effect} key={n.source_id+'-'+i}><div>{n.effect==='conflict'||n.effect==='gap'?<AlertTriangle size={14}/>:<BookOpen size={14}/>}<strong>{n.effect==='alignment'?'Informs the proposal':n.effect==='conflict'?'Conflict to resolve':n.effect==='gap'?'Gap to review':'Clarification'}</strong></div><p>{n.summary}</p><details><summary>{n.title} · v{n.version}</summary><small>{n.scope} · {n.location}</small><blockquote>{n.excerpt}</blockquote></details></section>)}
  </article>)}</div>
 </details>;
}
