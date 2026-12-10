'use client';
import {useEffect,useState} from 'react';
import {Database,LoaderCircle} from 'lucide-react';
import {api,type Role,type Snapshot,type Deal} from './types';
import {SectionCard} from './ui';

type Source={id:string;kind:string;records:number;completed_at:string};
type Preview={intake_id:string;solution_revision:number;summary:{workloads:number;vcpu:number;ram_gib:number}};

export default function SourceInventory({role,data,onOpen,reload}:{role:Role;data:Snapshot;onOpen:(id:string)=>void;reload:string}){
 const [sources,setSources]=useState<Source[]>([]),[source,setSource]=useState(''),[dealId,setDealId]=useState(''),[external,setExternal]=useState('');
 const [preview,setPreview]=useState<Preview|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const deal=data.deals.find(d=>d.id===dealId);

 useEffect(()=>{
  if(role!=='sales'&&role!=='architect'&&role!=='product'&&!data.administrator)return;
  api<{snapshots:Source[]}>('/connections/snapshots?role='+role).then(r=>setSources(r.snapshots||[])).catch(e=>setError(e.message));
 },[role,reload,data.administrator]);

 async function act(fn:()=>Promise<void>){
  setBusy(true);setError('');
  try{await fn()}catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }

 return (
  <SectionCard
   icon={<Database size={17}/>}
   title="Saved Inventory"
   subtitle="Preview a completed ServiceNow CMDB snapshot before importing workloads into a target opportunity."
  >
   {error&&<p role="alert" className="ntt-alert">{error}</p>}
   {notice&&<p role="status" className="ntt-notice">{notice}</p>}

   <div className="ntt-fields">
    <label>
     Snapshot
     <select aria-label="Snapshot" value={source} onChange={e=>{setSource(e.target.value);setPreview(null)}}>
      <option value="">Choose a completed sync</option>
      {sources.filter(s=>s.kind==='servicenow').map(s=>(
       <option key={s.id} value={s.id}>{s.records} records · {new Date(s.completed_at).toLocaleString()}</option>
      ))}
     </select>
    </label>
    <label>
     Opportunity
     <select aria-label="Opportunity" value={dealId} onChange={e=>{setDealId(e.target.value);setPreview(null)}}>
      <option value="">Choose an opportunity</option>
      {data.deals.map(d=><option key={d.id} value={d.id}>{d.solution.name}</option>)}
     </select>
    </label>
   </div>

   {(role==='architect'||data.administrator)&&(
    <details className="ntt-copy-details" style={{marginTop:12}}>
     <summary>Customer mapping</summary>
     <div style={{display:'flex',alignItems:'flex-end',gap:10,flexWrap:'wrap',marginTop:8}}>
      <label style={{flex:'1 1 240px',margin:0}}>
       External customer ID
       <input value={external} onChange={e=>setExternal(e.target.value)} placeholder="ServiceNow company sys_id"/>
      </label>
      <button type="button" disabled={busy||!deal||!external} onClick={()=>void act(async()=>{await api('/connections/customer-mapping',{role,kind:'servicenow',customer_id:deal?.customer_id,external_id:external});setNotice('Customer mapping saved.')})}>Confirm Mapping</button>
     </div>
    </details>
   )}

   <div className="ntt-actions">
    <button disabled={busy||!source||!deal||!['sales','architect'].includes(role)} onClick={()=>void act(async()=>{const current=await api<Deal>('/deals/'+dealId+'?role='+role);setPreview(await api<Preview>('/connections/inventory-preview',{role,snapshot_id:source,deal_id:dealId,revision:current.revision}))})}>
     {busy&&<LoaderCircle size={15} className="ntt-spin"/>}Preview inventory
    </button>
   </div>

   {preview&&(
    <div className="ntt-inventory-preview" style={{marginTop:12}}>
     <p>{preview.summary.workloads} workloads · {preview.summary.vcpu} vCPU · {preview.summary.ram_gib} GiB</p>
     <button type="button" className="ntt-primary" disabled={busy} onClick={()=>void act(async()=>{await api('/deals/'+dealId,{role,revision:preview.solution_revision,action:'intake_apply',intake_id:preview.intake_id});onOpen(dealId)})}>
      Replace workload inventory
     </button>
    </div>
   )}
  </SectionCard>
 );
}
