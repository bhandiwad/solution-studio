'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import {Archive,BookOpen,Check,FileText,LoaderCircle,RefreshCw,Upload,X} from 'lucide-react';
import {api,errorMessage,type Role,type Snapshot} from './types';
import {EmptyState,FilterBar,PageHeader,SectionCard,StatusBadge,formatStatusLabel,type BadgeTone} from './ui';
import './context.css';

type Entry={id:string;scope:string;customer_id:string|null;deal_id:string|null;title:string;revision:number;published_version:number|null;status:string;error:string|null;can_edit:boolean};
type Detail=Entry&{filename:string;document?:{units:{id:string;location:string;text:string}[];issues:{location:string;message:string}[]};versions:{version:number;filename:string;created_at:string}[]};
type Props={role:Role;data:Snapshot;dealId?:string;customerId?:string;onClose?:()=>void;onUse?:()=>void};

function statusTone(status:string):BadgeTone{
 if(status==='published')return 'ok';
 if(status==='failed')return 'danger';
 if(status==='processing')return 'info';
 if(status==='draft')return 'warning';
 return 'neutral';
}

export default function ContextLibrary({role,data,dealId,customerId,onClose,onUse}:Props){
 const [items,setItems]=useState<Entry[]>([]),[selected,setSelected]=useState<Detail|null>(null),[scope,setScope]=useState(dealId?'deal':'organisation'),[customer,setCustomer]=useState(customerId||data.customers[0]?.id||''),[busy,setBusy]=useState(''),[error,setError]=useState(''),[search,setSearch]=useState(''),[notice,setNotice]=useState('');
 const [showArchived,setShowArchived]=useState(false);
 const file=useRef<HTMLInputElement>(null),replacement=useRef<Entry|null>(null);

 const reload=useCallback(async()=>{
  const params=new URLSearchParams({role,...(dealId?{deal_id:dealId}:{})});
  const result=await api<{items:Entry[]}>('/context?'+params);
  setItems(result.items||[]);
 },[role,dealId]);

 useEffect(()=>{void reload().catch(e=>setError((e as Error).message))},[reload]);
 const processing=items.some(i=>i.status==='processing');
 useEffect(()=>{
  if(!processing)return;
  const timer=setInterval(()=>void reload().catch(e=>setError((e as Error).message)),2000);
  return()=>clearInterval(timer);
 },[processing,reload]);

 const open=async(item:Entry)=>{
  setBusy('open');setError('');
  try{setSelected(await api<Detail>('/context/'+item.id+'?role='+role))}
  catch(e){setError((e as Error).message)}
  finally{setBusy('')}
 };

 const upload=async(f:File)=>{
  setBusy('upload');setError('');setNotice('');
  try{
   const form=new FormData();
   form.set('file',f);
   form.set('role',role);
   form.set('scope',scope);
   if(customer)form.set('customer_id',customer);
   if(dealId)form.set('deal_id',dealId);
   if(replacement.current){
    form.set('replace_id',replacement.current.id);
    form.set('revision',String(replacement.current.revision));
   }
   const res=await fetch('/api/platform/ntt/context',{method:'POST',body:form});
   const result=await res.json();
   if(!res.ok)throw new Error(errorMessage(result.error));
   setSelected(null);
   setNotice('Uploaded. Review the extracted context when processing finishes.');
   await reload();
  }catch(e){setError((e as Error).message)}
  finally{setBusy('');replacement.current=null;if(file.current)file.current.value=''}
 };

 const action=async(kind:string)=>{
  if(!selected)return;
  setBusy(kind);setError('');
  try{
   const next=await api<Detail>('/context/'+selected.id,{role,revision:selected.revision,action:kind});
   setSelected(kind==='archive'?null:next);
   setNotice(kind==='publish'?'Context published. Saved designs remain unchanged.':kind==='archive'?'Context removed from future retrieval.':'Processing restarted.');
   await reload();
  }catch(e){setError((e as Error).message)}
  finally{setBusy('')}
 };

 const canUpload=data.administrator||(scope==='organisation'?['architect','product']:['sales','architect']).includes(role);
 const visible=items.filter(i=>(showArchived||i.status!=='archived')&&(dealId||i.scope===scope)&&(scope!=='customer'||dealId||i.customer_id===customer)&&i.title.toLowerCase().includes(search.toLowerCase()));
 const scopeLabel=(item:Entry)=>item.scope==='organisation'?'Organisation':item.scope==='customer'?`Customer · ${data.customers.find(c=>c.id===item.customer_id)?.name||'Scoped account'}`:'This deal';
 const scopeTone=(item:Entry):BadgeTone=>item.scope==='organisation'?'info':item.scope==='customer'?'neutral':'warning';

 return (
  <section className="ntt-context">
   <PageHeader
    eyebrow={dealId?'DEAL CONTEXT':'SCOPED KNOWLEDGE BASE'}
    icon={<BookOpen size={18}/>}
    title={dealId?'Deal Context':'Knowledge & Context'}
    subtitle="Reference guidelines scoped by organisation, customer or deal — never catalog pricing or approval authority."
    actions={
     <>
      {onUse&&<button type="button" onClick={onUse}>Use in Design Together</button>}
      {canUpload&&(
       <button
        type="button"
        className="ntt-primary"
        disabled={!!busy||scope==='organisation'&&!data.administrator&&!['architect','product'].includes(role)}
        onClick={()=>{replacement.current=null;file.current?.click()}}
       >
        {busy==='upload'?<LoaderCircle className="ntt-spin" size={15}/>:<Upload size={15}/>}
        Add Context
       </button>
      )}
      {onClose&&<button type="button" className="ntt-icon-btn" aria-label="Close context" onClick={onClose}><X size={16}/></button>}
     </>
    }
   />
   <input ref={file} type="file" hidden accept=".pdf,.docx,.xlsx,.csv,.txt" onChange={e=>{if(e.target.files?.[0])void upload(e.target.files[0])}}/>

   {error&&<p role="alert" className="ntt-alert">{error}</p>}
   {notice&&<p role="status" className="ntt-notice">{notice}</p>}

   <FilterBar
    className="standalone"
    search={{
     value:search,
     onChange:setSearch,
     placeholder:'Search documents…',
     ariaLabel:'Search context',
    }}
    actions={
     <>
      <button type="button" aria-label="Show archived context" aria-pressed={showArchived} onClick={()=>setShowArchived(!showArchived)}>
       <Archive size={14}/>{showArchived?'Showing Archived':'Archived'}
      </button>
      <button type="button" aria-label="Refresh context" disabled={!!busy} onClick={()=>void reload()}>
       <RefreshCw size={14} className={busy==='open'?'ntt-spin':''}/>Refresh
      </button>
     </>
    }
   >
    <select aria-label="Context scope" value={scope} onChange={e=>setScope(e.target.value)}>
     {(dealId?['deal','customer','organisation']:['organisation','customer']).map(s=>(
      <option key={s} value={s}>{s==='organisation'?'Organisation':s==='customer'?'Customer':'This deal'}</option>
     ))}
    </select>
    {scope==='customer'&&(
     <select aria-label="Context customer" value={customer} onChange={e=>setCustomer(e.target.value)} disabled={!!dealId}>
      {data.customers.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
      {customerId&&!data.customers.some(c=>c.id===customerId)&&<option value={customerId}>Current customer</option>}
     </select>
    )}
   </FilterBar>

   <div className={`ntt-context-split${selected?'':' single'}`}>
    <SectionCard
     flush
     title="Context Documents"
     badge={<StatusBadge tone="neutral">{visible.length}</StatusBadge>}
    >
     {visible.length===0?(
      <EmptyState
       icon={<FileText size={22}/>}
       title="No context documents"
       description="Upload PDF, Word, Excel, CSV or Text files to ground Design Together and RFP analysis."
       action={canUpload?<button type="button" className="ntt-primary" onClick={()=>{replacement.current=null;file.current?.click()}}><Upload size={14}/>Add Context</button>:undefined}
      />
     ):(
      <div className="ntt-ui-table-wrap">
       <table className="ntt-ui-table ntt-ui-table-clickable">
        <thead>
         <tr>
          <th>Document</th>
          {!selected&&<th>Scope</th>}
          {!selected&&<th>Version</th>}
          <th style={{textAlign:selected?'right':'left'}}>Status</th>
         </tr>
        </thead>
        <tbody>
         {visible.map(item=>(
          <tr
           key={item.id}
           tabIndex={0}
           style={selected?.id===item.id?{background:'var(--ntt-blue-soft)'}:undefined}
           onClick={()=>void open(item)}
           onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();void open(item)}}}
          >
           <td>
            <div className="ntt-table-primary">
             <span className="ntt-table-primary-icon" aria-hidden="true"><FileText size={15}/></span>
             <div className="ntt-table-primary-text">
              <span className="ntt-table-primary-title">{item.title}</span>
              <span className="ntt-table-primary-sub">
               {selected?`${scopeLabel(item)} · v${item.revision}`:''}
               {item.published_version&&item.published_version!==item.revision?`${selected?' · ':''}v${item.published_version} active`:''}
              </span>
             </div>
            </div>
           </td>
           {!selected&&<td><StatusBadge tone={scopeTone(item)}>{scopeLabel(item)}</StatusBadge></td>}
           {!selected&&<td style={{whiteSpace:'nowrap'}}><span className="ntt-table-code">v{item.revision}</span></td>}
           <td style={{textAlign:selected?'right':'left'}}>
            <StatusBadge
             tone={statusTone(item.status)}
             dot={item.status!=='processing'}
             icon={item.status==='processing'?<LoaderCircle size={12} className="ntt-spin"/>:undefined}
            >
             {formatStatusLabel(item.status)}
            </StatusBadge>
           </td>
          </tr>
         ))}
        </tbody>
       </table>
      </div>
     )}
    </SectionCard>

    {selected&&(
     <SectionCard
      eyebrow={scopeLabel(selected)}
      title={selected.title}
      subtitle={`Source: ${selected.filename} · Revision v${selected.revision}`}
      badge={<StatusBadge tone={statusTone(selected.status)} dot>{formatStatusLabel(selected.status)}</StatusBadge>}
      actions={<button type="button" className="ntt-icon-btn" onClick={()=>setSelected(null)} aria-label="Close document preview"><X size={16}/></button>}
     >
      <div className="ntt-actions" style={{marginTop:0,marginBottom:14}}>
       {selected.can_edit&&(
        <>
         {selected.status==='draft'&&(
          <button type="button" className="ntt-primary" disabled={!!busy} onClick={()=>void action('publish')}>
           <Check size={14}/>Publish Context
          </button>
         )}
         <button type="button" disabled={!!busy} onClick={()=>{replacement.current=selected;file.current?.click()}}>
          <Upload size={14}/>Replace
         </button>
         {['failed','processing'].includes(selected.status)&&(
          <button type="button" disabled={!!busy} onClick={()=>void action('retry')}>Retry Processing</button>
         )}
         {selected.status!=='archived'&&(
          <button type="button" disabled={!!busy} onClick={()=>void action('archive')}>
           <Archive size={14}/>Archive
          </button>
         )}
        </>
       )}
       {busy&&<LoaderCircle className="ntt-spin" size={16}/>}
      </div>

      {selected.error&&<p role="alert" className="ntt-alert">{selected.error}</p>}
      {!!selected.document?.issues.length&&(
       <details className="ntt-copy-details" style={{marginBottom:10}}>
        <summary>{selected.document.issues.length} extraction notes</summary>
        {selected.document.issues.map((issue,i)=><p key={i}><b>{issue.location}</b> · {issue.message}</p>)}
       </details>
      )}
      <details className="ntt-copy-details" style={{marginBottom:14}}>
       <summary>Versions · {selected.versions.length}</summary>
       {selected.versions.map(v=><p key={v.version}>v{v.version} · {v.filename} · {new Date(v.created_at).toLocaleDateString()}</p>)}
      </details>

      <div style={{display:'grid',gap:10}}>
       {selected.document?.units.slice(0,120).map(unit=>(
        <div className="ntt-context-passage" key={unit.id}>
         <small>{unit.location}</small>
         <p>{unit.text}</p>
        </div>
       ))}
      </div>
      {selected.document&&selected.document.units.length>120&&(
       <small style={{display:'block',marginTop:10}}>Showing the first 120 passages. All passages are available to scoped retrieval.</small>
      )}
     </SectionCard>
    )}
   </div>
  </section>
 );
}
