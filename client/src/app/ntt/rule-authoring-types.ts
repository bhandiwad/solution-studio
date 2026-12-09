import type {Rule} from './types';

export type RuleCondition={field:string;op:'equals'|'in';value:string|boolean|(string|boolean)[]}|{op:'all'|'any';conditions:RuleCondition[]};
export type RuleReference={id:string;source:string;reviewed_on:string;expires_on:string;scope:{target:string;regions:string[];profile?:string;platform_version?:string;backup_product?:string;backup_version?:string;guest_os?:string[];max_hosts?:number;max_vms?:number}};
export type RuleParameter={key:string;label:string;unit:string;type:'integer'|'number';default:number|null;minimum:number;maximum:number;nullable:boolean};
export type Automation={partial?:boolean;coverage?:string|null;mode:string;adapter:string|null;supported:boolean;version?:string;required_facts:string[];parameter_schema:RuleParameter[]};
export type ConditionSchema={version:number;fields:{id:string;label:string;type:string;values:(string|boolean)[]}[]};
export type TrialResult={status:string;gate_status?:string;finding:string;missing:string[];assurance?:{status:string};calculation?:unknown};
export type RuleTestReport={expectations?:Record<string,string>;assertions?:{case_id:string;expected:string;actual:string;passed:boolean}[];affected_deals?:{id:string;name:string;revision:number;rule_ids:string[]}[];id:string;binding:{base_version:number;evaluator_version:string;evaluated_on:string};binding_hash:string;publishable:boolean;publication_issue?:string;changed_cases:number;cases:{kind:string;id:string;name:string;revision:string|number;before:Record<string,number>;after:Record<string,number>;changes:{rule_id:string;before:TrialResult|null;after:TrialResult|null}[]}[]};
export type RuleDraft={id:string;revision:number;base_version:number;operation:'upsert'|'retire';rule_id:string;rule:Rule;reason:string;status:'draft'|'published';published_version:number|null;created_by:string;created_at:string;editable?:boolean;report?:RuleTestReport|null};
export type AuthoringState={audit?:{coverage:Record<string,number>;items:{id:string;name:string;coverage:string;actions:string[];owner?:string}[]};version:number;drafts:RuleDraft[];automation:Record<string,Automation>;condition_schema:ConditionSchema;fixtures:{id:string;name:string}[];evaluator_version:string};

export function canPublishDraft(draft:RuleDraft|null,report:RuleTestReport|null,currentVersion:number,dirty:boolean){
 return Boolean(draft&&draft.status==='draft'&&draft.base_version===currentVersion&&report?.publishable&&report.binding.base_version===currentVersion&&!dirty);
}
