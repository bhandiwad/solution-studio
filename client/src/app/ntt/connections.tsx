'use client';
import {useEffect,useState} from 'react';
import {Cable,Database,ShieldCheck,Cloud,Receipt,Building2} from 'lucide-react';
import {api,type Role,type Snapshot} from './types';
import SourceInventory from './source-inventory';

type Contract=Record<string,unknown>;
type Connection={has_credential:boolean;kind:string;name:string;purpose:string;contract:string|Contract|null;contract_description?:string;mode:string;revision:number;endpoint:string;owner:string;mapping_notes:string;status:string};
type Result={connections:Connection[];can_manage:boolean;can_confirm_contract:boolean};
const lineFields=['external_line_id','sku','quantity','unit','unit_price','total','one_time','commitment_months'];
const mapFields=(keys:string[])=>Object.fromEntries(keys.map(key=>[key,key]));
function contractTemplate(kind:string):Contract {
 if(kind==='servicenow')return {kind:'servicenow_inventory_v1',cpu_unit:'vCPU',memory_unit:'MiB',disk_unit:'GiB',fields:{vcpu:'cpu_count',memory:'ram',disk:'disk_space',guest_os:'os',customer:'company'}};
 return kind==='oracle_cpq'?{kind:'oracle_cpq_v1',version:'mapping-v1',supports_idempotency:true,pricing_precision:{unit_price_decimals:2,line_total_decimals:2,rounding:'half_up',line_total_authoritative:true},read_path:'/quotes/{quote_id}',request_fields:mapFields(['idempotency_key','release_id','release_digest','customer_id','pricebook','currency','term_months','monthly_total','setup_total','tax_basis','tax_rate_percent','monthly_tax','setup_tax','lines']),response_fields:mapFields(['quote_id','version','idempotency_key','release_id','release_digest','customer_id','pricebook','currency','term_months','monthly_total','setup_total','tax_basis','tax_rate_percent','monthly_tax','setup_tax','lines']),line_fields:mapFields(lineFields),response_line_fields:mapFields([...lineFields,'line_id'])}:{kind:'billing_read_v1',version:'billing-read-v1',schema:'ntt-subscriptions-v1',proration:'actual_days_exclusive_end'};
}
export default function Connections({role,data,onOpenDeal}:{role:Role;data?:Snapshot;onOpenDeal?:(id:string)=>void}){
 const [preview,setPreview]=useState<{kind:string;count:number;records:Record<string,unknown>[];partial_page:boolean}|null>(null);
 const [tokens,setTokens]=useState<Record<string,string>>({});
 const [contracts,setContracts]=useState<Record<string,string>>({});
 const [confirmed,setConfirmed]=useState<Record<string,boolean>>({});
 const [snapshots,setSnapshots]=useState<{id:string;kind:string;records:number;completed_at:string}[]>([]);
 const [rows,setRows]=useState<Connection[]>([]),[manage,setManage]=useState(false),[canConfirm,setCanConfirm]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 useEffect(()=>{
  api<Result>('/connections?role='+role).then(r=>{setRows(r.connections);setManage(r.can_manage);setCanConfirm(r.can_confirm_contract);setContracts({});setConfirmed({})}).catch(e=>setError(e.message));
  api<{snapshots:{id:string;kind:string;records:number;completed_at:string}[]}>('/connections/snapshots?role='+role).then(r=>setSnapshots(r.snapshots||[])).catch(()=>{});
 },[role]);
 const update=(kind:string,patch:Partial<Connection>)=>setRows(rows.map(r=>r.kind===kind?{...r,...patch}:r));
 const connectionState=(r:Connection,structured:boolean,hasContract:boolean)=>{
  const lower=(r.status||'').toLowerCase();
  if(lower.includes('failed'))return {label:'Unhealthy',pill:'ntt-pill-danger',next:'Inspect endpoint, token and permissions, then re-run authenticated read test.'};
  if(lower.includes('verified')){
   if(!structured||hasContract)return {label:'Connected',pill:'ntt-pill-ok',next:'Authenticated read verified and mapping confirmed. Ready for scoped sync or readback.'};
   return {label:'Tested',pill:'ntt-pill-info',next:'Authenticated read passed. Confirm field mapping contract before production sync.'};
  }
  if(r.endpoint||r.revision>0)return {label:'Configured',pill:'ntt-pill-warning',next:r.has_credential?'Run authenticated read test to verify connectivity.':'Add server-side bearer token and run authenticated read test.'};
  return {label:'Available',pill:'',next:'Not connected. Record HTTPS endpoint, owner and token in Connection settings.'};
 };
 async function save(r:Connection){
  setBusy(true);setError('');setNotice('');
  try{
   let changes:Record<string,unknown>={};
   if(contracts[r.kind]!==undefined){
    if(!confirmed[r.kind])throw new Error('Confirm the NTT integration contract before saving the field mapping.');
    let contract:unknown;try{contract=JSON.parse(contracts[r.kind]);}catch{throw new Error('The integration contract must be valid JSON.');}
    if(!contract||typeof contract!=='object'||Array.isArray(contract))throw new Error('The integration contract must be a JSON object.');
    changes={contract,confirm_contract:true};
   }
   const next=await api<Result>('/connections',{kind:r.kind,revision:r.revision,endpoint:r.endpoint,owner:r.owner,mapping_notes:r.mapping_notes,role,...(tokens[r.kind]?{token:tokens[r.kind]}:{}),...changes});
   setRows(next.connections);setTokens(t=>({...t,[r.kind]:''}));setContracts(state=>{const copy={...state};delete copy[r.kind];return copy});setConfirmed(c=>({...c,[r.kind]:false}));
   setNotice(r.name+' settings saved.');
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 return <><div className="ntt-page-title"><div><small className="ntt-eyebrow">WORKSPACE INTEGRATIONS</small><h1>Integrations</h1><p>Connector cards show verified state only; available or configured connectors are not live until tested and mapped.</p></div></div>{error&&<p className="ntt-alert" role="alert">{error}</p>}{notice&&<p className="ntt-notice" role="status">{notice}</p>}<div className="ntt-connector-grid">{rows.map(r=>{
  const configured=!!r.contract&&typeof r.contract==='object';
  const Icon=r.kind==='servicenow'?Database:r.kind==='oracle_cpq'||r.kind==='billing'||r.kind==='servicenow'?Receipt:r.kind==='salesforce'?Building2:r.kind==='identity'?ShieldCheck:r.kind==='capacity'?Cloud:Cable;
  const structured=r.kind==='oracle_cpq'||r.kind==='billing'||r.kind==='servicenow';
  const state=connectionState(r,structured,configured);
  const lastSync=snapshots.find(s=>s.kind===r.kind);
  return <section key={r.kind} className="ntt-panel"><div className="ntt-connector-heading"><Icon size={20}/><div><small className="ntt-eyebrow">{r.mode==='local_fixture'?'REFERENCE INVENTORY':'BUSINESS SYSTEM'}</small><h2>{r.name}</h2></div><span className={'ntt-pill '+state.pill} style={{marginLeft:'auto'}}>{state.label}</span></div>
  <div className="ntt-connector-meta">
   <div><small>Owner</small><strong>{r.owner||'Unassigned'}</strong></div>
   <div><small>Last sync</small><strong>{lastSync?`${new Date(lastSync.completed_at).toLocaleDateString()} (${lastSync.records} recs)`:'No sync recorded'}</strong></div>
   <div><small>Credentials</small><strong>{r.has_credential?'Stored in Vault':'Not configured'}</strong></div>
   <div><small>Contract / mapping</small><strong>{structured?(configured?'Confirmed · '+String((r.contract as Contract).version):'Pending confirmation'):'Standard read'}</strong></div>
  </div>
  <div className={'ntt-connector-next'+(state.label==='Unhealthy'?' unhealthy':'')}><b>Next action:</b> {state.next}</div>
  <p className="ntt-muted">{r.status}</p>
  <details><summary>Scope &amp; requirements</summary><p>{r.purpose}</p><p>{r.contract_description||(typeof r.contract==='string'?r.contract:'Business field mapping required')}</p></details><details><summary>Connection settings</summary><fieldset disabled={!manage||busy}><label>{r.kind==='oracle_cpq'?'Quote write API endpoint':'Read API endpoint'}<input aria-label={r.name+' endpoint'} value={r.endpoint} placeholder="https://instance.example.com" onChange={e=>update(r.kind,{endpoint:e.target.value})}/></label><label>Bearer token<input type="password" autoComplete="new-password" aria-label={r.name+' bearer token'} value={tokens[r.kind]||''} placeholder={r.has_credential?'Stored in Vault · leave blank to retain':'Server-side credential'} onChange={e=>setTokens({...tokens,[r.kind]:e.target.value})}/></label><label>Integration owner<input value={r.owner} onChange={e=>update(r.kind,{owner:e.target.value})}/></label><label>Mapping notes<textarea rows={3} value={r.mapping_notes} placeholder="Field mapping and scopes; no credentials." onChange={e=>update(r.kind,{mapping_notes:e.target.value})}/></label>
  {structured&&<details><summary>Field mapping · {configured?'Confirmed · '+String((r.contract as Contract).version):'NTT confirmation pending'}</summary><p>{r.kind==='oracle_cpq'?'The endpoint must honor the mapped idempotency key. Readback must confirm the customer, release, pricebook and contract term, plus every released line with its CPQ line ID, response version, unit, quantity, agreed price and tax.':r.kind==='servicenow'?'Map the customer identity and VM capacity fields. Confirm vCPU, memory and disk units before importing inventory.':'The read endpoint must return the customer, currency, billing version, billing period, active subscriptions, commitments and expiry. Proration uses actual days with the period end excluded. Billing remains responsible for invoices.'}</p>
   {contracts[r.kind]===undefined?<><button type="button" disabled={!canConfirm} onClick={()=>setContracts(c=>({...c,[r.kind]:JSON.stringify(configured?r.contract:contractTemplate(r.kind),null,2)}))}>{configured?'Edit Confirmed Mapping':'Configure Field Mapping'}</button>{configured&&<pre style={{maxHeight:260,overflow:'auto',whiteSpace:'pre-wrap'}}>{JSON.stringify(r.contract,null,2)}</pre>}</>:<><label>Integration contract JSON<textarea aria-label={r.name+' field mapping'} rows={16} spellCheck={false} style={{fontFamily:'monospace'}} value={contracts[r.kind]} onChange={e=>{setContracts(c=>({...c,[r.kind]:e.target.value}));setConfirmed(c=>({...c,[r.kind]:false}))}}/></label><label><input type="checkbox" checked={!!confirmed[r.kind]} disabled={!canConfirm} onChange={e=>setConfirmed(c=>({...c,[r.kind]:e.target.checked}))}/> NTT has approved this mapping and contract.</label><button type="button" onClick={()=>{setContracts(state=>{const copy={...state};delete copy[r.kind];return copy});setConfirmed(c=>({...c,[r.kind]:false}))}}>Cancel</button></>}
   {!canConfirm&&<p>Administrator confirmation required.</p>}</details>}
  <div className="ntt-actions"><button type="button" onClick={()=>save(r)}>Save Settings</button><button type="button" disabled={!r.revision||!r.has_credential||busy} onClick={async()=>{setBusy(true);setError('');try{const next=await api<{connections:Connection[];status:string}>('/connections/test',{kind:r.kind,revision:r.revision,role});setRows(next.connections);setNotice(next.status)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Test Authenticated Read</button>{['servicenow','salesforce','catalog'].includes(r.kind)&&<button type="button" disabled={!r.has_credential||busy} onClick={async()=>{setBusy(true);setError('');setPreview(null);try{const result=await api<{kind:string;count:number;records:Record<string,unknown>[];partial_page:boolean}>('/connections/preview',{kind:r.kind,revision:r.revision,role});setPreview(result)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Preview Data</button>}{['servicenow','salesforce','catalog'].includes(r.kind)&&<button type="button" disabled={!r.has_credential||busy} onClick={async()=>{setBusy(true);setError('');try{await api('/connections/sync',{kind:r.kind,revision:r.revision,role,request_id:crypto.randomUUID()});setNotice('Sync queued. Track progress in Operations.')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Sync Snapshot</button>}</div></fieldset></details>{preview?.kind===r.kind&&<details open><summary>{preview.count} records validated · Preview only</summary><p>{preview.partial_page?'More pages available. ':''}Confirm customer mapping before import.</p><pre style={{maxHeight:240,overflow:'auto'}}>{JSON.stringify(preview.records,null,2)}</pre></details>}{r.kind==='servicenow'&&<small>CMDB import requires confirmed customer and relationship mappings.</small>}</section>
 })}</div>{data&&onOpenDeal&&<SourceInventory role={role} data={data} onOpen={onOpenDeal} reload={notice}/>}<details className="ntt-panel" style={{marginTop:14}}><summary>Integration boundaries</summary><p>Test read checks access, not business mapping. CPQ sends released quotes and requires exact readback. Billing reads subscriptions and calculates deltas; it does not write invoices. SSO requires provisioned users and an NTT-confirmed group policy.</p></details></>
}
