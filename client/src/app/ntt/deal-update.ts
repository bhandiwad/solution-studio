import {api,type Deal,type Role} from './types';

export async function loadDealUpdate(current:Deal|null,next:Deal,role:Role):Promise<Deal>{
 // Conversation research updates saved history while returning a proposal,
 // so its callback carries the unchanged deal and needs a fresh detail read.
 if(next===current)return api<Deal>('/deals/'+encodeURIComponent(next.id)+'?role='+role);
 // Mutation responses omit the history endpoint's optional event list. Keep
 // already fetched history for this opportunity until its next explicit read.
 return next.events===undefined&&current?.id===next.id&&current.events
  ?{...next,events:current.events}:next;
}
