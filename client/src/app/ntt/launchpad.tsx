'use client';
import {ArrowRight,MessageSquare,Layers3,FileSearch,ServerCog} from 'lucide-react';
export default function Launchpad({onSelect,editable}:{onSelect:(route:string)=>void;editable:boolean}){
 return <div className="ntt-launch-grid">{[
 {route:'start',icon:MessageSquare,title:'Design together',body:'Chat or talk',cta:'Start designing'},
 {route:'templates',icon:Layers3,title:'Solution templates',body:'Nine starting architectures',cta:'Browse templates'},
 {route:'migration',icon:ServerCog,title:'Migrate from VMware',body:'Assess your estate and compare targets',cta:'Assess migration'},
 {route:'rfp',icon:FileSearch,title:'RFP Analyst',body:'Requirements, compliance & bid review',cta:'Upload RFP'}
 ].map(c=><button key={c.route} disabled={!editable&&c.route!=='rfp'} className={'ntt-launch-card '+c.route} onClick={()=>onSelect(c.route)}><span className="ntt-launch-icon"><c.icon size={26}/></span><h2>{c.title}</h2><p>{c.body}</p><strong>{c.cta}<ArrowRight size={18}/></strong></button>)}</div>
}
