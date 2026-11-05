import {test,expect} from '@playwright/test';
import {guidedChoices,guidedRequest,inventorySummary,toggleGuidedChoice} from '../../src/app/ntt/guided-choices';
import type {Solution} from '../../src/app/ntt/types';
const solution=()=>({name:'Inventory',brief:'Imported estate',mode:'dedicated',region:'Mumbai',term:36,discount:0,answers:{},facts:{vm_count:42},nodes:[],edges:[],intake:{issues:[]},workloads:Array.from({length:42},(_,i)=>({name:`workload-${i}`,vcpu:4,ram_gib:8,disk_gib:100,guest_os:'Linux',site:'Mumbai',power_state:i<3?'poweredOff':'poweredOn'}))} as Solution);
test('import choices cover real workload, power, disk, backup, network and licence gaps',()=>{
 const s=solution(),before=JSON.stringify(s),groups=guidedChoices(s),all=groups.flatMap(group=>group.choices);
 expect(all.length).toBeGreaterThanOrEqual(5);
 expect(all.some(choice=>choice.label.includes('42 workloads'))).toBeTruthy();
 expect(all.some(choice=>choice.label.includes('3 powered-off'))).toBeTruthy();
 expect(groups.map(group=>group.id)).toEqual(expect.arrayContaining(['storage','backup','recovery','network','guest_licensing']));
 expect(inventorySummary(s)).toMatchObject({count:42,vcpu:168,ram:336,disk:4200,poweredOff:3});
 expect(JSON.stringify(s)).toBe(before);
});
test('contradictory choices replace one another and selecting nothing confirms nothing',()=>{
 let selected=toggleGuidedChoice({},'recovery','dr_all');
 selected=toggleGuidedChoice(selected,'recovery','dr_none');
 expect(selected).toEqual({recovery:'dr_none'});
 selected=toggleGuidedChoice(selected,'recovery','dr_none');expect(selected).toEqual({});
 expect(guidedRequest(guidedChoices(solution()),selected,'')).toBe('');
});
test('selections and typed or voice text compose a request without losing the draft',()=>{
 const groups=guidedChoices(solution()),draft='Our requirement from the microphone: private customer connectivity.';
 const request=guidedRequest(groups,{backup:'backup_all',network:'network_private'},draft);
 expect(request).toContain('all 42 imported workloads');expect(request).toContain('Propose private');expect(request.endsWith(draft)).toBeTruthy();
 expect(request.length).toBeLessThanOrEqual(1500);
 expect(guidedRequest(groups,{},draft)).toBe(draft);
});
test('answered DR and backup questions are not repeated, and stale selections are ignored',()=>{
 const s=solution();s.answers={dr_scope:'No DR requested.',backup_scope:'All imported workloads',network:'Private access'};
 const groups=guidedChoices(s);
 expect(groups.some(group=>group.id==='recovery'||group.id==='backup'||group.id==='network')).toBeFalsy();
 expect(groups.flatMap(group=>group.choices).length).toBeGreaterThanOrEqual(5);
 expect(guidedRequest(groups,{recovery:'dr_all'},'Keep current scope.')).toBe('Keep current scope.');
});
