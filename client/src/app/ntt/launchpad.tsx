'use client';
import {ArrowRight,MessageSquare,Layers3,FileSearch,ServerCog} from 'lucide-react';
export default function Launchpad({onSelect,editable}:{onSelect:(route:string)=>void;editable:boolean}){
 return <div className="ntt-launch-grid" role="region" aria-label="Start a new solution">{[
 {route:'start',icon:MessageSquare,title:'Design Together',body:'Chat, voice or document brief',cta:'Start'},
 {route:'templates',icon:Layers3,title:'Templates',body:'Pre-built starting architectures',cta:'Browse'},
 {route:'migration',icon:ServerCog,title:'VMware Migration',body:'Import RVTools & compare targets',cta:'Assess'},
 {route:'rfp',icon:FileSearch,title:'RFP Analyst',body:'Extract clauses & bid readiness',cta:'Upload RFP'}
 ].map(c=><button type="button" key={c.route} disabled={!editable&&c.route!=='rfp'} className={'ntt-launch-card '+c.route} onClick={()=>onSelect(c.route)}><span className="ntt-launch-icon" aria-hidden="true"><c.icon size={18}/></span><span className="ntt-launch-card-body"><h2>{c.title}</h2><p>{c.body}</p><span className="ntt-launch-cta">{c.cta}<ArrowRight size={13}/></span></span></button>)}</div>
}
