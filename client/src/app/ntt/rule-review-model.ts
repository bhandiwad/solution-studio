import type {RuleResult} from './types';

export function filterRuleInputs<T extends {key:string;ruleIds:string[]}>(inputs:T[],rules:RuleResult[],fields:Record<string,[string,string]>,query:string,category:string){
 const text=query.trim().toLowerCase();
 return inputs.filter(input=>(!text||[input.key,fields[input.key]?.[0],...input.ruleIds].join(' ').toLowerCase().includes(text))&&(!category||input.ruleIds.some(id=>rules.some(rule=>rule.id===id&&rule.category===category))));
}

export function pendingRuleInputs(rules:RuleResult[],known:Record<string,unknown>){
 const grouped=new Map<string,Set<string>>();
 for(const rule of rules){
  if(rule.disposition||!['unknown','violated'].includes(rule.gate_status||rule.status))continue;
  for(const key of rule.missing){
   if(!known[key])continue;
   if(!grouped.has(key))grouped.set(key,new Set());
   grouped.get(key)!.add(rule.id);
  }
 }
 return [...grouped].map(([key,ids])=>({key,ruleIds:[...ids].sort()})).sort((a,b)=>b.ruleIds.length-a.ruleIds.length||a.key.localeCompare(b.key));
}

export function needsEvidenceReview(rule:RuleResult){
 return !rule.disposition&&rule.applicability?.status!=='unknown'&&['unknown','violated'].includes(rule.gate_status||rule.status)&&
  (rule.review_ready||['manual','reference','customer_confirmation'].includes(rule.automation?.mode||''));
}

export function pendingWorkloadInputs(rules:RuleResult[],known:Record<string,unknown>){
 const grouped=new Map<string,{nodeId:string;key:string;ruleIds:Set<string>}>();
 for(const rule of rules){
  if(rule.disposition||!['unknown','violated'].includes(rule.gate_status||rule.status))continue;
  for(const path of rule.missing){
   const match=/^workload_inputs:(.+):([^:]+)$/.exec(path);
   if(!match||!known[match[2]])continue;
   if(!grouped.has(path))grouped.set(path,{nodeId:match[1],key:match[2],ruleIds:new Set()});
   grouped.get(path)!.ruleIds.add(rule.id);
  }
 }
 return [...grouped.values()].map(row=>({...row,ruleIds:[...row.ruleIds].sort()}));
}
