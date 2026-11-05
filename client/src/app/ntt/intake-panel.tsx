'use client';
import {useEffect,useState} from 'react';
import {LoaderCircle, Upload} from 'lucide-react';
import {api,errorMessage,type Deal,type Role} from './types';

type Workload={id:string;name:string;vcpu:number|null;ram_gib:number|null;disk_gib:number|null;guest_os:string|null;power_state:string|null;site:string|null;cluster_label:string|null};
type Intake={intake_id:string;target:string;source_sha256:string;workloads:Workload[];issues:{row:number;field:string;message:string;sheet:string}[];dropped_columns:string[];summary:{workloads:number;vcpu:number;ram_gib:number;disk_gib:number;incomplete:boolean};notes:string[]};
const targets=[['openshift_virtualization','NTT Dedicated Private Cloud'],['aws','AWS'],['azure','Azure'],['gcp','GCP']];
export default function RVToolsIntake({deal,role,editable,dirty,onApplied,onBusyChange}:{deal:Deal;role:Role;editable:boolean;dirty:boolean;onApplied:(deal:Deal)=>void|Promise<void>;onBusyChange?:(busy:boolean)=>void}){
 const [target,setTarget]=useState(deal.solution.platform==='openshift'?'openshift_virtualization':deal.solution.platform||'openshift_virtualization');
 const [file,setFile]=useState<File|null>(null);const [preview,setPreview]=useState<Intake|null>(null);const [busy,setBusy]=useState<'parse'|'apply'|null>(null);const [error,setError]=useState('');
 const [parsedRevision,setParsedRevision]=useState<number|null>(null);
 useEffect(()=>{onBusyChange?.(busy!==null)},[busy,onBusyChange]);
 useEffect(()=>{if(!file&&!preview&&!busy)setTarget(deal.solution.platform==='openshift'?'openshift_virtualization':deal.solution.platform||'openshift_virtualization')},[deal.solution.platform,file,preview,busy]);
 const stale=preview!==null&&parsedRevision!==deal.revision;
 const batchTooLarge=!!preview&&preview.workloads.length>150;
 async function parse(){
  if(!file)return;
  setError('');setBusy('parse');setPreview(null);
  try{
   const body=new FormData();body.append('file',file);body.append('target',target);body.append('revision',String(deal.revision));body.append('role',role);
   const response=await fetch('/api/platform/ntt/deals/'+encodeURIComponent(deal.id)+'/intake',{method:'POST',body});
   const result=await response.json();if(!response.ok)throw new Error(errorMessage(result.error));
   setPreview(result);setParsedRevision(deal.revision);
  }catch(e){setError(e instanceof Error?e.message:'The inventory could not be read.');}finally{setBusy(null)}
 }
 async function apply(){
  if(!preview)return;setBusy('apply');setError('');
  try{const updated=await api<Deal>('/deals/'+deal.id,{action:'intake_apply',intake_id:preview.intake_id,revision:deal.revision,role});await onApplied(updated);setPreview(null);setFile(null)}catch(e){setError(e instanceof Error?e.message:'The inventory could not be applied.');}finally{setBusy(null)}
 }
 return <section className="ntt-panel" aria-busy={busy!==null}>
  <h2>Import RVTools</h2>
  <div className="ntt-actions">
   <label>Target platform <select aria-label="Inventory target platform" value={target} disabled={!!busy||!editable} onChange={e=>{setTarget(e.target.value);setPreview(null)}}>{targets.map(([value,title])=><option key={value} value={value}>{title}</option>)}</select></label>
   <label>RVTools workbook <input type="file" accept=".xlsx" disabled={!!busy||!editable} onChange={e=>{setFile(e.target.files?.[0]||null);setPreview(null);setError('')}}/></label>
   <button className="ntt-primary" disabled={!file||!!busy||!editable||dirty} onClick={parse}>{busy==='parse'?<LoaderCircle size={16} className="animate-spin" aria-hidden="true"/>:<Upload size={16} aria-hidden="true"/>}{busy==='parse'?'Reading inventory…':'Preview inventory'}</button>
  </div>
  <p>XLSX · 10 MB max · Preview up to 10,000 workloads · Apply up to 150</p><details className="ntt-copy-details"><summary>Imported fields</summary><p>Name, vCPU, RAM, disk, guest OS, power state, site and cluster label. Platform objects, licence keys and prices are excluded.</p></details>
  {dirty&&<p role="status">Save or discard edits before importing.</p>}
  {error&&<p className="ntt-error" role="alert">{error}</p>}
  {preview&&<>
   <h3>{preview.summary.workloads} workloads · {preview.summary.vcpu} vCPU · {preview.summary.ram_gib} GiB RAM · {preview.summary.disk_gib} GiB disk</h3>
   {preview.summary.incomplete&&<p>Partial totals; missing or invalid values need review.</p>}
   <div className="ntt-table-wrap" style={{maxHeight:360,overflow:'auto'}}><table><thead><tr><th>Workload</th><th>vCPU</th><th>RAM GiB</th><th>Disk GiB</th><th>Guest OS</th><th>Power state</th><th>Site</th><th>Cluster label</th></tr></thead><tbody>{preview.workloads.slice(0,150).map(w=><tr key={w.id}><td>{w.name}</td><td>{w.vcpu??'Unknown'}</td><td>{w.ram_gib??'Unknown'}</td><td>{w.disk_gib??'Unknown'}</td><td>{w.guest_os||'Unknown'}</td><td>{w.power_state||'Unknown'}</td><td>{w.site||'Unknown'}</td><td>{w.cluster_label||'—'}</td></tr>)}</tbody></table></div>
   {batchTooLarge&&<p role="alert">Showing the first 150 workloads. Split the workbook into batches of at most 150 workloads before applying; the full inventory was retained for this preview.</p>}
   {preview.issues.length>0&&<details open><summary>{preview.issues.length} items need review</summary><ul>{preview.issues.slice(0,30).map((issue,index)=><li key={index}>{issue.sheet} row {issue.row}: {issue.message}</li>)}</ul>{preview.issues.length>30&&<p>More issues saved in the inventory record.</p>}</details>}
   <details className="ntt-copy-details"><summary>Assumptions and exclusions</summary><ul>{preview.notes.map(note=><li key={note}>{note}</li>)}</ul><p>{preview.dropped_columns.length} columns excluded · Reference: {preview.source_sha256.slice(0,12)}.</p></details>
   {stale&&<p role="alert">The solution changed after this preview. Preview the inventory again before applying.</p>}
   <div className="ntt-actions"><button className="ntt-primary" disabled={!!busy||!editable||dirty||stale||batchTooLarge} onClick={apply}>{busy==='apply'&&<LoaderCircle size={16} className="animate-spin" aria-hidden="true"/>}{busy==='apply'?'Applying inventory…':'Apply and continue'}</button><button disabled={!!busy} onClick={()=>setPreview(null)}>Discard preview</button></div>
  </>}
 </section>
}
