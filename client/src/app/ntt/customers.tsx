'use client';
import {useEffect,useMemo,useState} from 'react';
import {Building2,CloudDownload,Edit3,Link2,LoaderCircle,Plus,Users} from 'lucide-react';
import {api,type Role,type Customer} from './types';
import {EmptyState,FilterBar,MetricStrip,PageHeader,SectionCard,StatusBadge,type BadgeTone} from './ui';

type CRM={snapshot_id?:string;accounts:{external_id:string;name:string;customer_id?:string}[]};
type Account=Customer&{owner?:string;origin?:string;revision?:number};

function originMeta(origin?:string):{label:string;tone:BadgeTone}{
 if(origin==='salesforce')return {label:'Salesforce',tone:'info'};
 if(origin==='manual')return {label:'Workspace record',tone:'ok'};
 if(origin==='legacy')return {label:'Existing account',tone:'neutral'};
 return {label:'Planning profile',tone:'neutral'};
}

export default function Customers({role,onSaved}:{role:Role;onSaved:()=>void}){
 const [rows,setRows]=useState<Account[]>([]),[canManage,setCanManage]=useState(false),[query,setQuery]=useState(''),[originFilter,setOriginFilter]=useState('all'),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [crm,setCRM]=useState<CRM|null>(null);
 const [draft,setDraft]=useState<{id:string;name:string;industry:string;owner:string;revision:number}|null>(null);

 const load=()=>api<{customers?:Account[];can_manage?:boolean}>('/customers?role='+role).then(r=>{
  setRows(Array.isArray(r.customers)?r.customers:[]);
  setCanManage(Boolean(r.can_manage));
 });
 useEffect(()=>{void load().catch(e=>setError(e.message))},[role]);

 const filtered=useMemo(()=>rows.filter(r=>{
  const matchOrigin=originFilter==='all'||(r.origin||'planning')===originFilter;
  const matchText=`${r.name} ${r.industry||''} ${r.owner||''}`.toLowerCase().includes(query.toLowerCase());
  return matchOrigin&&matchText;
 }),[rows,originFilter,query]);

 async function save(){
  if(!draft)return;
  setBusy(true);setError('');
  try{
   await api('/customers',{...draft,role});
   setDraft(null);
   await load();
   onSaved();
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }

 const salesforceCount=rows.filter(r=>r.origin==='salesforce').length;
 const manualCount=rows.filter(r=>r.origin==='manual').length;

 return (
  <>
   <PageHeader
    eyebrow="ACCOUNT DIRECTORY"
    icon={<Building2 size={18}/>}
    title="Customers"
    subtitle="Manage workspace customer accounts and link synced Salesforce accounts for scoped opportunities and context."
    actions={canManage?(
     <button type="button" className="ntt-primary" onClick={()=>setDraft({id:crypto.randomUUID(),name:'',industry:'',owner:'',revision:0})}>
      <Plus size={15}/>Add Customer
     </button>
    ):undefined}
   />

   {error&&<p className="ntt-alert" role="alert">{error}</p>}

   <MetricStrip
    items={[
     {label:'Total Accounts',value:rows.length,detail:'Available for new opportunities',icon:<Building2 size={15}/>,tone:'info'},
     {label:'Salesforce Linked',value:salesforceCount,detail:'Synced from CRM snapshots',icon:<Link2 size={15}/>,tone:'ok'},
     {label:'Workspace Records',value:manualCount,detail:'Created directly in Studio',icon:<Users size={15}/>,tone:'neutral'},
    ]}
   />

   <SectionCard
    flush
    title="Customer Accounts"
    badge={<StatusBadge tone="neutral">{filtered.length}</StatusBadge>}
   >
    <FilterBar
     search={{
      value:query,
      onChange:setQuery,
      placeholder:'Search customers…',
      ariaLabel:'Search customers',
     }}
     actions={
      <select aria-label="Filter by account source" value={originFilter} onChange={e=>setOriginFilter(e.target.value)}>
       <option value="all">All sources</option>
       <option value="salesforce">Salesforce</option>
       <option value="manual">Workspace record</option>
       <option value="legacy">Existing account</option>
      </select>
     }
    />

    {filtered.length>0?(
     <div className="ntt-ui-table-wrap">
      <table className="ntt-ui-table">
       <thead>
        <tr>
         <th>Customer</th>
         <th>Industry</th>
         <th>Account Owner</th>
         <th>Source</th>
         {canManage&&<th style={{textAlign:'right'}}>Actions</th>}
        </tr>
       </thead>
       <tbody>
        {filtered.map(r=>{
         const meta=originMeta(r.origin);
         return (
          <tr key={r.id}>
           <td>
            <div className="ntt-table-primary">
             <span className="ntt-table-primary-icon" aria-hidden="true"><Building2 size={15}/></span>
             <div className="ntt-table-primary-text">
              <span className="ntt-table-primary-title">{r.name}</span>
              {r.location&&<span className="ntt-table-primary-sub">{r.location}{r.contract?` · ${r.contract}`:''}</span>}
             </div>
            </div>
           </td>
           <td>{r.industry||<span className="ntt-muted">Not set</span>}</td>
           <td>{r.owner||<span className="ntt-muted">Unassigned</span>}</td>
           <td><StatusBadge tone={meta.tone} dot>{meta.label}</StatusBadge></td>
           {canManage&&(
            <td style={{textAlign:'right'}}>
             {r.origin==='manual'?(
              <button type="button" onClick={()=>setDraft({id:r.id,name:r.name,industry:r.industry,owner:r.owner||'',revision:r.revision||1})}>
               <Edit3 size={13}/>Edit
              </button>
             ):(
              <span className="ntt-muted">Managed externally</span>
             )}
            </td>
           )}
          </tr>
         );
        })}
       </tbody>
      </table>
     </div>
    ):(
     <EmptyState
      icon={<Building2 size={22}/>}
      title={rows.length?'No matching customers':'No customers yet'}
      description={rows.length?'Try clearing your search or source filter.':'Add your first customer to start an opportunity.'}
      action={
       rows.length?(
        <button type="button" onClick={()=>{setQuery('');setOriginFilter('all')}}>Clear filters</button>
       ):canManage?(
        <button type="button" className="ntt-primary" onClick={()=>setDraft({id:crypto.randomUUID(),name:'',industry:'',owner:'',revision:0})}>
         <Plus size={15}/>Add Customer
        </button>
       ):undefined
      }
     />
    )}
   </SectionCard>

   {canManage&&(
    <SectionCard
     flush={Boolean(crm&&crm.accounts.length)}
     title="Salesforce Synced Accounts"
     subtitle="Import accounts from completed Salesforce integration snapshots into this workspace."
     actions={
      <button
       type="button"
       disabled={busy}
       onClick={async()=>{
        setBusy(true);setError('');
        try{setCRM(await api<CRM>('/connections/accounts?role='+role))}
        catch(e){setError((e as Error).message)}
        finally{setBusy(false)}
       }}
      >
       {busy?<LoaderCircle size={14} className="ntt-spin"/>:<CloudDownload size={14}/>}
       Browse Synced Accounts
      </button>
     }
    >
     {!crm?(
      <p className="ntt-muted" style={{margin:0}}>Click Browse Synced Accounts to inspect records from the latest Salesforce sync snapshot.</p>
     ):!crm.accounts.length?(
      <EmptyState
       icon={<CloudDownload size={20}/>}
       title="No completed account sync"
       description="Configure and sync Salesforce in Integrations to import CRM accounts here."
      />
     ):(
      <div className="ntt-ui-table-wrap">
       <table className="ntt-ui-table">
        <thead>
         <tr>
          <th>Account Name</th>
          <th>External ID</th>
          <th>Status</th>
          <th style={{textAlign:'right'}}>Action</th>
         </tr>
        </thead>
        <tbody>
         {crm.accounts.map(a=>(
          <tr key={a.external_id}>
           <td><span className="ntt-table-primary-title">{a.name}</span></td>
           <td><span className="ntt-table-code">{a.external_id}</span></td>
           <td>{a.customer_id?<StatusBadge tone="ok" dot>Linked</StatusBadge>:<StatusBadge tone="neutral">Available</StatusBadge>}</td>
           <td style={{textAlign:'right'}}>
            {a.customer_id?(
             <span className="ntt-muted">Already in directory</span>
            ):(
             <button
              type="button"
              disabled={busy}
              onClick={async()=>{
               setBusy(true);setError('');
               try{
                await api('/connections/accounts',{role,snapshot_id:crm.snapshot_id,external_id:a.external_id});
                await load();
                setCRM(await api<CRM>('/connections/accounts?role='+role));
                onSaved();
               }catch(e){setError((e as Error).message)}
               finally{setBusy(false)}
              }}
             >
              <Plus size={13}/>Add Customer
             </button>
            )}
           </td>
          </tr>
         ))}
        </tbody>
       </table>
      </div>
     )}
    </SectionCard>
   )}

   {draft&&(
    <div className="ntt-modal-backdrop">
     <section className="ntt-modal ntt-customer-dialog" role="dialog" aria-modal="true" aria-label="Customer record">
      <small className="ntt-ui-eyebrow">CUSTOMER RECORD</small>
      <h2 style={{marginTop:4}}>{draft.revision?'Edit Customer':'New Customer'}</h2>
      <form onSubmit={e=>{e.preventDefault();void save()}} style={{display:'grid',gap:12,marginTop:12}}>
       {(['name','industry','owner'] as const).map(field=>(
        <label key={field}>
         {field==='name'?'Customer name':field==='industry'?'Industry':'Account owner'}
         <input
          autoFocus={field==='name'}
          required={field==='name'}
          maxLength={field==='industry'?100:200}
          value={draft[field]}
          onChange={e=>setDraft({...draft,[field]:e.target.value})}
         />
        </label>
       ))}
       <div className="ntt-actions" style={{justifyContent:'flex-end'}}>
        <button type="button" disabled={busy} onClick={()=>setDraft(null)}>Cancel</button>
        <button className="ntt-primary" disabled={busy} type="submit">
         {busy&&<LoaderCircle className="ntt-spin" size={14}/>}
         Save Customer
        </button>
       </div>
      </form>
     </section>
    </div>
   )}
  </>
 );
}
