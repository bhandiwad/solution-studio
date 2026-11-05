import type {Role} from './types';

export type WorkflowState='draft'|'changes_requested'|'in_review'|'approved'|'release_pending'|'release_failed'|'quote_ready'|'quote_expired';
export type PendingOwner={role:Role;user_id:string|null;name:string|null;pending_since:string|null;role_pending_since:string|null;assignment_version:number;review_cycle:string;assignment_status:'assigned'|'unassigned'|'unavailable';can_claim:boolean;can_assign:boolean;can_decide?:boolean;is_mine?:boolean};
export type WorkflowAction={label:string;target:'requirements'|'reviews'|'quote'|'connections';role?:Role;action?:'reopen_review'|'prepare_review'};
export type WorkflowEvent={action:string;state?:WorkflowState;at:string|null;role?:Role;previous_owner?:{user_id:string;name:string};owner?:{user_id:string;name:string};pending_since?:string|null;ended_at?:string|null};
export type WorkflowTracking={state:WorkflowState;created_at:string|null;state_since:string|null;as_of:string;pending:PendingOwner[];next_actions:WorkflowAction[];history:WorkflowEvent[];can_view_all?:boolean};
export type Reviewer={user_id:string;name:string;roles:Role[];eligible_roles?:Role[]};
