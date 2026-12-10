'use client';
import type {ReactNode} from 'react';
import {ArrowLeft,Search} from 'lucide-react';

export type BadgeTone='neutral'|'info'|'ok'|'warning'|'danger';

export function PageHeader({
 eyebrow,
 title,
 subtitle,
 icon,
 back,
 meta,
 actions,
}:{
 eyebrow?:string;
 title:string;
 subtitle?:string;
 icon?:ReactNode;
 back?:{label:string;onClick:()=>void};
 meta?:ReactNode;
 actions?:ReactNode;
}){
 return (
  <header className="ntt-ui-page-header">
   {back&&(
    <button type="button" className="ntt-ui-back" onClick={back.onClick}>
     <ArrowLeft size={14} aria-hidden="true"/>
     <span>{back.label}</span>
    </button>
   )}
   <div className="ntt-ui-page-header-row">
    <div className="ntt-ui-page-header-main">
     {eyebrow&&<span className="ntt-ui-eyebrow">{eyebrow}</span>}
     <div className="ntt-ui-page-title-line">
      {icon&&<span className="ntt-ui-page-icon" aria-hidden="true">{icon}</span>}
      <h1>{title}</h1>
      {meta}
     </div>
     {subtitle&&<p className="ntt-ui-page-subtitle">{subtitle}</p>}
    </div>
    {actions&&<div className="ntt-ui-page-actions">{actions}</div>}
   </div>
  </header>
 );
}

export function StatusBadge({
 tone='neutral',
 dot=false,
 icon,
 title,
 children,
}:{
 tone?:BadgeTone;
 dot?:boolean;
 icon?:ReactNode;
 title?:string;
 children:ReactNode;
}){
 const toneClass=tone==='neutral'?'':` ntt-pill-${tone}`;
 return (
  <span className={`ntt-pill ntt-ui-badge ntt-ui-badge-${tone}${toneClass}`} title={title}>
   {dot&&<span className="ntt-ui-badge-dot" aria-hidden="true"/>}
   {icon&&<span className="ntt-ui-badge-icon" aria-hidden="true">{icon}</span>}
   <span>{children}</span>
  </span>
 );
}

export type MetricItem={
 label:string;
 value:ReactNode;
 detail?:string;
 icon?:ReactNode;
 tone?:BadgeTone;
};

export function MetricStrip({items,className=''}:{items:MetricItem[];className?:string}){
 return (
  <div className={`ntt-ui-metrics ${className}`.trim()} style={{gridTemplateColumns:`repeat(${Math.min(items.length,4)},minmax(0,1fr))`}}>
   {items.map(item=>(
    <div key={item.label} className={`ntt-ui-metric ntt-ui-metric-${item.tone||'neutral'}`}>
     <div className="ntt-ui-metric-top">
      <span className="ntt-ui-metric-label">{item.label}</span>
      {item.icon&&<span className="ntt-ui-metric-icon" aria-hidden="true">{item.icon}</span>}
     </div>
     <strong className="ntt-ui-metric-value">{item.value}</strong>
     {item.detail&&<small className="ntt-ui-metric-detail">{item.detail}</small>}
    </div>
   ))}
  </div>
 );
}

export function FilterBar({
 search,
 children,
 meta,
 actions,
 className='',
}:{
 search?:{value:string;onChange:(value:string)=>void;placeholder:string;ariaLabel?:string};
 children?:ReactNode;
 meta?:ReactNode;
 actions?:ReactNode;
 className?:string;
}){
 return (
  <div className={`ntt-ui-toolbar ${className}`.trim()}>
   <div className="ntt-ui-toolbar-left">
    {search&&(
     <label className="ntt-ui-search">
      <Search size={15} aria-hidden="true"/>
      <input
       type="search"
       aria-label={search.ariaLabel||search.placeholder}
       value={search.value}
       onChange={e=>search.onChange(e.target.value)}
       placeholder={search.placeholder}
      />
     </label>
    )}
    {children}
   </div>
   {(meta||actions)&&(
    <div className="ntt-ui-toolbar-right">
     {meta&&<span className="ntt-ui-toolbar-meta">{meta}</span>}
     {actions}
    </div>
   )}
  </div>
 );
}

export function SectionCard({
 title,
 eyebrow,
 subtitle,
 icon,
 badge,
 actions,
 flush=false,
 className='',
 ariaLabel,
 children,
}:{
 title?:ReactNode;
 eyebrow?:string;
 subtitle?:string;
 icon?:ReactNode;
 badge?:ReactNode;
 actions?:ReactNode;
 flush?:boolean;
 className?:string;
 ariaLabel?:string;
 children:ReactNode;
}){
 const hasHeader=Boolean(title||eyebrow||badge||actions);
 return (
  <section className={`ntt-ui-card${flush?' ntt-ui-card-flush':''} ${className}`.trim()} aria-label={ariaLabel}>
   {hasHeader&&(
    <header className="ntt-ui-card-header">
     <div className="ntt-ui-card-heading">
      {icon&&<span className="ntt-ui-card-icon" aria-hidden="true">{icon}</span>}
      <div>
       {eyebrow&&<span className="ntt-ui-eyebrow">{eyebrow}</span>}
       <div className="ntt-ui-card-title-row">
        {title&&<h2>{title}</h2>}
        {badge}
       </div>
       {subtitle&&<p className="ntt-ui-card-subtitle">{subtitle}</p>}
      </div>
     </div>
     {actions&&<div className="ntt-ui-card-actions">{actions}</div>}
    </header>
   )}
   <div className={flush?'ntt-ui-card-body-flush':'ntt-ui-card-body'}>{children}</div>
  </section>
 );
}

export function EmptyState({
 icon,
 title,
 description,
 action,
}:{
 icon?:ReactNode;
 title:string;
 description?:string;
 action?:ReactNode;
}){
 return (
  <div className="ntt-ui-empty">
   {icon&&<span className="ntt-ui-empty-icon" aria-hidden="true">{icon}</span>}
   <h3>{title}</h3>
   {description&&<p>{description}</p>}
   {action&&<div className="ntt-ui-empty-action">{action}</div>}
  </div>
 );
}

export function formatStatusLabel(value:string){
 const clean=value.replaceAll('_',' ').trim();
 return clean?clean[0].toUpperCase()+clean.slice(1):'Unknown';
}
