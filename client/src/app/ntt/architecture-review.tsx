'use client';
import {useState} from 'react';
import {Sparkles,LoaderCircle,AlertTriangle,CheckCircle2} from 'lucide-react';
import {api,type Deal,type Role} from './types';
type Result={assessment:string;summary:string;advisory:boolean;revision:number;findings:{severity:string;title:string;detail:string;node_ids:string[]}[]};
export default function ArchitectureReview({deal,role,dirty}:{deal:Deal;role:Role;dirty:boolean}){
 const saved=deal.events?.find(e=>e.action==='architecture_review'&&e.revision===deal.revision)?.detail as Result|undefined;
 const [result,setResult]=useState<Result|undefined>(saved),[busy,setBusy]=useState(false),[error,setError]=useState('');
 return <section className="ntt-panel ntt-architecture-judge"><header><div><h2><Sparkles size={20}/>AI architecture review</h2><small>Advisory · Revision {deal.revision}</small></div><button disabled={busy||dirty} onClick={async()=>{setBusy(true);setError('');try{setResult(await api<Result>(`/deals/${deal.id}/architecture-review`,{role,revision:deal.revision}))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>{busy?<LoaderCircle size={16} className="ntt-spin"/>:<Sparkles size={16}/>} {busy?'Reviewing…':result?'Review again':'Review architecture'}</button></header>{dirty&&<small>Save changes before reviewing.</small>}{error&&<p role="alert" className="ntt-error">{error}</p>}{result&&<><p>{result.summary}</p>{result.findings.map((f,i)=><details key={i}><summary>{f.severity==='information'?<CheckCircle2 size={16}/>:<AlertTriangle size={16}/>} {f.title}<span className="ntt-pill">{f.severity}</span></summary><p>{f.detail}</p>{f.node_ids.length>0&&<small>Components: {f.node_ids.join(', ')}</small>}</details>)}</>}</section>
}
