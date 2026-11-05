import {label,type Proposal,type Solution,type Snapshot} from './types';

function display(value:unknown){
 if(value===undefined)return 'Not captured';
 if(Array.isArray(value))return value.length?value.join(', '):'None';
 if(typeof value==='boolean')return value?'Yes':'No';
 return String(value);
}

export default function WorkloadProposalChanges({proposal,solution,schema}:{proposal:Proposal;solution:Solution;schema?:Snapshot['fact_schema']}){
 if(!proposal.workload_updates?.length)return null;
 return <div aria-label="Proposed component inputs">{proposal.workload_updates.map(update=>{
  const current=solution.workload_inputs?.[update.id]||{};
  return <section key={update.id} className="ntt-captured"><strong>{solution.nodes.find(node=>node.id===update.id)?.label||update.id}</strong><dl>
   {Object.entries(update.values).map(([key,value])=><div key={key}><dt>{schema?.[key]?.label||label(key)}</dt><dd>{display(current[key])} → <b>{display(value)}</b></dd></div>)}
   {update.remove_fields.map(key=><div key={key}><dt>{schema?.[key]?.label||label(key)}</dt><dd>{display(current[key])} → <b>Clear input</b></dd></div>)}
  </dl></section>;
 })}</div>;
}
