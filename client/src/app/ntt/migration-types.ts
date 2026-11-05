export type MigrationTarget='ntt_dpc'|'ntt_shared'|'aws'|'azure'|'gcp';
export type MigrationSourceProduct='imported'|'unknown'|'renewals'|'vvf'|'vcf';
export type MigrationLicensingBaseline={kind:'legacy_renewal'|'imported_inventory'|'renewal_comparison';requested_product:MigrationSourceProduct;effective_products:('vvf'|'vcf'|'imported')[];note:string};
export type MigrationStep='estate'|'assessment'|'architecture'|'bom'|'review';
export type MigrationMoney=number|string|null;
export type MigrationRate={rate:number|string|null;currency:string;evidence:string;version:string;as_of?:string};
export type MigrationNodeCounts={worker:number;control_plane:number;infra:number};
export type MigrationCostCategory='hardware'|'storage'|'network_security'|'backup_dr'|'managed_services'|'guest_licences'|'operations';
export type MigrationCostInput={annual:number|string|null;currency:string;evidence:string};
export type MigrationPlanningEconomics={version?:string;source_host_annual?:MigrationMoney;source_vm_annual?:MigrationMoney;storage_tb_annual?:MigrationMoney;network_vm_annual?:MigrationMoney;backup_tb_annual?:MigrationMoney;operations_vm_annual?:MigrationMoney;migration_vm_one_time?:MigrationMoney;migration_tb_one_time?:MigrationMoney;migration_fixed_one_time?:MigrationMoney};
export type MigrationTcoHorizon={years:number;source_total:MigrationMoney;target_total:MigrationMoney;savings:MigrationMoney;roi_percent:MigrationMoney;payback_months:MigrationMoney;status:string};
export type MigrationTcoYear={year:number;source_annual:MigrationMoney;target_annual:MigrationMoney;retained_annual:MigrationMoney;one_time:MigrationMoney;source_cumulative:MigrationMoney;target_cumulative:MigrationMoney;net_savings:MigrationMoney;cumulative_savings:MigrationMoney};
export type MigrationTcoScenario=Omit<MigrationTcoHorizon,'years'>&{product:string;source_annual?:MigrationMoney;source_platform_annual?:MigrationMoney;target_annual?:MigrationMoney;retained_annual?:MigrationMoney;migration_one_time?:MigrationMoney;target_setup?:MigrationMoney;yearly?:MigrationTcoYear[];horizons?:MigrationTcoHorizon[]};
export type MigrationTcoAssumption={key:string;label:string;value:MigrationMoney;unit:string;formula:string;provenance:'default'|'catalog'|'manual';version?:string;evidence?:string};
export type MigrationTcoLine={side:'source'|'target';category:string;annual:MigrationMoney;issue?:string|null;evidence?:string;provenance?:'default'|'catalog'|'manual';formula?:string};
export type MigrationSettings={
 comparison_scope?:'platform_licensing';
 target:MigrationTarget;source_product:MigrationSourceProduct;reporting_currency:'USD'|'EUR'|'INR';
 residency:'india'|'customer_rfp';consolidate_clusters:boolean;include_powered_off:boolean;
 selected_workload_ids?:string[];dr_scope:'none'|'all'|'selected';dr_workload_ids:string[];
 source_rates?:Partial<Record<'vvf'|'vcf',MigrationRate>>;
 target_rates:{ove:number|string|null;acm:number|string|null;portworx:number|string|null;aap:number|string|null;currency:string;evidence:string;version:string};
 retained_licensed_cores?:number|null;retention_evidence?:string;
 source_inventory_evidence?:string;source_vcenter_separate?:boolean;source_retention?:'all'|'none';
 node_counts?:{primary:MigrationNodeCounts;dr:MigrationNodeCounts};
 fx?:{from_currency:string;to_currency:string;rate:number|string|null;as_of:string;version:string;evidence:string};
 region?:string;snapshot_id?:string;
 management_host_count?:number;
 use_planning_defaults?:boolean;planning_economics?:MigrationPlanningEconomics;
 years?:number;cost_inputs?:{source?:Partial<Record<MigrationCostCategory,MigrationCostInput>>;target?:Partial<Record<MigrationCostCategory,MigrationCostInput>>;migration?:{one_time:number|string|null;currency:string;evidence:string}};
};
export type MigrationOptions={settings:MigrationSettings;corrections:{host_id:string;physical_cores_per_cpu:number}[];confirm_core_corrections:boolean};
export type MigrationHost={
 id:string;name:string;site?:string|null;cluster_label?:string|null;cpu_model?:string|null;
 sockets?:number|null;cores_per_socket?:number|null;physical_cores?:number|null;threads?:number|null;ram_gib?:number|null;model?:string|null;
 resolved_cores_per_socket?:number|null;resolved_physical_cores?:number|null;proposed_cores_per_socket?:number|null;proposed_physical_cores?:number|null;
 status?:string;issues?:string[];
};
export type MigrationManualHost={id:string;name:string;sockets:number;cores_per_socket:number;threads?:number};
export type GuestOsSupport={status:'assumed_supported'|'review_required'|'version_required';label:string;action:string;policy_version:string;as_of:string;sources?:{title:string;url:string}[]};
export type MigrationWorkload={
 id:string;name:string;in_scope?:boolean;vcpu?:number|null;ram_gib?:number|null;disk_gib?:number|null;guest_os?:string|null;power_state?:string|null;site?:string|null;cluster_label?:string|null;
 capacity?:{vcpu?:number|null;ram_gib?:number|null;disk_gib?:number|null;status?:string};
 compatibility?:{status:string;finding?:string;reason?:string;target?:string;checks?:{kind:string;status:string;reference?:string|null}[]};evidence_gaps?:string[];status?:string;source_site?:string|null;source_cluster?:string|null;
 guest_os_support?:GuestOsSupport;
 capacity_mapped?:boolean;review_pending?:boolean;presentation_status?:'excluded'|'capacity_pending'|'capacity_blocked'|'review_pending'|'blocked'|'ready_for_review';
};
export type MigrationSourceEstate={
 license_inventory?:{summary?:{product_names?:string[]};source_product?:string};
 source_type?:string;input_format?:string;fingerprint?:string;source_sha256?:string;hosts?:MigrationHost[];workloads?:MigrationWorkload[];
 clusters?:{name?:string;id?:string;site?:string;host_count?:number;workload_count?:number}[];
 summary?:Record<string,unknown>;selected_summary?:Record<string,unknown>;
 discrepancies?:(string|{host_id?:string;message?:string;finding?:string;code?:string})[];
 core_count?:{status:string;value:number|null;reported_value?:number|null;proposed_value?:number|null};
};
export type MigrationSourcePriceReference={url?:string;evidence?:string;version?:string;as_of?:string};
export type MigrationSourceAllocation={status:'reported_disjoint'|'unresolved'|'not_applicable';rows:{cluster:string;site:string;product:string;physical_cores:number|null;host_count:number|null;source_row:number|null}[];issues:string[];evidence:string};
export type MigrationSourceLicenseBom={version:string;purpose?:'source_evidence';included_in_future_costs?:false;status:'planning_estimate'|'incomplete';currency:string;annual:string|null;priced_subtotal:string;replacement_value:string|null;allocation?:MigrationSourceAllocation;lines:{id:string;product:string;label:string;reported_metric:string;reported_total:number|null;reported_total_text?:string|null;reported_used:number|null;quantity:number|null;unit:string;cost_basis:'subscription'|'legacy_support'|'included'|'unpriced';annual_rate:string|null;annual_rate_currency:string|null;annual:string|null;replacement_rate:string|null;replacement_currency:string|null;replacement_value:string|null;status:string;issues:string[];reference?:MigrationSourcePriceReference;replacement_reference?:MigrationSourcePriceReference;included_in?:string}[];issues:string[];assumptions:string[]};
export type MigrationLicenseScenario={licensed_cores?:number|null;product:string;label?:string;basis?:'forward_renewal';source_bom?:MigrationSourceLicenseBom;source_inventory_bom?:MigrationSourceLicenseBom;source_annual:MigrationMoney;target_annual:MigrationMoney;retained_annual:MigrationMoney;savings_annual:MigrationMoney;savings_percent:MigrationMoney;status:string;currency:string;issues:string[];assumptions?:string[];reference?:{rate:string;currency:string;evidence:string;url?:string;status:string;as_of:string}};
export type MigrationLicenseLine={product?:string;name?:string;component?:string;quantity?:number|null;unit?:string;rate?:MigrationMoney;annual?:MigrationMoney;total?:MigrationMoney;currency?:string;status?:string;basis?:string;issues?:string[]};
export type MigrationBenefitHorizon={years:number;status:string;source_total:MigrationMoney;target_total:MigrationMoney;retained_total:MigrationMoney;target_plus_retained_total:MigrationMoney;savings_total:MigrationMoney};
export type MigrationBenefitYear={year:number;source_annual:MigrationMoney;target_annual:MigrationMoney;retained_annual:MigrationMoney;savings_annual:MigrationMoney;source_cumulative:MigrationMoney;target_cumulative:MigrationMoney;retained_cumulative:MigrationMoney;target_plus_retained_cumulative:MigrationMoney;savings_cumulative:MigrationMoney};
export type MigrationBenefitScenario=Omit<MigrationLicenseScenario,'reference'>&{assumption_references?:MigrationTcoAssumption[];horizons:MigrationBenefitHorizon[];yearly:MigrationBenefitYear[]};
export type MigrationLicensingBenefit={version:string;scope:'platform_licensing';currency:string;basis:'list_planning_rates';non_licensing_assumption:'equal';non_licensing_assumption_note?:string;included:string[];excluded:string[];status:string;issue?:string;issues?:string[];assumption_references?:MigrationTcoAssumption[];target_components:{product:string;quantity:number|null;unit:string;rate:MigrationMoney;annual?:MigrationMoney;currency?:string;native_currency:string;native_annual:MigrationMoney}[];scenarios:MigrationBenefitScenario[];quote_ready:false};
export type MigrationAssessment={
 id?:string;assessment_id?:string;revision?:number;status?:string;fingerprint?:string;assessment_fingerprint?:string;
 settings?:MigrationSettings;source:MigrationSourceEstate;
 target:{target:MigrationTarget;node_counts?:{primary?:Partial<MigrationNodeCounts>&{management_host?:number};dr?:Partial<MigrationNodeCounts>&{management_host?:number}};licensing?:{status?:string;lines?:MigrationLicenseLine[];assumptions?:string[]};cloud_estimate?:{currency?:string;native_currency?:string;annual?:string|null;priced_subtotal?:string|number;monthly?:string|number;status?:string;complete?:boolean;exclusions?:string[]}};
 workloads:MigrationWorkload[];
 readiness?:{planning_ready?:number;guest_os_assumed_supported?:number;capacity_mapped:number;capacity_pending:number;review_pending:number;ready_for_review:number;review_groups?:{id:string;label:string;owner_role:string;owner_label:string;status:string;scope?:'workloads'|'platform';site_count?:number;workload_count:number;workload_ids:string[];pending_count:number;blocked_count:number;action:string}[]};
 licensing:{baseline?:MigrationLicensingBaseline;source_inventory_bom?:MigrationSourceLicenseBom;scenarios:MigrationLicenseScenario[];benefit?:MigrationLicensingBenefit;target?:MigrationLicenseLine[]|{lines:MigrationLicenseLine[]};target_lines?:MigrationLicenseLine[]};
 tco:{status:string;mode?:'planning_defaults'|'strict'|'platform_licensing';version?:string;total?:MigrationMoney;years?:number;currency?:string;scenarios?:MigrationTcoScenario[];lines?:MigrationTcoLine[];assumptions?:MigrationTcoAssumption[];assumption_counts?:{default:number;catalog:number;manual:number};target_bom?:{monthly:MigrationMoney;annual:MigrationMoney;setup:MigrationMoney;currency:string;pricebook:string;discount_percent:MigrationMoney;complete:boolean;estimated:boolean;unpriced_nodes:unknown[];annual_platform_subscriptions?:MigrationMoney;annual_non_platform?:MigrationMoney};exclusions?:string[];missing_inputs:(string|{name?:string;label?:string;reason?:string;status?:string})[]};
 issues?:string[];assumptions?:string[];
};

