'use client';
import {useEffect,useState} from 'react';
export type FactValue=string|number|boolean|string[];
export type FactSchema={label:string;type:string;values?:string[];minimum?:number;maximum?:number};

function IdentifierList({name,value,disabled,onChange}:{name:string;value?:FactValue;disabled?:boolean;onChange:(value:FactValue|undefined)=>void}){
 const [text,setText]=useState(Array.isArray(value)?value.join('\n'):'');
 const serialized=JSON.stringify(value);
 useEffect(()=>{setText(current=>JSON.stringify(parseIdentifiers(current))===serialized?current:Array.isArray(value)?value.join('\n'):'')},[serialized,value]);
 return <textarea aria-label={name} disabled={disabled} placeholder="One identifier per line" value={text} onChange={e=>{setText(e.target.value);onChange(parseIdentifiers(e.target.value))}}/>;
}

export function parseIdentifiers(text:string){
 return text.trim()?Array.from(new Set(text.split('\n').map(v=>v.trim()).filter(Boolean))):undefined;
}

export default function FactInput({schema,value,disabled,onChange}:{schema:FactSchema;value?:FactValue;disabled?:boolean;onChange:(value:FactValue|undefined)=>void}){
 const name=schema.label;
 if(schema.type==='boolean')return <select aria-label={name} disabled={disabled} value={value===undefined?'':String(value)} onChange={e=>onChange(e.target.value===''?undefined:e.target.value==='true')}><option value="">Not confirmed</option><option value="true">Yes</option><option value="false">No</option></select>;
 if(['string_list','list'].includes(schema.type))return <div>{schema.values?<div className="ntt-fact-choices" role="group" aria-label={name}>{schema.values.map(v=><label key={v}><input type="checkbox" disabled={disabled} checked={Array.isArray(value)&&value.includes(v)} onChange={e=>onChange(e.target.checked?[...(Array.isArray(value)?value:[]),v]:(Array.isArray(value)?value:[]).filter(item=>item!==v))}/><span>{v.replaceAll('_',' ')}</span></label>)}</div>:<IdentifierList name={name} disabled={disabled} value={value} onChange={onChange}/>}<div className="ntt-actions"><button type="button" disabled={disabled} onClick={()=>onChange([])}>Confirm none</button><button type="button" disabled={disabled||value===undefined} onClick={()=>onChange(undefined)}>Clear confirmation</button></div><small>{value===undefined?'Not captured':Array.isArray(value)&&value.length===0?'None confirmed':Array.isArray(value)?value.length+' selected':''}</small></div>;
 if(schema.values)return <select aria-label={name} disabled={disabled} value={String(value??'')} onChange={e=>onChange(e.target.value||undefined)}><option value="">Not confirmed</option>{schema.values.map(v=><option key={v} value={v}>{v.replaceAll('_',' ')}</option>)}</select>;
 return <input aria-label={name} disabled={disabled} type={schema.type==='number'?'number':'text'} min={schema.minimum} max={schema.maximum} step="any" value={String(value??'')} onChange={e=>onChange(e.target.value===''?undefined:schema.type==='number'?Number(e.target.value):e.target.value)}/>;
}
