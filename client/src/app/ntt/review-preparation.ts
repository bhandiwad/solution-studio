import {api,type Deal,type Role} from './types';

export async function loadReviewPreparation(deal:Deal,dirty:boolean,role:Role):Promise<Deal>{
 if(dirty)throw new Error('Save the solution before requesting a review.');
 const current=await api<Deal>('/deals/'+deal.id+'?role='+role);
 if(!['draft','changes_requested'].includes(current.status))throw new Error('This revision is already in review. Reopen the opportunity to see its current status.');
 if(!current.review_plan)throw new Error('Review preparation is unavailable. Reload the opportunity and try again.');
 return current;
}
