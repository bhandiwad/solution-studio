'use client';
import {useState} from 'react';
import {Sparkles,LoaderCircle,AlertTriangle,CheckCircle2,Info} from 'lucide-react';
import {api,type Deal,type Role} from './types';
type Result={assessment:string;summary:string;advisory:boolean;revision:number;findings:{severity:string;title:string;detail:string;node_ids:string[]}[]};
export default function ArchitectureReview({deal,role,dirty}:{deal:Deal;role:Role;dirty:boolean}){
 const saved=deal.events?.find(e=>e.action==='architecture_review'&&e.revision===deal.revision)?.detail as Result|undefined;
 const [result,setResult]=useState<Result|undefined>(saved),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const nodeLabel=(id:string)=>deal.solution.nodes.find(n=>n.id===id)?.label||id;
 return <section className="ntt-panel ntt-architecture-judge" aria-label="Advisory AI architecture review">
  <header>
   <div>
    <div style={{display:'flex',alignItems:'center',gap:8,flexWrap:'wrap'}}>
     <h2><Sparkles size={17}/>AI Architecture Review</h2>
     <span className="ntt-pill ntt-pill-info">Advisory only</span>
     <span className="ntt-pill">Rev {deal.revision}</span>
    </div>
    <small>Model observations for architect review. Does not replace deterministic validation checks or grant approval.</small>
   </div>
   <button type="button" disabled={busy||dirty} onClick={async()=>{setBusy(true);setError('');try{setResult(await api<Result>(`/deals/${deal.id}/architecture-review`,{role,revision:deal.revision}))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>{busy?<LoaderCircle size={15} className="ntt-spin"/>:<Sparkles size={15}/>} {busy?'Reviewing…':result?'Run Advisory Review Again':'Run Advisory Review'}</button>
  </header>
  {dirty&&<small className="ntt-warning">Save changes before running an advisory review.</small>}
  {error&&<p role="alert" className="ntt-alert">{error}</p>}
  {result&&<>
   <p>{result.summary}</p>
   {result.findings.map((f,i)=><details key={i}><summary>{f.severity==='information'?<Info size={15}/>:<AlertTriangle size={15}/>} {f.title}<span className={'ntt-pill '+(f.severity==='information'?'ntt-pill-info':'ntt-pill-warning')}>{f.severity==='information'?'Advisory note':'Advisory '+f.severity}</span></summary><p>{f.detail}</p>{f.node_ids.length>0&&<small>Affected components: {f.node_ids.map(nodeLabel).join(', ')}</small>}</details>)}
   {!result.findings.length&&<p className="ntt-muted"><CheckCircle2 size={14} style={{display:'inline',verticalAlign:'middle',marginRight:4}}/>No advisory observations recorded for Revision {result.revision}.</p>}
  </>}
 </section>;
}