export const migrationTargets:{id:MigrationTarget;name:string;short:string;description:string}[]=[
 {id:'ntt_dpc',name:'NTT Dedicated Private Cloud',short:'NTT DPC',description:'OpenShift Virtualization'},
 {id:'ntt_shared',name:'NTT Shared Cloud',short:'NTT Shared',description:'Managed virtual machines'},
 {id:'aws',name:'Amazon Web Services',short:'AWS',description:'Public cloud'},
 {id:'azure',name:'Microsoft Azure',short:'Azure',description:'Public cloud'},
 {id:'gcp',name:'Google Cloud',short:'Google Cloud',description:'Public cloud'},
];
export function defaultMigrationSettings(target:MigrationTarget='ntt_dpc'):MigrationSettings{
 return {target,comparison_scope:'platform_licensing',source_product:'unknown',source_vcenter_separate:false,reporting_currency:'USD',residency:'india',consolidate_clusters:true,include_powered_off:true,dr_scope:'none',dr_workload_ids:[],management_host_count:3,use_planning_defaults:true,target_rates:{ove:2500,acm:1800,portworx:1700,aap:200,currency:'USD',evidence:'Planning rates supplied for migration assessment; commercial confirmation pending.',version:'planning-1'}};
}
export function migrationSourceProductLabel(value:string){return ({imported:'Imported licences',unknown:'Imported licences',renewals:'Compare VVF and VCF renewals',vvf:'VVF renewal',vcf:'VCF renewal',current_estate:'Current estate'} as Record<string,string>)[value]||value;}
export function migrationEvidence(value:string){return value.trim()?value:undefined;}
export function migrationRetirementPatch(value:''|'all'|'none'):Partial<MigrationSettings>{return value?{source_retention:value,retained_licensed_cores:undefined}:{source_retention:undefined};}
export function migrationRetainedCorePatch(value:string):Partial<MigrationSettings>{return {retained_licensed_cores:value===''?null:Number(value),source_retention:undefined};}
export function migrationInitialSettings(assessmentSettings:Partial<MigrationSettings>|undefined,fallback:Partial<MigrationSettings>|undefined,target:MigrationTarget='ntt_dpc'):MigrationSettings{
 const saved=assessmentSettings||fallback||{};
 const defaults=defaultMigrationSettings(saved.target||target);
 return {...defaults,...saved,source_product:saved.source_product||defaults.source_product,comparison_scope:'platform_licensing',target_rates:{...defaults.target_rates,...saved.target_rates}};
}
export function migrationSelectedIds(settings:MigrationSettings,workloads:MigrationWorkload[]){
 return settings.selected_workload_ids??workloads.filter(workload=>settings.include_powered_off||!/off|suspend/i.test(workload.power_state||'')).map(workload=>workload.id);
}
export function migrationAssessmentKey(settings:MigrationSettings,workloads:MigrationWorkload[]){
 return migrationOptionsKey({settings:{...settings,selected_workload_ids:migrationSelectedIds(settings,workloads)},corrections:[],confirm_core_corrections:false});
}
export function migrationAmount(value:MigrationMoney|undefined,currency='USD'){
 if(value===null||value===undefined||value===''||!Number.isFinite(Number(value)))return 'Not calculated';
 try{return new Intl.NumberFormat(currency==='INR'?'en-IN':'en-US',{style:'currency',currency,maximumFractionDigits:0}).format(Number(value));}catch{return `${currency} ${Number(value).toLocaleString(currency==='INR'?'en-IN':'en-US',{maximumFractionDigits:0})}`;}
}
export function migrationOptionsKey(options:MigrationOptions){
 const sort=(value:unknown):unknown=>Array.isArray(value)?value.map(sort):value&&typeof value==='object'?Object.fromEntries(Object.entries(value).sort(([a],[b])=>a.localeCompare(b)).map(([key,item])=>[key,sort(item)])):value;
 return JSON.stringify(sort(options));
}
export function migrationScenarioLabel(scenario:MigrationLicenseScenario){
 if(scenario.savings_annual===null||scenario.savings_annual===''||!Number.isFinite(Number(scenario.savings_annual)))return 'Savings not calculated';
 return Number(scenario.savings_annual)<0?'Annual licence cost increase':'Annual licence savings';
}
export function migrationInputError(settings:MigrationSettings,baseline?:MigrationLicensingBaseline):string|null{
 const validAmount=(value:unknown)=>value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))&&Number(value)>=0;
 const validDate=(value:unknown)=>{if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const date=new Date(value+'T00:00:00.000Z');return Number.isFinite(date.valueOf())&&date.toISOString().slice(0,10)===value;};
 const renewals=baseline?baseline.effective_products.some(product=>product!=='imported'):settings.source_product!=='imported';
 if(settings.source_retention&&!settings.retention_evidence?.trim())return 'Provide contract or retirement evidence for the selected source licence retirement option.';
 if(renewals){
  for(const product of ['vvf','vcf'] as const){const rate=settings.source_rates?.[product];if(rate&&(!validAmount(rate.rate)||!rate.evidence.trim()||!validDate(rate.as_of)))return `Complete the ${product.toUpperCase()} rate, price date (YYYY-MM-DD) and evidence, or use the reference price.`;}
  if(!settings.source_retention&&settings.retained_licensed_cores!=null&&(!Number.isInteger(settings.retained_licensed_cores)||settings.retained_licensed_cores<0||!settings.retention_evidence?.trim()))return 'Confirm retained licensed cores and the supporting contract or retirement evidence.';
  if(!settings.source_retention&&settings.retained_licensed_cores!=null&&settings.retained_licensed_cores>0&&settings.retained_licensed_cores<16)return 'Use zero retained cores or at least 16 physical cores for a retained renewal subscription.';
 }
 if(settings.management_host_count!==undefined&&(!Number.isInteger(settings.management_host_count)||settings.management_host_count<2||settings.management_host_count>32))return 'Use 2–32 dedicated management hosts.';
 if(settings.years!==undefined&&(!Number.isInteger(settings.years)||settings.years<1||settings.years>10))return 'Use a comparison period between 1 and 10 years.';
 if(settings.comparison_scope!=='platform_licensing')for(const [key,value] of Object.entries(settings.planning_economics||{}))if(key!=='version'&&!validAmount(value))return 'Use a non-negative planning rate, or clear the override to restore its default.';
 if(settings.fx&&(!validAmount(settings.fx.rate)||Number(settings.fx.rate)<=0||!validDate(settings.fx.as_of)||!settings.fx.evidence.trim()))return 'Complete the exchange rate, effective date (YYYY-MM-DD) and source, or clear the exchange rate.';
 if(settings.comparison_scope!=='platform_licensing')for(const side of ['source','target'] as const)for(const [category,input] of Object.entries(settings.cost_inputs?.[side]||{})){if(input&&(!validAmount(input.annual)||!input.evidence.trim()))return `Provide the ${side} ${category.replaceAll('_',' ')} amount and cost evidence, or leave both blank.`;}
 const migration=settings.cost_inputs?.migration;
 if(settings.comparison_scope!=='platform_licensing'&&migration&&(!validAmount(migration.one_time)||!migration.evidence.trim()))return 'Provide the migration amount and cost evidence, or leave both blank.';
 return null;
}
