'use client';
import {useEffect,useState} from 'react';

export function useWorkflowClock(asOf?:string){
 const serverTime=asOf?Date.parse(asOf):NaN;
 const [now,setNow]=useState(()=>Number.isFinite(serverTime)?serverTime:Date.now());
 useEffect(()=>{
  const started=Date.now(),base=Number.isFinite(serverTime)?serverTime:started;
  setNow(base);
  const timer=setInterval(()=>setNow(base+Date.now()-started),60000);
  return()=>clearInterval(timer);
 },[serverTime]);
 return now;
}
