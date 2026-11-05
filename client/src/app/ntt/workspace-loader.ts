import {api,type Role,type Snapshot} from './types';

export function createWorkspaceLoader(request:(role:Role)=>Promise<Snapshot>=role=>api<Snapshot>('?role='+role,undefined,{signal:AbortSignal.timeout(45000)})){
 const pending=new Map<Role,Promise<Snapshot>>();
 return (role:Role):Promise<Snapshot>=>{
  const existing=pending.get(role);
  if(existing)return existing;
  const promise=request(role);
  pending.set(role,promise);
  const settled=()=>{if(pending.get(role)===promise)pending.delete(role)};
  void promise.then(settled,settled);
  return promise;
 };
}
