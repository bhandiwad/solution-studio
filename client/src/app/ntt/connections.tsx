'use client';
import {useEffect,useState} from 'react';
import {api,type Role} from './types';

type Contract=Record<string,unknown>;
type Connection={has_credential:boolean;kind:string;name:string;purpose:string;contract:string|Contract|null;contract_description?:string;mode:string;revision:number;endpoint:string;owner:string;mapping_notes:string;status:string};
type Result={connections:Connection[];can_manage:boolean;can_confirm_contract:boolean};
const lineFields=['external_line_id','sku','quantity','unit','unit_price','total','one_time','commitment_months'];
const mapFields=(keys:string[])=>Object.fromEntries(keys.map(key=>[key,key]));
function contractTemplate(kind:string):Contract {
 return kind==='oracle_cpq'?{kind:'oracle_cpq_v1',version:'mapping-v1',supports_idempotency:true,pricing_precision:{unit_price_decimals:2,line_total_decimals:2,rounding:'half_up',line_total_authoritative:true},read_path:'/quotes/{quote_id}',request_fields:mapFields(['idempotency_key','release_id','release_digest','customer_id','pricebook','currency','term_months','monthly_total','setup_total','tax_basis','tax_rate_percent','monthly_tax','setup_tax','lines']),response_fields:mapFields(['quote_id','version','idempotency_key','release_id','release_digest','customer_id','pricebook','currency','term_months','monthly_total','setup_total','tax_basis','tax_rate_percent','monthly_tax','setup_tax','lines']),line_fields:mapFields(lineFields),response_line_fields:mapFields([...lineFields,'line_id'])}:{kind:'billing_read_v1',version:'billing-read-v1',schema:'ntt-subscriptions-v1',proration:'actual_days_exclusive_end'};
}
export default function Connections({role}:{role:Role}){
 const [tokens,setTokens]=useState<Record<string,string>>({});
 const [contracts,setContracts]=useState<Record<string,string>>({});
 const [confirmed,setConfirmed]=useState<Record<string,boolean>>({});
 const [rows,setRows]=useState<Connection[]>([]),[manage,setManage]=useState(false),[canConfirm,setCanConfirm]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 useEffect(()=>{api<Result>('/connections?role='+role).then(r=>{setRows(r.connections);setManage(r.can_manage);setCanConfirm(r.can_confirm_contract);setContracts({});setConfirmed({})}).catch(e=>setError(e.message))},[role]);
 const update=(kind:string,patch:Partial<Connection>)=>setRows(rows.map(r=>r.kind===kind?{...r,...patch}:r));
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
 return <><div className="ntt-page-title"><div><small>WORKSPACE INTEGRATIONS</small><h1>Connections</h1></div></div>{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}<div className="ntt-connector-grid">{rows.map(r=>{
  const configured=!!r.contract&&typeof r.contract==='object';
  const structured=r.kind==='oracle_cpq'||r.kind==='billing';
  return <section key={r.kind} className="ntt-panel"><small>{r.mode==='local_fixture'?'LOCAL INVENTORY FIXTURE':'EXTERNAL SYSTEM'}</small><h2>{r.name}</h2><span className="ntt-pill">{r.status}</span><details><summary>Requirements</summary><p>{r.purpose}</p><p>{r.contract_description||(typeof r.contract==='string'?r.contract:'Business field mapping required')}</p></details><fieldset disabled={!manage||busy}><label>{r.kind==='oracle_cpq'?'Quote write API endpoint':'Read API endpoint'}<input aria-label={r.name+' endpoint'} value={r.endpoint} placeholder="https://instance.example.com" onChange={e=>update(r.kind,{endpoint:e.target.value})}/></label><label>Bearer token<input type="password" autoComplete="new-password" aria-label={r.name+' bearer token'} value={tokens[r.kind]||''} placeholder={r.has_credential?'Stored in Vault · leave blank to retain':'Server-side credential'} onChange={e=>setTokens({...tokens,[r.kind]:e.target.value})}/></label><label>Integration owner<input value={r.owner} onChange={e=>update(r.kind,{owner:e.target.value})}/></label><label>Mapping notes<textarea rows={3} value={r.mapping_notes} placeholder="Field mapping and scopes; no credentials." onChange={e=>update(r.kind,{mapping_notes:e.target.value})}/></label>
  {structured&&<details><summary>Field mapping · {configured?'Confirmed · '+String((r.contract as Contract).version):'NTT confirmation pending'}</summary><p>{r.kind==='oracle_cpq'?'The endpoint must honor the mapped idempotency key. Readback must confirm the customer, release, pricebook and contract term, plus every released line with its CPQ line ID, response version, unit, quantity, agreed price and tax.':'The read endpoint must return the customer, currency, billing version, billing period, active subscriptions, commitments and expiry. Proration uses actual days with the period end excluded. Billing remains responsible for invoices.'}</p>
   {contracts[r.kind]===undefined?<><button type="button" disabled={!canConfirm} onClick={()=>setContracts(c=>({...c,[r.kind]:JSON.stringify(configured?r.contract:contractTemplate(r.kind),null,2)}))}>{configured?'Edit confirmed mapping':'Configure field mapping'}</button>{configured&&<pre style={{maxHeight:260,overflow:'auto',whiteSpace:'pre-wrap'}}>{JSON.stringify(r.contract,null,2)}</pre>}</>:<><label>Integration contract JSON<textarea aria-label={r.name+' field mapping'} rows={16} spellCheck={false} style={{fontFamily:'monospace'}} value={contracts[r.kind]} onChange={e=>{setContracts(c=>({...c,[r.kind]:e.target.value}));setConfirmed(c=>({...c,[r.kind]:false}))}}/></label><label><input type="checkbox" checked={!!confirmed[r.kind]} disabled={!canConfirm} onChange={e=>setConfirmed(c=>({...c,[r.kind]:e.target.checked}))}/> NTT has approved this mapping and contract.</label><button type="button" onClick={()=>{setContracts(state=>{const copy={...state};delete copy[r.kind];return copy});setConfirmed(c=>({...c,[r.kind]:false}))}}>Cancel</button></>}
   {!canConfirm&&<p>Administrator confirmation required.</p>}</details>}
  <button onClick={()=>save(r)}>Save settings</button><button disabled={!r.revision||!r.has_credential||busy} onClick={async()=>{setBusy(true);setError('');try{const next=await api<{connections:Connection[];status:string}>('/connections/test',{kind:r.kind,revision:r.revision,role});setRows(next.connections);setNotice(next.status)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>Test authenticated read</button></fieldset>{r.kind==='servicenow'&&<p>Local inventory fixture. Live CMDB mapping pending.</p>}</section>
 })}</div><details className="ntt-panel"><summary>Integration boundaries</summary><p>Test read checks access, not business mapping. CPQ sends released quotes and requires exact readback. Billing reads subscriptions and calculates deltas; it does not write invoices. SSO requires provisioned users and an NTT-confirmed group policy.</p></details></>
}
