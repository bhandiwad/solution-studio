'use client';
import {useState} from 'react';
import {CheckCircle2,ShieldCheck,AlertTriangle,UserRound,Search} from 'lucide-react';

export type ValidationReport={engine_version:string;solution_hash:string;rulebook_version:number;status:string;operating_mode?:string;checks_complete?:boolean;counts?:{action_required:number;blocking:number;passed:number;not_applicable:number};groups?:{owner:string;count:number;finding_ids:string[]}[];findings:{id:string;layer:string;status:string;severity:string;owner:string;title:string;remedy:string;condition?:boolean;stage:string}[]};
const names:Record<string,string>={architect:'Solution Architect',product:'Product',finance:'Finance',delivery:'Delivery',sales:'Sales',business_head:'Business Head'};
export default function ValidationPanel({report,dirty,revision}:{report:ValidationReport;dirty:boolean;revision:number}){
 const [owner,setOwner]=useState('all'),[query,setQuery]=useState('');
 const findings=report.findings.filter(f=>(owner==='all'||f.owner===owner)&&`${f.title} ${f.remedy}`.toLowerCase().includes(query.toLowerCase()));
 return <section className="ntt-panel ntt-validation"><header><div><small>DESIGN ASSURANCE</small><h2><ShieldCheck size={22}/> {dirty?'Changes need validation':report.checks_complete?'Checks complete':'Decisions & evidence'}</h2></div><span className="ntt-pill">Revision {revision}</span></header>
 <div className="ntt-assurance-metrics"><div><CheckCircle2/><strong>{report.counts?.passed??0}</strong><span>Passed</span></div><div><AlertTriangle/><strong>{report.counts?.action_required??report.findings.length}</strong><span>Actions</span></div><div><ShieldCheck/><strong>{report.counts?.blocking??0}</strong><span>Release gates</span></div></div>
 <div className="ntt-assurance-filters"><label><UserRound size={16}/><select aria-label="Filter validation by owner" value={owner} onChange={e=>setOwner(e.target.value)}><option value="all">All owners</option>{report.groups?.map(g=><option key={g.owner} value={g.owner}>{names[g.owner]||g.owner} ({g.count})</option>)}</select></label><label><Search size={16}/><input aria-label="Search validation findings" placeholder="Find a decision…" value={query} onChange={e=>setQuery(e.target.value)}/></label></div>
 {findings.slice(0,25).map(f=><details key={f.id} className="ntt-assurance-finding"><summary><span className={`ntt-assurance-dot ${f.severity==='blocking'?'blocking':''}`}/><b>{f.title}</b><span className="ntt-pill">{names[f.owner]||f.owner}</span></summary><p>{f.remedy}</p><small>{f.layer} · {f.condition?'Proposal condition':f.stage==='release'?'Before release':f.stage==='production_release'?'Before production release':'Design decision'}</small></details>)}
 {findings.length>25&&<p>{findings.length-25} more items. Select an owner or refine your search.</p>}{!findings.length&&<p>No matching actions.</p>}
 <details className="ntt-copy-details"><summary>Validation record</summary><p>{report.engine_version} · Policy {report.rulebook_version} · {report.solution_hash.slice(0,16)}</p></details>
 </section>
}
