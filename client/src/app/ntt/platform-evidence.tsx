'use client';
import {useEffect,useState} from 'react';
import {LoaderCircle,ShieldCheck} from 'lucide-react';
import {api,label,type Deal,type Role} from './types';

type Kind='entitlement'|'owner'|'recovery_objectives'|'guest_support'|'backup_support';
type Evidence={fields:Record<string,string|number>;actor:string;role:Role;revision:number;status:'current'|'stale'};
type Field={key:string;title:string;minimum?:number;number?:boolean;positive?:boolean};
type Definition={kind:Kind;title:string;description:string;roles:Role[];fields:Field[]};
const definitions:Definition[]=[
 {kind:'entitlement',title:'OpenShift edition and entitlement',description:'Confirm the edition and contract that covers this host configuration and its physical-core / socket-pair calculation.',roles:['product','architect'],fields:[{key:'edition',title:'Approved OpenShift edition',minimum:3},{key:'contract_reference',title:'Contract and entitlement reference',minimum:10}]},
 {kind:'owner',title:'Service ownership',description:'Name the team or person accountable for operating the platform and reference the agreed responsibility split.',roles:['architect'],fields:[{key:'service_owner',title:'Accountable service owner',minimum:3},{key:'source',title:'Service responsibility reference',minimum:10}]},
 {kind:'recovery_objectives',title:'Recovery objectives',description:'Confirm application data-loss and recovery-time objectives against the customer requirement and protection design.',roles:['architect'],fields:[{key:'rpo_minutes',title:'Maximum data loss · RPO (minutes)',number:true},{key:'rto_minutes',title:'Recovery time · RTO (minutes)',number:true,positive:true},{key:'source',title:'Customer requirement and recovery-design reference',minimum:10}]},
 {kind:'guest_support',title:'Certified guest workloads',description:'Confirm that the guest operating systems and workload versions are supported on this target.',roles:['architect','delivery'],fields:[{key:'certified_guest_source',title:'Guest certification and version reference',minimum:10}]},
 {kind:'backup_support',title:'Backup support',description:'Confirm backup-product compatibility and support for the exact platform version and protected workload scope.',roles:['architect','delivery'],fields:[{key:'platform_version',title:'Platform version (OpenShift version for OpenShift targets)',minimum:3},{key:'backup_support_source',title:'Backup compatibility and scope reference',minimum:10}]},
];

export function PlatformEvidence({deal,role,dirty,onApplied}:{deal:Deal;role:Role;dirty:boolean;onApplied:(d:Deal)=>void|Promise<void>}){
 const metadata=deal.solution.management as (NonNullable<Deal['solution']['management']>&{attestations?:Partial<Record<Kind,Evidence>>})|undefined;
 const [active,setActive]=useState<Kind|null>(null),[values,setValues]=useState<Record<string,string>>({}),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 useEffect(()=>{setActive(null);setValues({});setError('');setNotice('')},[deal.id]);
 if(!metadata)return <section className="ntt-panel"><h3>Platform evidence</h3><p>Apply the platform before recording evidence.</p></section>;
 const isOpenShift=metadata.target==='openshift_virtualization';
 const begin=(definition:Definition)=>{
  const current=metadata.attestations?.[definition.kind]?.fields||{};
  setValues(Object.fromEntries(definition.fields.map(field=>[field.key,String(current[field.key]??(field.key==='rpo_minutes'?deal.solution.facts?.rpo_minutes:field.key==='rto_minutes'?deal.solution.facts?.rto_minutes:'')??'')])));
  setActive(definition.kind);setError('');setNotice('');
 };
 const valid=(definition:Definition)=>definition.fields.every(field=>field.number?values[field.key]?.trim()!==''&&Number.isFinite(Number(values[field.key]))&&Number(values[field.key])>=0&&Number(values[field.key])<=1e9&&(!field.positive||Number(values[field.key])>0):(values[field.key]||'').trim().length>=(field.minimum||1));
 const save=async(definition:Definition)=>{
  if(dirty||busy||!definition.roles.includes(role)||!valid(definition))return;
  setBusy(true);setError('');setNotice('');
  try{
   const fields=Object.fromEntries(definition.fields.map(field=>[field.key,field.number?Number(values[field.key]):values[field.key].replace(/\s+/g,' ').trim()]));
   const updated=await api<Deal>('/deals/'+deal.id,{action:'platform_attest',kind:definition.kind,fields,role,revision:deal.revision});
   await onApplied(updated);setActive(null);setNotice(definition.title+' recorded. Approvals reset.');
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 };
 return <section className="ntt-panel"><div className="ntt-section-title"><div><h2>Platform evidence</h2></div><ShieldCheck size={26}/></div><details className="ntt-copy-details"><summary>Evidence requirements</summary><p>Evidence applies to the saved architecture and sizing. Changes can make it stale; missing evidence remains unknown. References record a review, not vendor approval.</p></details>
  {dirty&&<p className="ntt-warning">Save architecture changes before recording evidence.</p>}{error&&<p role="alert" className="ntt-warning">{error}</p>}{notice&&<p role="status">{notice}</p>}
  {definitions.map(definition=>{
   const record=metadata.attestations?.[definition.kind];const applicable=definition.kind!=='entitlement'||isOpenShift;
   const status=!applicable?'not_applicable':record?.status||'unknown';const canRecord=applicable&&definition.roles.includes(role);
   return <article className="ntt-rule-result" key={definition.kind}><header><b>{definition.title}</b><span className={'ntt-rule-state '+(status==='current'?'satisfied':status==='stale'?'violated':status)}>{status==='current'?'Current':label(status)}</span></header>
    {record&&<><small>Recorded by {record.actor} · {label(record.role)} · revision {record.revision}</small><dl>{definition.fields.map(field=><div key={field.key}><dt>{field.title}</dt><dd style={{overflowWrap:'anywhere'}}>{String(record.fields[field.key]??'Not supplied')}</dd></div>)}</dl></>}
    {status==='stale'&&<p className="ntt-warning">The architecture or sizing changed. Review this evidence again.</p>}
    {applicable&&<p><b>Reviewer:</b> {definition.roles.map(label).join(' or ')}{!canRecord?' · Ask an assigned reviewer.':''}</p>}
    {canRecord&&active!==definition.kind&&<button disabled={busy||dirty} onClick={()=>begin(definition)}>{record?'Review and update evidence':'Record reviewed evidence'}</button>}
    {active===definition.kind&&canRecord&&<form className="ntt-evidence-form" onSubmit={e=>{e.preventDefault();void save(definition)}}><fieldset disabled={busy||dirty}><p>{definition.description}</p><div className="ntt-fields">{definition.fields.map(field=><label key={field.key}>{field.title}{field.number?<input type="number" min={0} max={1e9} step="any" required value={values[field.key]||''} onChange={e=>setValues(v=>({...v,[field.key]:e.target.value}))}/>:<textarea rows={field.key==='service_owner'||field.key==='edition'||field.key==='platform_version'?1:3} required minLength={field.minimum||1} maxLength={['service_owner','edition','platform_version'].includes(field.key)?160:1000} value={values[field.key]||''} onChange={e=>setValues(v=>({...v,[field.key]:e.target.value}))}/>}</label>)}</div><div className="ntt-actions"><button type="button" onClick={()=>setActive(null)}>Cancel</button><button className="ntt-primary" type="submit" disabled={!valid(definition)}>{busy?<LoaderCircle className="ntt-spin" size={16}/>:<ShieldCheck size={16}/>}Record evidence</button></div></fieldset></form>}
   </article>
  })}
 </section>;
}
export default PlatformEvidence;
