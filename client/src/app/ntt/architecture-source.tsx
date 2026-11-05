import {Database,Network,KeyRound} from 'lucide-react';
import {sourceLicenseInventory,sourceNetworkLabel,sourceStorageInventory,workloadContext,type ArchitectureGroup,type SourceNetwork,type WorkloadContext} from './architecture';
import type {Component,Solution} from './types';

const environments:Record<string,string>={production:'Production',nonproduction:'Non-production',template:'Template',unknown:'Unclassified'};
const gib=(value:number|null)=>value===null?'Not reported':value.toLocaleString(undefined,{maximumFractionDigits:1})+' GiB';
function networkEvidence(network:SourceNetwork){
 if(network.vlanSource==='network_name'||(network.vlanId===null&&network.vlanHint!==null))return 'VLAN from network name';
 if(network.vlanStatus==='reported'||network.vlanId!==null)return 'Reported VLAN';
 return 'VLAN not reported';
}
function NetworkList({networks}:{networks:SourceNetwork[]}){
 return <ul className="ntt-source-networks">{networks.map((network,index)=><li key={network.name+network.nicLabel+index}><Network size={14}/><div><strong>{sourceNetworkLabel(network)}</strong><small>{[network.nicLabel,networkEvidence(network),network.connected===false?'Disconnected':network.connected===true?'Connected':null].filter(Boolean).join(' · ')}</small></div></li>)}</ul>;
}
export function WorkloadSource({context}:{context:WorkloadContext}){
 if(!context.imported)return null;
 return <details className="ntt-source-evidence" open><summary>Source inventory</summary><dl><div><dt>Environment</dt><dd>{environments[context.environment]}{context.environmentLabel?' · '+context.environmentLabel:''}<small>{context.environmentSource?context.environmentSource.replaceAll('_',' ')+' · ':''}{context.environmentStatus}</small></dd></div>{context.sourceFolder&&<div><dt>Folder</dt><dd>{context.sourceFolder}</dd></div>}{context.clusterLabel&&<div><dt>Cluster label</dt><dd>{context.clusterLabel}</dd></div>}</dl>{context.networks.length?<NetworkList networks={context.networks}/>:<small>Network attachments not reported.</small>}{context.storage.length>0&&<div className="ntt-source-disks"><h4>Source disks</h4>{context.storage.map((disk,index)=><div key={disk.datastoreId+disk.diskLabel+index}><Database size={13}/><span><strong>{disk.datastoreName}</strong><small>{disk.diskLabel||'Disk'} · {gib(disk.allocatedGib)} allocated</small></span></div>)}</div>}</details>;
}
export function GroupSource({solution,group}:{solution:Solution;group:ArchitectureGroup}){
 if(group.context!=='workloads'&&group.context!=='source_network')return null;
 const datastores=[...new Set(group.members.flatMap(node=>workloadContext(solution,node).storage.map(disk=>disk.datastoreName)))];
 return <div className="ntt-group-source">{group.networks?.length?<NetworkList networks={group.networks}/>:<small>Source network attachments not reported.</small>}{datastores.length>0&&<details className="ntt-source-evidence"><summary>Source datastores · {datastores.length}</summary><ul>{datastores.map(name=><li key={name}>{name}</li>)}</ul></details>}<small>Imported labels. Target isolation remains to be reviewed.</small></div>;
}
export function WorkloadSourceLabel({solution,node}:{solution:Solution;node:Component}){
 const context=workloadContext(solution,node);
 if(!context.imported)return null;
 return <small className="ntt-source-member-label">{environments[context.environment]}{context.networks.length?' · '+context.networks.map(sourceNetworkLabel).join(' / '):''}</small>;
}
export function SourceStorage({solution}:{solution:Solution}){
 const inventory=sourceStorageInventory(solution);
 if(!inventory.datastores.length)return null;
 return <details className="ntt-source-storage"><summary><Database size={14}/><span>Source storage · {inventory.datastores.length} datastores</span><small>{gib(inventory.capacityGib)} capacity</small></summary><div className="ntt-source-storage-scroll"><table><thead><tr><th>Source datastore</th><th>Capacity</th><th>Provisioned</th><th>Used</th><th>Free</th></tr></thead><tbody>{inventory.datastores.map(d=><tr key={d.id}><td><strong>{d.name}</strong><small>{d.site}</small></td><td>{gib(d.capacityGib)}</td><td>{gib(d.provisionedGib)}</td><td>{gib(d.usedGib)}</td><td>{gib(d.freeGib)}</td></tr>)}</tbody><tfoot><tr><td>Total · unique datastores</td><td>{gib(inventory.capacityGib)}</td><td>{gib(inventory.provisionedGib)}</td><td>{gib(inventory.usedGib)}</td><td>{gib(inventory.freeGib)}</td></tr></tfoot></table></div><small>Observed source storage. VM disk allocations and target storage are separate measures.</small></details>;
}
export function SourceLicensing({solution}:{solution:Solution}){
 const inventory=sourceLicenseInventory(solution);
 if(!inventory.licenses.length)return null;
 return <details className="ntt-source-storage"><summary><KeyRound size={14}/><span>Source licences · {inventory.licenses.length} records</span><small>Reported inventory</small></summary><div className="ntt-source-storage-scroll"><table><thead><tr><th>Source product</th><th>Metric</th><th>Total</th><th>Used</th><th>Expiry</th></tr></thead><tbody>{inventory.licenses.map((license,index)=><tr key={license.name+index}><td>{license.name}</td><td>{license.metric||'Not reported'}</td><td>{license.total??'Not reported'}</td><td>{license.used??'Not reported'}</td><td>{license.expiry||'Not reported'}</td></tr>)}</tbody></table></div><small>Inventory counts are not confirmed contract entitlements or physical core counts.</small></details>;
}
