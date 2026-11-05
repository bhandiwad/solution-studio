"""Workload calculations with explicit scope; no commercial rights are inferred."""
import calendar
from contextvars import ContextVar
from datetime import date
from functools import wraps
import math

REGISTRY = {}
REQUIRED_FACTS = {}
PARTIAL = {}
FACT_SCHEMA = {}
PARAMETER_SCHEMAS = {}
_ACTIVE_WORKLOAD = ContextVar('ntt_rule_workload_scope', default=None)


def _fact(key, label, kind='number', *, minimum=0, maximum=1e9, values=None):
    entry = {'label': label, 'type': kind}
    if kind == 'number': entry.update(minimum=minimum, maximum=maximum)
    if values is not None: entry['values'] = values
    FACT_SCHEMA[key] = entry
    return key


def _parameter(rule, key, label, default, unit, minimum, maximum, integer=False):
    PARAMETER_SCHEMAS.setdefault(rule, []).append({'key': key, 'label': label, 'type': 'integer' if integer else 'number',
        'default': default, 'unit': unit, 'minimum': minimum, 'maximum': maximum, 'nullable': False})


def _adapter(*ids, facts=(), partial=None):
    def decorate(fn):
        for ident in ids:
            REGISTRY[ident] = fn; REQUIRED_FACTS[ident] = list(facts)
            if partial: PARTIAL[ident] = partial
        return fn
    return decorate


def _finish(solution, finding, rows=(), failures=(), missing=(), *, formula=None, reviewable=()):
    from .rule_automation import _out
    result = _out('violated' if failures else 'unknown' if missing else 'satisfied', finding,
        inputs={'facts': solution.get('facts', {})}, missing=sorted(set(missing)),
        calculation={'rows': list(rows), 'failures': list(failures)},
        entity_ids=[r['node'] for r in rows if r.get('node')], formula=formula)
    result['reviewable_missing'] = sorted(set(reviewable) & set(missing))
    return result


def _catalog(solution):
    from .catalog import items_for
    return items_for(solution.get('pricebook'))


def _records(solution):
    return {r.get('node_id') or f'intake-{i+1}': r for i, r in enumerate(solution.get('workloads', []))}


def _guests(solution):
    from .rule_automation import _vm_nodes
    meta = solution.get('management', {}).get('nodes', {})
    return [n for n in _vm_nodes(solution) if meta.get(n['id'], {}).get('role') not in ('control_plane', 'infra')]


def _capacity(solution, node):
    item = _catalog(solution).get(node.get('sku'), {})
    record = _records(solution).get(node['id']) or _records(solution).get(node.get('recovery_of'), {})
    if record:
        return {'vcpu': record.get('vcpu'), 'ram_gib': record.get('ram_gib')}
    return {'vcpu': item.get('cpu') or None, 'ram_gib': item.get('memory') or None}


def _engine(solution, node):
    from .rule_context import ENGINE_ALIASES
    record = _records(solution).get(node['id']) or _records(solution).get(node.get('recovery_of'), {})
    aliases = {'db': 'postgresql', 'mysql': 'mysql', 'mongodb': 'mongodb', 'kafka': 'kafka',
               'rabbitmq': 'rabbitmq', 'redis': 'redis', 'sql': 'sqlserver', 'sqlserver': 'sqlserver', 'oracle': 'oracle'}
    code=node.get('template_sku') or node.get('sku','')
    for prefix,engine in [('NTT-DB-PG','postgresql'),('NTT-DB-MYSQL','mysql'),('NTT-DB-MONGO','mongodb'),
                          ('NTT-DB-MSSQL','sqlserver'),('NTT-DB-SQL','sqlserver'),('NTT-DB-ORA','oracle'),
                          ('NTT-MSG-KAFKA','kafka'),('NTT-MSG-RABBIT','rabbitmq'),('NTT-MSG-RMQ','rabbitmq'),
                          ('NTT-CACHE-REDIS','redis'),('NTT-SAP-HANA','sap_hana'),('NTT-SAP-APP','sap')]:
        if code.startswith(prefix):return engine
    if node.get('sku') in aliases:return aliases[node['sku']]
    mapped=solution.get('workload_inputs',{}).get(node['id'],{}).get('application_engine')
    value = str(mapped or record.get('engine') or record.get('software') or node.get('software') or '').lower()
    return ENGINE_ALIASES.get(value)


def _services(solution, engines):
    return [n for n in solution.get('nodes', []) if _engine(solution, n) in engines]


def _scope(solution, nodes, key):
    """Flat inputs may describe one explicit component, never an entire estate."""
    chosen = solution.get('facts', {}).get(key)
    active = _ACTIVE_WORKLOAD.get()
    if active and active == (key, chosen):
        node = next((n for n in nodes if n['id'] == chosen), None)
        return node, [] if node else ['matching_workload']
    if not chosen and len(nodes) == 1: return nodes[0], []
    selected = next((n for n in nodes if n['id'] == chosen), None)
    missing = [key] if selected is None else []
    missing.extend('workload_inputs:' + n['id'] for n in nodes if not selected or n['id'] != selected['id'])
    if not nodes:
        missing.append('matching_workload')
        missing.extend('workload_inputs:'+node['id']+':application_engine' for node in _guests(solution) if _engine(solution,node) is None)
    return selected, missing


def _numbers(solution, keys):
    from .rule_automation import _numeric
    values = {}; missing = []
    for key in keys:
        spec = FACT_SCHEMA[key]
        value = _numeric(solution.get('facts', {}), key, minimum=spec.get('minimum', 0), maximum=spec.get('maximum', 1e9))
        if value is None: missing.append(key)
        values[key] = value
    return values, missing


def _text(solution, key, missing):
    value = solution.get('facts', {}).get(key)
    if not isinstance(value, str) or not value.strip(): missing.append(key); return None
    allowed = FACT_SCHEMA.get(key, {}).get('values')
    if allowed and value not in allowed: raise ValueError('Choose a valid ' + key + '.')
    return value.strip()


def _hosts(solution, zone=None):
    meta = solution.get('management', {}).get('nodes', {})
    return [(n, meta[n['id']].get('host_profile', {})) for n in solution.get('nodes', [])
            if meta.get(n['id'], {}).get('role') == 'worker' and (zone is None or n.get('zone') == zone)]


def _linked(solution, source, target):
    return any(e.get('source') == source and e.get('target') == target for e in solution.get('edges', []))


def _boolean(solution, key, missing):
    value = solution.get('facts', {}).get(key)
    if value is None: missing.append(key); return None
    if type(value) is not bool: raise ValueError(key + ' must be true or false.')
    return value


def _whole(value, key):
    if value is not None and value % 1: raise ValueError(key + ' must be a whole number.')
    return value


def _storage_capacity(solution, node, missing):
    item = _catalog(solution).get(node.get('sku'), {})
    unit = item.get('unit', '').replace(' / month', '').replace('/month', '')
    if item.get('category') != 'Storage': return None
    if unit in ('GiB', 'GB'):
        return node.get('quantity', 0) if 'GiB' in unit else node.get('quantity', 0) * 1e9 / 2**30
    if unit in ('TB', 'TB planning scope'): return node.get('quantity', 0) * 1e12 / 2**30
    if unit == 'TiB': return node.get('quantity', 0) * 1024
    missing.append('storage_capacity_unit:' + node['id'])
    return None


for key, label in [('rightsizing_workload_id','Rightsizing workload ID'), ('database_workload_id','Database workload ID'),
                   ('messaging_workload_id','Messaging workload ID'), ('sap_workload_id','SAP workload ID'),
                   ('analytics_workload_id','Analytics workload ID')]: _fact(key, label, 'text')

_parameter('CMP-002','compute_ratio_max','Compute-family maximum RAM/vCPU',2.5,'GiB/vCPU',.1,100)
_parameter('CMP-002','general_ratio_max','General-family maximum RAM/vCPU',5,'GiB/vCPU',.1,100)
_parameter('CMP-002','memory_ratio_max','Memory-family maximum RAM/vCPU',9,'GiB/vCPU',.1,100)


@_adapter('CMP-002')
def flavour_families(rule, solution, parameters):
    from .builder import TEMPLATES
    breaks = [parameters.get(k, v) for k, v in [('compute_ratio_max',2.5),('general_ratio_max',5),('memory_ratio_max',9)]]
    if not 0 < breaks[0] < breaks[1] < breaks[2]: raise ValueError('Flavour ratio thresholds must increase.')
    rows, failures, missing = [], [], []
    for node in _guests(solution):
        size = _capacity(solution, node); item = _catalog(solution).get(node.get('sku'), {})
        if not size['vcpu'] or not size['ram_gib']: missing.append('workload_sizing:' + node['id']); continue
        ratio = size['ram_gib'] / size['vcpu']; expected = next((family for family, limit in zip(('C','G','M'), breaks) if ratio <= limit), 'X')
        template = TEMPLATES.get(node.get('template_sku') or item.get('sku'), {})
        selected = template.get('attributes', {}).get('family')
        if not selected: missing.append('catalog_flavour_family:' + node['id'])
        elif selected != expected: failures.append(node['id'])
        rows.append({'node': node['id'], **size, 'ratio': ratio, 'required_family': expected, 'selected_family': selected})
    return _finish(solution, 'Family selection uses both workload dimensions; unknown catalog families are not assumed.', rows, failures, missing or ([] if rows else ['workload_sizing']), formula='RAM GiB / vCPU → C, G, M or X')


for key, label, maximum in [('measured_p95_cpu_pct','Measured peak-period p95 CPU (%)',100),('measured_p95_ram_gib','Measured p95 RAM used (GiB)',1e7),('application_min_vcpu','Application minimum vCPU',100000),('application_min_ram_gib','Application minimum RAM (GiB)',1e7)]: _fact(key,label,maximum=maximum)
_fact('measurement_covers_peak','Measurement covers the workload peak','boolean')
_fact('measurement_source','Measurement report reference','text')
_parameter('CMP-003','target_cpu_util_pct','Target CPU utilization',70,'%',1,100)
_parameter('CMP-003','ram_headroom_factor','RAM headroom factor',1.2,'x',1,10)


@_adapter('CMP-003','CMP-004',facts=('rightsizing_workload_id','application_min_vcpu','application_min_ram_gib'),partial='Rightsizing is a separate calculated option; measured scope and vendor minima need scoped review, and no design is changed.')
def rightsizing(rule, solution, parameters):
    node, missing = _scope(solution, _guests(solution), 'rightsizing_workload_id'); rows=[]; failures=[]; reviewable=[]
    fields=['application_min_vcpu','application_min_ram_gib']
    if rule['id']=='CMP-003': fields += ['measured_p95_cpu_pct','measured_p95_ram_gib']
    values, absent = _numbers(solution, fields); missing += absent
    if node:
        capacity = _capacity(solution,node)
        if not all(capacity.values()): missing.append('workload_sizing:'+node['id'])
        elif not absent:
            if rule['id']=='CMP-004':
                if capacity['vcpu']<values['application_min_vcpu'] or capacity['ram_gib']<values['application_min_ram_gib']: failures.append(node['id'])
                rows.append({'node':node['id'],**capacity,'minimum_vcpu':values['application_min_vcpu'],'minimum_ram_gib':values['application_min_ram_gib']})
            else:
                facts=solution.get('facts',{})
                if facts.get('measurement_covers_peak') is not True: missing.append('measurement_covers_peak')
                _text(solution,'measurement_source',missing)
                if node.get('quantity',1)!=1: missing.append('per_instance_peak_measurements:'+node['id'])
                cpu=max(math.ceil(values['measured_p95_cpu_pct']*capacity['vcpu']/parameters.get('target_cpu_util_pct',70)),math.ceil(values['application_min_vcpu']),1)
                ram=max(values['measured_p95_ram_gib']*parameters.get('ram_headroom_factor',1.2),values['application_min_ram_gib'])
                rows.append({'node':node['id'],'option_a':capacity,'option_b':{'vcpu':cpu,'ram_gib':round(ram,3)},'automatically_applied':False})
                missing += ['rightsizing_measurement_review:'+node['id'],'rightsized_catalog_bom_delta:'+node['id']]
                reviewable.append('rightsizing_measurement_review:'+node['id'])
        reviewable.append('application_minimum_reference:'+node['id']);missing.append('application_minimum_reference:'+node['id'])
    return _finish(solution,'Compare the measured option with unchanged like-for-like sizing. A utilization average never establishes vendor minimums.',rows,failures,missing,formula='ceil(p95 CPU % × current vCPU / target CPU %); max(p95 RAM × headroom, application minimum)',reviewable=reviewable)


@_adapter('CMP-008',partial='Physical and allocatable CPU are compared; permitted service-tier overcommit still needs an approved catalog reference.')
def overcommit(rule, solution, parameters):
    rows=[]; missing=[]; failures=[]; reviewable=[]
    sensitive=[n for n in solution.get('nodes',[]) if _engine(solution,n) in {'oracle','sqlserver','postgresql','mysql','sap','sap_hana'}]
    for workload in sensitive:
        if not any(_linked(solution, workload['id'], host['id']) for host, _ in _hosts(solution,workload.get('zone'))):
            missing.append('sensitive_workload_host_pool:' + workload['id'])
    for node,profile in _hosts(solution):
        cores=profile.get('physical_cores'); allocated=profile.get('allocatable_vcpu')
        if not cores or not allocated: missing.append('host_cpu_capacity:'+node['id']);continue
        ratio=allocated/cores
        sensitive_pool=any(_linked(solution,w['id'],node['id']) for w in sensitive)
        if sensitive_pool and ratio>1: failures.append(node['id'])
        if ratio>1:
            key='approved_catalog_overcommit_tier:'+node['id'];missing.append(key);reviewable.append(key)
        key='cpu_utilization_report:'+node['id'];missing.append(key);reviewable.append(key)
        rows.append({'node':node['id'],'physical_cores':cores,'allocatable_vcpu':allocated,'effective_ratio':ratio,'latency_sensitive_pool':sensitive_pool})
    return _finish(solution,'Allocated vCPU is not physical-core entitlement. Existing planning capacity is unchanged; a sensitive workload cannot rely on CPU overcommit.',rows,failures,missing or ([] if rows else ['host_cpu_capacity']),reviewable=reviewable)


_parameter('CMP-011','monster_vm_vcpu','Dedicated-placement vCPU threshold',32,'vCPU',1,100000,True)
_parameter('CMP-011','monster_vm_ram_gib','Dedicated-placement RAM threshold',512,'GiB',1,1e7)
_fact('single_tenancy_required','Customer requires single tenancy','boolean')


@_adapter('CMP-011',partial='Capacity and declared isolation triggers are checked; BYOL mobility rights require a commercial review.')
def dedicated_placement(rule, solution, parameters):
    rows=[]; missing=[]; failures=[]; facts=solution.get('facts',{})
    for node in _guests(solution):
        size=_capacity(solution,node)
        if not all(size.values()):missing.append('workload_sizing:'+node['id']);continue
        required=facts.get('single_tenancy_required') is True or size['vcpu']>parameters.get('monster_vm_vcpu',32) or size['ram_gib']>parameters.get('monster_vm_ram_gib',512) or _engine(solution,node)=='oracle'
        dedicated=node.get('placement',solution.get('mode'))=='dedicated'
        if required and not dedicated:failures.append(node['id'])
        rows.append({'node':node['id'],**size,'dedicated_required':required,'dedicated_selected':dedicated})
    if facts.get('byol') is True:missing.append('commercial_mobility_rights')
    if facts.get('single_tenancy_required') is None:missing.append('single_tenancy_required')
    return _finish(solution,'Large workloads and explicit isolation requirements need dedicated placement; BYOL rights are never inferred.',rows,failures,missing or ([] if rows else ['workloads']),reviewable=['commercial_mobility_rights'])


_fact('ha_member_host_ids','HA member physical hosts','string_list')
_fact('physical_rack_id','Physical host rack or independent failure-domain ID','text')


def _appliance_redundancy(solution, rows, failures, missing):
    """Validate declared members against the actual DPC host graph, not labels."""
    meta=solution.get('management',{}); entries=meta.get('nodes',{})
    if meta.get('profile')!='ntt_dpc':return
    nodes={node['id']:node for node in solution.get('nodes',[])}
    profiles=solution.get('workload_inputs',{})
    tier=solution.get('facts',{}).get('criticality_tier')
    failed_hosts=solution.get('facts',{}).get('failed_hosts',1)
    if type(failed_hosts) not in (int,float) or not math.isfinite(failed_hosts) or failed_hosts<0 or int(failed_hosts)!=failed_hosts:
        raise ValueError('Tolerated host failures must be a nonnegative whole number.')
    failed_hosts=int(failed_hosts)
    appliances=[n for n in nodes.values() if entries.get(n['id'],{}).get('role') in ('firewall','ingress_load_balancer')]
    for node in appliances:
        ident=node['id']; members=node.get('quantity'); zone=node.get('zone','Primary')
        if tier not in ('T1','T2','T3','T4'):missing.append('criticality_tier')
        if type(members) is not int or members<2:
            failures.append('ha_appliance_members:'+ident);continue
        host_ids={edge.get('target') for edge in solution.get('edges',[]) if edge.get('source')==ident
                  and edge.get('kind','dependency')=='dependency'
                  and entries.get(edge.get('target'),{}).get('role') in ('worker','management_host')}
        eligible=[]
        for host_id in sorted(host_ids):
            host=nodes.get(host_id)
            if host is None or host.get('zone','Primary')!=zone:
                failures.append('ha_host_site:'+ident);continue
            if host.get('quantity',1)!=1:
                missing.append('individual_physical_host_identity:'+host_id);continue
            eligible.append(host_id)
        if not host_ids:missing.append('ha_placement_edges:'+ident)
        elif len(eligible)<members+failed_hosts:failures.append('surviving_hosts:'+ident)
        assigned=profiles.get(ident,{}).get('ha_member_host_ids')
        key='workload_inputs:'+ident+':ha_member_host_ids'
        if not isinstance(assigned,list):missing.append(key);assigned=[]
        elif len(assigned)!=members or len(set(assigned))!=members or any(h not in eligible for h in assigned):
            failures.append('ha_member_host_assignment:'+ident)
        racks={}
        for host_id in eligible if tier=='T1' else ():
            rack=profiles.get(host_id,{}).get('physical_rack_id')
            if not isinstance(rack,str) or not rack.strip():
                missing.append('workload_inputs:'+host_id+':physical_rack_id')
            else:racks[host_id]=rack.strip()
        if len(assigned)==members and all(host in racks for host in assigned):
            if len({racks[host] for host in assigned})!=members:
                failures.append('ha_member_failure_domains:'+ident)
        rows.append({'node':ident,'kind':'virtual_appliance_pair','members':members,
                     'eligible_host_ids':eligible,'member_host_ids':assigned,'host_racks':racks,
                     'tolerated_host_failures':failed_hosts,'minimum_eligible_hosts':members+failed_hosts,
                     'criticality_tier':tier,'rack_separation_required':tier=='T1',
                     'basis':'Declared member placement and rack separation; physical deployment verification remains a delivery responsibility.'})
    for node in nodes.values():
        info=entries.get(node['id'],{})
        if info.get('role')!='api_load_balancer':continue
        pair=nodes.get(info.get('covered_by')); linked=bool(pair and any(
            e.get('source')==node['id'] and e.get('target')==pair['id'] and e.get('kind','dependency')=='dependency'
            for e in solution.get('edges',[])))
        if not pair or entries.get(pair['id'],{}).get('role')!='ingress_load_balancer' or pair.get('zone')!=node.get('zone') or not linked:
            missing.append('ha_api_pair_coverage:'+node['id'])
        rows.append({'node':node['id'],'kind':'included_api_virtual_service','covered_by':pair['id'] if pair and linked else None})


@_adapter('CMP-012','DB-003',partial='Replica counts and eligible host capacity are checked; DPC appliance placement is validated from declared member hosts and racks. Other host/rack assignments remain explicit.')
def redundancy(rule, solution, parameters):
    from .rule_context import DATABASE_ENGINES
    nodes=_services(solution,DATABASE_ENGINES) if rule['id']=='DB-003' else [n for n in solution.get('nodes',[]) if n.get('database_config') or _engine(solution,n) in {'kafka','rabbitmq'}]
    rows=[]; failures=[]; missing=[]
    for node in nodes:
        config=node.get('database_config',{}); replicas=config.get('replicas')
        if config.get('topology')=='single':failures.append(node['id'])
        if type(replicas) is not int:missing.append('replica_topology:'+node['id']);continue
        members=replicas+1; host_count=sum(n.get('quantity',1) for n,_ in _hosts(solution,node.get('zone')))
        if members<2:failures.append(node['id'])
        if host_count and host_count<members+1:failures.append('surviving_hosts:'+node['id'])
        if not host_count:missing.append('eligible_hosts:'+node['id'])
        missing.append('anti_affinity_host_rack_mapping:'+node['id'])
        tier=solution.get('facts',{}).get('criticality_tier')
        if tier is None:missing.append('criticality_tier')
        if tier=='T1' and node.get('zone','Primary')=='Primary' and not any(n.get('recovery_of')==node['id'] for n in solution.get('nodes',[])):failures.append('dr_replica:'+node['id'])
        rows.append({'node':node['id'],'members':members,'hosts':host_count,'minimum_hosts_after_one_failure':members+1})
    if rule['id']=='CMP-012':_appliance_redundancy(solution,rows,failures,missing)
    return _finish(solution,'Redundant members require independent failure domains and sufficient surviving hosts. T1 application services also require DR.',rows,failures,missing or ([] if rows else ['ha_member_inventory']))


@_adapter('CMP-013','ANL-005',partial='GPU and supporting component presence is checked; regional stock, software subscriptions and HA limitations need approved offering evidence.')
def gpu_requirements(rule, solution, parameters):
    catalog=_catalog(solution); rows=[];missing=[];failures=[]
    gpus=[n for n in solution.get('nodes',[]) if catalog.get(n.get('sku'),{}).get('family')=='compute_gpu' or n.get('sku') in ('gpu','gpu-cluster')]
    if not gpus:failures.append('gpu_component')
    for node in gpus:
        item=catalog.get(node.get('sku'),{}); regions=item.get('regions',[])
        if regions and solution.get('region') not in regions:failures.append('gpu_region:'+node['id'])
        if not regions:missing.append('gpu_regional_catalog:'+node['id'])
        missing += ['gpu_software_entitlement:'+node['id'],'gpu_mobility_ha_limits:'+node['id']]
        rows.append({'node':node['id'],'sku':node.get('sku'),'quantity':node.get('quantity'),'catalog_regions':regions})
    if rule['id']=='ANL-005':
        if not any(catalog.get(n.get('sku'),{}).get('category')=='Storage' for n in solution.get('nodes',[])):failures.append('model_storage')
        for key in ('mlops_required','rag_required'):
            if type(solution.get('facts',{}).get(key)) is not bool:missing.append(key)
            elif solution['facts'][key]:missing.append('scoped_'+key+'_catalog_mapping')
    reviewable=[key for key in missing if key.startswith(('gpu_software_entitlement:','gpu_mobility_ha_limits:','gpu_regional_catalog:'))]
    return _finish(solution,'GPU availability and software scope must match the selected region. A GPU label alone does not establish capacity or entitlement.',rows,failures,missing,reviewable=reviewable)


_fact('go_live_date','Go-live date (YYYY-MM-DD)','text')
_fact('mlops_required','MLOps platform required','boolean');_fact('rag_required','RAG required','boolean')


@_adapter('CMP-014',facts=('go_live_date',),partial='Pinned guest lifecycle dates are checked through the contract term; paid extended support and target guest certification remain separate.')
def guest_lifecycle(rule, solution, parameters):
    from .guest_os_policy import assess_guest_os
    missing=[];failures=[];rows=[]; raw=_text(solution,'go_live_date',missing); end=None
    if raw:
        try:
            start=date.fromisoformat(raw); month=start.month-1+solution.get('term',0); year=start.year+month//12; month=month%12+1
            end=date(year,month,min(start.day,calendar.monthrange(year,month)[1]))
        except (ValueError,TypeError,OverflowError):raise ValueError('Use a valid go-live date and contract term.')
    records=_records(solution)
    for node in _guests(solution):
        record=records.get(node['id']) or records.get(node.get('recovery_of'),{}); policy=assess_guest_os(record.get('guest_os'),solution.get('platform'))
        if end and policy.get('support_end') and date.fromisoformat(policy['support_end'])<end:failures.append(node['id'])
        elif not policy.get('support_end'):missing.append('guest_support_end:'+node['id'])
        rows.append({'node':node['id'],'contract_end':end.isoformat() if end else None,'guest_policy':policy})
    return _finish(solution,'Guest support must cover the complete contract term. Extended-support entitlement is not assumed from a compatible OS name.',rows,failures,missing or ([] if rows else ['guest_os_inventory']))


@_adapter('CMP-016')
def management_population(rule, solution, parameters):
    meta=solution.get('management',{}); rows=[]; missing=[]; failures=[]
    for zone in sorted({n.get('zone') for n in solution.get('nodes',[]) if n.get('zone')}):
        nodes=[n for n in solution.get('nodes',[]) if n.get('zone')==zone and meta.get('nodes',{}).get(n['id'],{}).get('role')=='management_host']
        actual=sum(n.get('quantity',1) for n in nodes)
        if solution.get('mode')=='shared':
            if actual:failures.append(zone)
            required=0
        elif meta.get('profile')=='ntt_dpc':
            required=meta.get('dpc_options',{}).get('management_host_count')
            if type(required) is not int:missing.append('management_host_count:'+zone)
            elif actual!=required:failures.append(zone)
        else:required=None;missing.append('target_management_capacity:'+zone)
        rows.append({'zone':zone,'actual_hosts':actual,'required_hosts':required})
    return _finish(solution,'Shared tenants do not pay physical control-plane hosts. Dedicated designs use the selected target management profile; no VMware management components are created.',rows,failures,missing or ([] if rows else ['target_environment']))


_fact('scheduled_hours_per_day','Scheduled runtime per day (hours)',minimum=.01,maximum=24)


@_adapter('CMP-017',facts=('scheduled_hours_per_day',),partial='Runtime opportunity is quantified; provider power-off billing and a priced alternative must be confirmed before claiming savings.')
def scheduled_workloads(rule, solution, parameters):
    values,missing=_numbers(solution,['scheduled_hours_per_day']); hours=values['scheduled_hours_per_day'];rows=[]
    if hours is not None:
        rows=[{'hours_per_day':hours,'annual_runtime_hours':hours*365,'below_12_hours':hours<12,'guaranteed_savings':None}]
        if hours<12:missing += ['catalog_power_off_billing','scheduled_alternative_bom_delta']
    return _finish(solution,'A runtime window is not a discount. Scheduling savings require an eligible catalog billing metric and a priced alternative.',rows,(),missing)


for key,label in [('db_data_gib','Database data (GiB)'),('db_growth_pct','Database growth (%)'),('db_peak_qps','Peak database queries per second'),('db_iops','Database IOPS'),('db_connections','Peak database connections'),('db_reads_per_write','Database reads per write')]:_fact(key,label)
for suffix in ('data','logs','temp','staging'):_fact('db_'+suffix+'_volume_id','Database '+suffix+' volume ID','text')
_fact('db_version','Database engine version','text');_fact('db_support_end','Engine support end (YYYY-MM-DD)','text')
_fact('db_support_owner','Database support provider','text',values=['customer','ntt','vendor'])
_parameter('DB-005','read_replica_threshold','Read-replica trigger',4,'reads/write',0,100000)


@_adapter('DB-002',facts=('db_data_gib','db_growth_pct','db_peak_qps','db_iops','db_connections','db_reads_per_write'))
def database_inputs(rule,solution,parameters):
    from .rule_context import DATABASE_ENGINES
    node,missing=_scope(solution,_services(solution,DATABASE_ENGINES),'database_workload_id')
    values,absent=_numbers(solution,REQUIRED_FACTS['DB-002']);missing+=absent
    return _finish(solution,'Each database needs its own capacity and peak-load inputs; one aggregate cannot size several databases.',[{'node':node['id'],**values}] if node else [],(),missing)


@_adapter('DB-004')
def database_volumes(rule,solution,parameters):
    from .rule_context import DATABASE_ENGINES
    node,missing=_scope(solution,_services(solution,DATABASE_ENGINES),'database_workload_id'); failures=[];rows=[];ids=[];catalog=_catalog(solution)
    for suffix in ('data','logs','temp','staging'):
        ident=_text(solution,'db_'+suffix+'_volume_id',missing)
        if not ident:continue
        volume=next((n for n in solution.get('nodes',[]) if n['id']==ident),None)
        if not volume:failures.append('missing_volume:'+ident);continue
        item=catalog.get(volume.get('sku'),{})
        if item.get('category')!='Storage':failures.append('not_storage:'+ident)
        if node and not _linked(solution,node['id'],ident):failures.append('unlinked_volume:'+ident)
        performance='PERF' in item.get('sku','') or 'performance' in item.get('name','').lower() or volume.get('sku')=='dpc-pure'
        if suffix in ('data','logs') and not performance:failures.append('performance_tier:'+ident)
        ids.append(ident);rows.append({'node':node['id'] if node else None,'purpose':suffix,'volume':ident,'performance':performance})
    if len(set(ids))!=len(ids):failures.append('volumes_not_separate')
    return _finish(solution,'Data, logs, temp and backup staging require separate linked storage volumes; data and logs use the performance tier.',rows,failures,missing)


@_adapter('DB-005',partial='Read-offload need and replica presence are calculated; explicit read routing and its catalog cost must be mapped.')
def read_replicas(rule,solution,parameters):
    from .rule_context import DATABASE_ENGINES
    node,missing=_scope(solution,_services(solution,DATABASE_ENGINES),'database_workload_id');values,absent=_numbers(solution,['db_reads_per_write']);missing+=absent;rows=[];failures=[]
    reporting=_boolean(solution,'reporting_on_oltp',missing)
    if node and not absent:
        required=values['db_reads_per_write']>parameters.get('read_replica_threshold',4) or reporting is True;replicas=node.get('database_config',{}).get('replicas')
        if required and (type(replicas) is not int or replicas<1):failures.append(node['id'])
        if required:missing.append('read_replica_cost_and_read_routing:'+node['id'])
        rows.append({'node':node['id'],'reads_per_write':values['db_reads_per_write'],'required':required,'replicas':replicas})
    return _finish(solution,'Read-heavy databases require a read replica and a priced read-routing design; standby configuration alone does not prove read offload.',rows,failures,missing)


@_adapter('DB-006',partial='Declared engine support dates are compared with the term; authoritative version lifecycle and extended-support rights remain unresolved.')
def database_lifecycle(rule,solution,parameters):
    from .rule_context import DATABASE_ENGINES
    node,missing=_scope(solution,_services(solution,DATABASE_ENGINES),'database_workload_id');rows=[];failures=[]
    version=_text(solution,'db_version',missing);support=_text(solution,'db_support_end',missing);go_live=_text(solution,'go_live_date',missing)
    if support and go_live:
        try:
            start=date.fromisoformat(go_live);m=start.month-1+solution.get('term',0);year=start.year+m//12;m=m%12+1;end=date(year,m,min(start.day,calendar.monthrange(year,m)[1]));support_date=date.fromisoformat(support)
        except (ValueError,TypeError):raise ValueError('Use valid database lifecycle dates.')
        if support_date<end:failures.append('support_ends_before_term')
        rows.append({'node':node['id'] if node else None,'version':version,'support_end':support,'contract_end':end.isoformat()})
    missing.append('vendor_database_lifecycle_reference')
    return _finish(solution,'Compare the exact engine release with the contract term; a supplied date is not a vendor support entitlement.',rows,failures,missing,reviewable=['vendor_database_lifecycle_reference'])


_fact('mongo_edition','MongoDB edition','text',values=['community','enterprise'])
_fact('reporting_on_oltp','Reporting queries run on the OLTP database','boolean')
_fact('search_master_nodes','Dedicated search master nodes',maximum=1000)
_fact('search_heap_gib','Search heap per data node (GiB)',maximum=100000)
_fact('search_distribution','Search distribution','text',values=['elasticsearch','opensearch'])


@_adapter('DB-007','DB-008','DB-009',partial='Database population and support responsibility are checked; host separation, shard sizing and commercial subscriptions require scoped evidence.')
def database_products(rule,solution,parameters):
    ident=rule['id'];engines={'DB-007':{'mongodb'},'DB-008':{'elasticsearch','opensearch'},'DB-009':{'postgresql','mysql','mariadb'}}[ident]
    node,missing=_scope(solution,_services(solution,engines),'database_workload_id');rows=[];failures=[]
    if node:
        if ident=='DB-007':
            edition=_text(solution,'mongo_edition',missing);count=node.get('quantity',1)*(1+node.get('database_config',{}).get('replicas',0))
            if count<3:failures.append(node['id'])
            missing.append('mongodb_member_host_mapping:'+node['id'])
            if edition=='enterprise':missing.append('mongodb_enterprise_entitlement:'+node['id'])
            rows.append({'node':node['id'],'members':count,'edition':edition})
        elif ident=='DB-008':
            values,absent=_numbers(solution,['search_master_nodes','search_heap_gib']);missing+=absent;distribution=_text(solution,'search_distribution',missing);size=_capacity(solution,node)
            if values['search_master_nodes'] is not None and (values['search_master_nodes']<3 or values['search_master_nodes']%1):failures.append('dedicated_master_count')
            if values['search_heap_gib'] is not None:
                if not size['ram_gib']:missing.append('search_data_node_ram')
                elif values['search_heap_gib']>min(size['ram_gib']*.5,31):failures.append('heap_limit')
            missing += ['search_shard_size_capacity:'+node['id'],'dedicated_master_host_mapping:'+node['id']]
            if distribution=='elasticsearch':missing.append('elastic_licence_reference')
            rows.append({'node':node['id'],**values,'ram_gib':size['ram_gib'],'distribution':distribution})
        else:
            owner=_text(solution,'db_support_owner',missing)
            if owner in ('ntt','vendor'):missing.append('database_support_catalog_line:'+node['id'])
            rows.append({'node':node['id'],'support_owner':owner})
    reviewable=[key for key in missing if key.startswith('mongodb_enterprise_entitlement:') or key=='elastic_licence_reference']
    return _finish(solution,'Validate the specific database deployment, not an estate-wide aggregate or an implied vendor licence.',rows,failures,missing,reviewable=reviewable)


_fact('oracle_edition', 'Oracle edition', 'text', values=['EE', 'SE2'])
_fact('oracle_core_factor', 'Contract-listed Oracle core factor', minimum=.01, maximum=1)
_fact('oracle_options', 'Requested Oracle options', 'string_list', values=['rac', 'partitioning', 'advanced_security', 'diagnostics', 'tuning', 'active_data_guard'])
_fact('oracle_encryption_required', 'Oracle data encryption required', 'boolean')
_fact('sql_edition', 'SQL Server edition', 'text', values=['standard', 'enterprise'])
_fact('sql_buffer_pool_gib', 'SQL Server buffer pool (GiB)', maximum=1e6)
_fact('sql_virtual_sockets', 'SQL Server VM sockets', minimum=1, maximum=1000)


@_adapter('ORA-001', 'ORA-002', 'ORA-003', 'ORA-004', 'ORA-005',
          partial='Eligible physical capacity and requested options are counted. Oracle contract, migration-domain rights and processor factor require commercial verification.')
def oracle_population(rule, solution, parameters):
    from .licensing import oracle
    nodes = _services(solution, {'oracle'})
    rows, missing, failures, reviewable = [], [], [], []
    for zone in sorted({node.get('zone', 'Primary') for node in nodes}):
        scoped = [node for node in nodes if node.get('zone', 'Primary') == zone]
        all_hosts = _hosts(solution, zone)
        metadata = solution.get('management',{}).get('nodes',{})
        pools = set(); complete_mapping = True
        for workload in scoped:
            linked = [host for host,_ in all_hosts if _linked(solution,workload['id'],host['id'])]
            if not linked:
                complete_mapping=False;missing.append('oracle_eligible_pool_mapping:'+workload['id'])
            for host in linked:
                pool=metadata.get(host['id'],{}).get('pool')
                if not pool:complete_mapping=False;missing.append('oracle_pool_identity:'+host['id'])
                else:pools.add(pool)
        # Every host in each selected pool remains eligible, even if a diagram
        # has only a subset of placement links. Contract review owns legal scope.
        hosts = [(host,profile) for host,profile in all_hosts if metadata.get(host['id'],{}).get('pool') in pools] if complete_mapping and pools else all_hosts
        if not hosts: missing.append('oracle_eligible_host_population:' + zone)
        cores = 0; processors = 0; factor = solution.get('facts', {}).get('oracle_core_factor')
        if factor is not None:
            values, absent = _numbers(solution, ['oracle_core_factor']); factor = values['oracle_core_factor']; missing += absent
        for host, profile in hosts:
            if not profile.get('physical_cores') or not profile.get('sockets'):
                missing.append('host_physical_capacity:' + host['id']); continue
            plan = oracle(host.get('quantity', 1), profile=profile, core_factor=factor)
            cores += plan['eligible_physical_cores']
            if rule['id'] == 'ORA-003' and profile['sockets'] > 2: failures.append('se2_host_sockets:' + host['id'])
        processors = math.ceil(cores * factor) if factor is not None else None
        row = {'zone': zone, 'eligible_pools':sorted(pools), 'domain_mapping_complete':complete_mapping,
               'eligible_hosts': sum(n.get('quantity', 1) for n, _ in hosts),
               'physical_cores': cores if hosts else None, 'core_factor': factor,
               'processors': processors if factor is not None and hosts else None}
        if rule['id'] in ('ORA-002', 'ORA-004', 'ORA-005') and factor is None: missing.append('oracle_core_factor')
        if rule['id'] == 'ORA-001' and complete_mapping:
            ids = {host['id'] for host, _ in hosts}
            for other in _guests(solution):
                if _engine(solution, other) != 'oracle' and any(_linked(solution, other['id'], host) for host in ids):
                    failures.append('non_oracle_workload_in_eligible_pool:' + other['id'])
        if rule['id'] == 'ORA-003':
            for node in scoped:
                size = _capacity(solution, node)
                if not size['vcpu']: missing.append('oracle_thread_capacity:' + node['id'])
                elif size['vcpu'] > 16: failures.append('se2_database_threads:' + node['id'])
        if rule['id'] == 'ORA-004':
            options = solution.get('facts', {}).get('oracle_options')
            if not isinstance(options, list): missing.append('oracle_options'); options = []
            if any(option not in FACT_SCHEMA['oracle_options']['values'] for option in options): raise ValueError('Choose supported Oracle options.')
            encryption = _boolean(solution, 'oracle_encryption_required', missing)
            if encryption is True and 'advanced_security' not in options: failures.append('advanced_security_option')
            row['options'] = [{'option': option, 'processors': row['processors']} for option in sorted(set(options))]
            missing.append('oracle_option_catalog_mapping:' + zone)
        for key in ('oracle_contract_and_core_factor:' + zone, 'oracle_migration_domain_reference:' + zone):
            missing.append(key); reviewable.append(key)
        if rule['id'] in ('ORA-001','ORA-002','ORA-003','ORA-005'):
            missing.append('oracle_processor_entitlement_catalog_mapping:'+zone)
        rows.append(row)
    if not nodes: missing.append('oracle_workload_inventory')
    if rule['id'] == 'ORA-005':
        primaries = [n for n in nodes if n.get('zone', 'Primary') == 'Primary']
        replicas = [n for n in nodes if n.get('zone') == 'Recovery']
        if not replicas: missing.append('oracle_standby_workload')
        for primary in primaries:
            if not any(n.get('recovery_of') == primary['id'] for n in replicas): missing.append('oracle_standby_mapping:' + primary['id'])
        if len(rows) == 2 and all(row['processors'] is not None for row in rows):
            quantities = {row['zone']: row['processors'] for row in rows}
            if quantities.get('Recovery', 0) < quantities.get('Primary', 0): failures.append('standby_processor_population')
    return _finish(solution, 'Count physical cores across the eligible hosts, including standby. Thread counts and host affinity never reduce processor entitlements.', rows, failures, missing,
                   formula='eligible physical cores × contract-listed core factor; each selected option uses that processor population', reviewable=reviewable)


@_adapter('LIC-002', 'LIC-003', 'LIC-004', partial='Guest and replica units are computed; provider metrics, product limits and BYOL/passive-replica rights require scoped commercial references.')
def guest_licence_scope(rule, solution, parameters):
    ident = rule['id']; rows, missing, failures, reviewable = [], [], [], []
    if ident == 'LIC-002':
        records = _records(solution)
        windows = [n for n in _guests(solution) if 'windows' in str((records.get(n['id']) or records.get(n.get('recovery_of'), {})).get('guest_os', '')).lower()]
        if not windows: missing.append('windows_guest_inventory')
        for node in windows:
            rows.append({'node': node['id'], 'guest_instances': node.get('quantity', 1), 'tenancy': node.get('placement', solution.get('mode'))})
            missing.append('windows_provider_catalog_metric:' + node['id'])
        reviewable.append('windows_provider_or_byol_contract'); missing += reviewable
    else:
        node, missing = _scope(solution, _services(solution, {'sqlserver'}), 'database_workload_id')
        if node:
            size = _capacity(solution, node)
            if not size['vcpu']: missing.append('sql_vm_vcpu:' + node['id'])
            edition = _text(solution, 'sql_edition', missing)
            values, absent = _numbers(solution, ['sql_buffer_pool_gib', 'sql_virtual_sockets']); missing += absent
            sockets = _whole(values['sql_virtual_sockets'], 'sql_virtual_sockets')
            if edition == 'standard' and ((size['vcpu'] or 0) > 24 or (sockets or 0) > 4 or (values['sql_buffer_pool_gib'] or 0) > 128):
                failures.append('sql_standard_limits:' + node['id'])
            replicas = node.get('database_config', {}).get('replicas')
            if type(replicas) is not int: missing.append('sql_replica_population:' + node['id'])
            per_vm = max(4, math.ceil(size['vcpu'])) if size['vcpu'] else None
            guests = node.get('quantity', 1) * (1 + replicas) if type(replicas) is int else None
            rows.append({'node': node['id'], 'edition': edition, 'cores_per_vm': per_vm, 'guests_including_replicas': guests,
                         'gross_core_population': per_vm * guests if per_vm is not None and guests is not None else None,
                         'passive_replicas_exempted': 0, **values})
            code = 'NTT-LIC-SQL-ENT-CORE' if edition=='enterprise' else 'NTT-LIC-SQL-STD-CORE'
            catalog = _catalog(solution)
            lines=[n for n in solution.get('nodes',[]) if catalog.get(n.get('sku'),{}).get('sku')==code and _linked(solution,node['id'],n['id'])]
            if not lines:missing.append('sql_licence_catalog_mapping:'+node['id'])
            purchased=0
            for line in lines:
                unit=catalog.get(line.get('sku'),{}).get('source_unit')
                if unit not in ('core','Core','vCPU','physical core'):missing.append('sql_licence_unit_mapping:'+line['id'])
                other=[n for n in _services(solution,{'sqlserver'}) if n['id']!=node['id'] and _linked(solution,n['id'],line['id'])]
                if other:missing.append('sql_licence_allocation:'+line['id'])
                purchased+=line.get('quantity',1)
            if lines and per_vm is not None and guests is not None and purchased<per_vm*guests:failures.append('sql_licence_population:'+node['id'])
            rows[-1]['catalog_licence_units']=purchased
            key = 'sql_contract_product_limits_and_passive_rights:' + node['id']; missing.append(key); reviewable.append(key)
    return _finish(solution, 'Calculate the gross population before any contract exemption. No software assurance, passive rights or hosted-service entitlement is assumed.', rows, failures, missing, reviewable=reviewable)


for key, label in [('sap_cpu_reservation_pct', 'SAP CPU reservation (%)'), ('sap_ram_reservation_pct', 'SAP RAM reservation (%)')]: _fact(key, label, maximum=100)
for key, label in [('sap_net_data_gib', 'HANA net data (GiB)'), ('sap_required_saps', 'Required SAPS'), ('sap_benchmark_saps_per_vcpu', 'Host benchmark SAPS per vCPU')]: _fact(key, label, minimum=.01, maximum=1e12)
for suffix in ('data', 'log', 'shared'): _fact('sap_' + suffix + '_volume_id', 'HANA ' + suffix + ' volume ID', 'text')
_fact('sap_log_backup_minutes', 'HANA log backup interval (minutes)', minimum=.01, maximum=10080)
_fact('sap_qas_performance_testing', 'SAP QAS runs performance tests', 'boolean')
_parameter('SAP-004', 'hana_data_factor', 'HANA data capacity factor', 1.2, 'x', 1, 10)
_parameter('SAP-006', 'sap_qas_pct', 'QAS proportion of production', 100, '%', 1, 200)
_parameter('SAP-009', 'default_log_backup_minutes', 'Maximum HANA log backup interval', 15, 'minutes', .1, 1440)


@_adapter('SAP-003', 'SAP-004', 'SAP-007', 'SAP-009', partial='Scoped HANA reservations, storage and benchmark arithmetic are calculated; SAP certification, NUMA placement, HCMT and backint support require exact references.')
def sap_capacity(rule, solution, parameters):
    node, missing = _scope(solution, _services(solution, {'sap', 'sap_hana', 'sap_ecc'}), 'sap_workload_id')
    rows, failures, reviewable = [], [], []
    if not node: return _finish(solution, 'Select the SAP workload and its technical inputs.', rows, failures, missing)
    size = _capacity(solution, node); ident = rule['id']; row = {'node': node['id'], **size}
    if not all(size.values()): missing.append('sap_workload_capacity:' + node['id'])
    if ident == 'SAP-003':
        values, absent = _numbers(solution, ['sap_cpu_reservation_pct', 'sap_ram_reservation_pct']); missing += absent; row.update(values)
        if any(value is not None and value != 100 for value in values.values()): failures.append('hana_full_reservations')
        hosts = [(n, p) for n, p in _hosts(solution, node.get('zone')) if _linked(solution, node['id'], n['id'])]
        if not hosts: missing.append('hana_eligible_host_mapping:' + node['id'])
        for host, profile in hosts:
            if profile.get('allocatable_vcpu', 0) > profile.get('physical_cores', 0) or profile.get('memory_ratio', 1) > 1: failures.append('hana_overcommit:' + host['id'])
            socket_cores = profile.get('cores_per_socket'); socket_ram = profile.get('installed_memory_gib',profile.get('ram_gib', profile.get('memory_gib')))
            if socket_ram and profile.get('sockets'): socket_ram /= profile['sockets']
            if not socket_cores or not socket_ram: missing.append('hana_numa_capacity:' + host['id'])
            elif (size['vcpu'] or 0) > socket_cores or (size['ram_gib'] or 0) > socket_ram: failures.append('hana_socket_capacity:' + host['id'])
        missing.append('hana_numa_reservation_mapping:' + node['id'])
        reviewable.append('sap_virtualization_support_reference:' + node['id']); missing += reviewable
    elif ident == 'SAP-004':
        values, absent = _numbers(solution, ['sap_net_data_gib']); missing += absent
        ram = size['ram_gib']; net = values['sap_net_data_gib']
        required = {'data': net * parameters.get('hana_data_factor', 1.2) if net is not None else None,
                    'log': (ram * .5 if ram <= 512 else 512) if ram else None, 'shared': min(ram, 1024) if ram else None}
        row['volumes'] = []; volume_ids = []
        for purpose, need in required.items():
            volume_id = _text(solution, 'sap_' + purpose + '_volume_id', missing)
            volume = next((n for n in solution.get('nodes', []) if n['id'] == volume_id), None)
            if not volume:
                if volume_id: failures.append('hana_missing_volume:' + volume_id)
                continue
            volume_ids.append(volume_id)
            supplied = _storage_capacity(solution, volume, missing)
            if supplied is None: missing.append('hana_volume_capacity:' + volume_id)
            elif need is not None and supplied < need: failures.append('hana_volume_capacity:' + volume_id)
            if not _linked(solution, node['id'], volume_id): failures.append('hana_volume_link:' + volume_id)
            item = _catalog(solution).get(volume.get('sku'), {})
            if 'PERF' not in item.get('sku', '') and 'performance' not in item.get('name', '').lower(): failures.append('hana_performance_tier:' + volume_id)
            row['volumes'].append({'purpose': purpose, 'volume': volume_id, 'required_gib': need, 'provided_gib': supplied})
        if len(volume_ids) != len(set(volume_ids)): failures.append('hana_volumes_not_separate')
        reviewable.append('hana_hcmt_storage_reference:' + node['id']); missing += reviewable
    elif ident == 'SAP-007':
        values, absent = _numbers(solution, ['sap_required_saps', 'sap_benchmark_saps_per_vcpu']); missing += absent
        required = math.ceil(values['sap_required_saps'] / values['sap_benchmark_saps_per_vcpu']) if not absent else None
        if required is not None and size['vcpu'] is not None and size['vcpu'] < required: failures.append('sap_saps_capacity')
        row.update(values, required_vcpu=required)
        reviewable.append('sap_host_benchmark_reference:' + node['id']); missing += reviewable
    else:
        values, absent = _numbers(solution, ['sap_log_backup_minutes']); missing += absent
        rpo = solution.get('facts', {}).get('rpo_minutes'); maximum = parameters.get('default_log_backup_minutes', 15)
        if rpo is None: missing.append('rpo_minutes')
        elif type(rpo) not in (int, float) or rpo < 0: raise ValueError('RPO must be a nonnegative number of minutes.')
        else: maximum = min(maximum, rpo)
        if values['sap_log_backup_minutes'] is not None and values['sap_log_backup_minutes'] > maximum: failures.append('hana_log_backup_interval')
        row.update(values, maximum_minutes=maximum)
        reviewable.append('hana_backint_version_support:' + node['id']); missing += reviewable
    rows.append(row)
    return _finish(solution, 'SAP sizing uses the selected workload, explicit reservations and measured benchmark inputs. Vendor certification is a separate obligation.', rows, failures, missing, reviewable=reviewable)


@_adapter('SAP-006', partial='Declared PRD/QAS/DEV capacity is compared; sandbox and training scope still need customer confirmation.')
def sap_landscape(rule, solution, parameters):
    records = _records(solution); totals = {}; rows=[]; missing=[]; failures=[]
    for node in _services(solution, {'sap', 'sap_hana', 'sap_ecc'}):
        if node.get('zone','Primary') != 'Primary':continue
        record = records.get(node['id']) or records.get(node.get('recovery_of'), {})
        environment = str(record.get('environment_label', '')).strip().lower()
        canonical = {'prd':'prd','prod':'prd','production':'prd','qas':'qas','qa':'qas','quality':'qas','dev':'dev','development':'dev'}.get(environment)
        if not canonical: missing.append('sap_landscape_environment:' + node['id']); continue
        size = _capacity(solution, node)
        if not all(size.values()): missing.append('sap_capacity:' + node['id']); continue
        total = totals.setdefault(canonical, {'vcpu':0, 'ram_gib':0})
        for key, value in size.items(): total[key] += value * node.get('quantity', 1)
        rows.append({'node':node['id'], 'environment':canonical, **size})
    for env in ('prd','qas','dev'):
        if env not in totals: missing.append('sap_environment:' + env)
    perf = _boolean(solution, 'sap_qas_performance_testing', missing)
    pct = 100 if perf is True else parameters.get('sap_qas_pct',100)
    if 'prd' in totals and 'qas' in totals:
        for key in ('vcpu','ram_gib'):
            if totals['qas'][key] < totals['prd'][key] * pct / 100: failures.append('qas_' + key)
    missing.append('sap_sandbox_training_scope')
    return _finish(solution, 'Compare declared PRD, QAS and DEV environments; unlabeled workloads are not assigned by name.', rows, failures, missing, reviewable=['sap_sandbox_training_scope'])


for key, label, minimum, maximum in [
    ('kafka_brokers','Kafka brokers',1,10000), ('kafka_replication_factor','Kafka replication factor',1,100),
    ('kafka_min_insync_replicas','Kafka minimum in-sync replicas',1,100), ('kafka_peak_ingress_mbps','Kafka peak ingress (MB/s)',0,1e8),
    ('kafka_ingress_mbps','Kafka retained average ingress (MB/s)',0,1e8), ('kafka_retention_days','Kafka retention (days)',1/24,3650),
    ('messaging_storage_tb','Allocated messaging storage (decimal TB)',0,1e9), ('rabbitmq_members','RabbitMQ members',1,10000),
    ('cache_dataset_gib','Cache dataset (GiB)',0,1e9), ('cache_replicas','Cache replicas',0,100),
    ('cache_maxmemory_gib','Cache maximum memory setting per member (GiB)',0,1e9)]: _fact(key,label,minimum=minimum,maximum=maximum)
_fact('rabbitmq_quorum_queues','RabbitMQ uses quorum queues','boolean')
_fact('cache_survives_restart','Cache data must survive restart','boolean')
_fact('cache_persistence','Cache persistence','text',values=['none','aof','rdb','aof_rdb'])
_parameter('MSG-002','broker_mbps_capacity','Assumed broker throughput',100,'MB/s',.01,1e6)
_parameter('MSG-002','storage_headroom_factor','Kafka storage headroom',1.3,'x',1,10)
_parameter('MSG-004','cache_overhead_pct','Cache memory overhead',30,'%',0,1000)
_parameter('MSG-004','cache_max_ram_pct','Maximum cache setting as VM RAM',75,'%',1,100)


@_adapter('MSG-001','MSG-002','MSG-003','MSG-004', partial='Messaging population, throughput and memory are calculated per cluster; member placement, support and benchmark assumptions remain separately reviewed.')
def messaging_capacity(rule, solution, parameters):
    ident=rule['id']; engines={'kafka'} if ident in ('MSG-001','MSG-002') else {'rabbitmq'} if ident=='MSG-003' else {'redis','valkey'}
    node,missing=_scope(solution,_services(solution,engines),'messaging_workload_id');rows=[];failures=[];reviewable=[]
    if not node:return _finish(solution,'Select the messaging cluster and its sizing inputs.',missing=missing)
    row={'node':node['id']};size=_capacity(solution,node)
    if ident in ('MSG-001','MSG-002'):
        keys=['kafka_brokers','kafka_replication_factor','kafka_min_insync_replicas']
        if ident=='MSG-002':keys+=['kafka_peak_ingress_mbps','kafka_ingress_mbps','kafka_retention_days','messaging_storage_tb']
        values,absent=_numbers(solution,keys);missing+=absent;row.update(values)
        for key in keys[:3]:_whole(values[key],key)
        brokers=values['kafka_brokers'];rf=values['kafka_replication_factor'];insync=values['kafka_min_insync_replicas']
        if brokers is not None and brokers<3:failures.append('kafka_minimum_brokers')
        if rf is not None and rf<3:failures.append('kafka_minimum_replication')
        if insync is not None and insync<2:failures.append('kafka_minimum_insync')
        if rf is not None and brokers is not None and rf>brokers:failures.append('kafka_replication_exceeds_brokers')
        if insync is not None and rf is not None and insync>rf:failures.append('kafka_insync_exceeds_replication')
        if ident=='MSG-002' and not absent:
            required=max(3,math.ceil(values['kafka_peak_ingress_mbps']*rf/parameters.get('broker_mbps_capacity',100)))
            storage=values['kafka_ingress_mbps']*86400*values['kafka_retention_days']*rf*parameters.get('storage_headroom_factor',1.3)/1e6
            if brokers<required:failures.append('kafka_throughput_capacity')
            if values['messaging_storage_tb']<storage:failures.append('kafka_storage_capacity')
            if values['kafka_ingress_mbps']>values['kafka_peak_ingress_mbps']:failures.append('kafka_average_exceeds_peak')
            row.update(required_brokers=required,required_storage_tb=round(storage,6))
            reviewable.append('kafka_broker_throughput_benchmark:'+node['id'])
        missing+=['messaging_member_host_rack_mapping:'+node['id'],'messaging_catalog_population:'+node['id']]
        if ident=='MSG-001':reviewable.append('kafka_distribution_subscription:'+node['id'])
    elif ident=='MSG-003':
        values,absent=_numbers(solution,['rabbitmq_members']);missing+=absent;row.update(values)
        count=_whole(values['rabbitmq_members'],'rabbitmq_members');quorum=_boolean(solution,'rabbitmq_quorum_queues',missing);row['quorum_queues']=quorum
        if count is not None and count<3:failures.append('rabbitmq_minimum_members')
        if quorum is False:failures.append('rabbitmq_quorum_queues')
        missing+=['messaging_member_host_rack_mapping:'+node['id'],'messaging_catalog_population:'+node['id']]
    else:
        values,absent=_numbers(solution,['cache_dataset_gib','cache_replicas','cache_maxmemory_gib']);missing+=absent;row.update(values)
        replicas=_whole(values['cache_replicas'],'cache_replicas');survive=_boolean(solution,'cache_survives_restart',missing)
        persistence=_text(solution,'cache_persistence',missing);row.update(persistence=persistence,survives_restart=survive)
        if survive is True:
            if persistence=='none':failures.append('cache_persistence_disabled')
            if replicas is not None and replicas<1:failures.append('cache_replica_missing')
            backup_ids={n['id'] for n in solution.get('nodes',[]) if n.get('sku') in ('backup','dpc-rubrik') or n.get('architecture_role')=='backup'}
            if not any(_linked(solution,node['id'],backup) for backup in backup_ids):failures.append('cache_backup_link')
        if not absent:
            per_member=values['cache_dataset_gib']*(1+parameters.get('cache_overhead_pct',30)/100)
            members=replicas+1;row.update(required_memory_gib=per_member*members,required_memory_per_member_gib=per_member,members=members)
            if values['cache_maxmemory_gib']<values['cache_dataset_gib']:failures.append('cache_maxmemory_below_dataset')
            if not size['ram_gib']:missing.append('cache_member_ram:'+node['id'])
            else:
                if per_member>size['ram_gib']:failures.append('cache_member_ram')
                if values['cache_maxmemory_gib']>size['ram_gib']*parameters.get('cache_max_ram_pct',75)/100:failures.append('cache_maxmemory_limit')
            if node.get('quantity',1)<members:failures.append('cache_member_population')
            if members>1:missing.append('cache_member_host_mapping:'+node['id'])
    missing+=reviewable;rows.append(row)
    return _finish(solution,'Messaging calculations use MB/s as decimal throughput and GiB as memory. Required replicas must also exist in the priced deployment.',rows,failures,missing,reviewable=reviewable)


_fact('lakehouse_raw_tb','Lakehouse raw data (decimal TB)',minimum=.001,maximum=1e9)
_fact('lakehouse_growth_tb','Lakehouse growth during term (decimal TB)',maximum=1e9)
_fact('analytics_storage_node_id','Lakehouse object-storage component ID','text')
for purpose,label in [('batch','Batch ETL'),('interactive','Interactive SQL'),('science','Data science')]:
    _fact('analytics_'+purpose+'_node_ids',label+' compute component IDs','string_list')
_parameter('ANL-002','lakehouse_layer_factor','Raw/cleaned/curated layer factor',2.5,'x',1,20)


@_adapter('ANL-002', partial='Layered object capacity is calculated; hot/cold access policy and selected tier remain scoped design requirements.')
def lakehouse_storage(rule,solution,parameters):
    node,missing=_scope(solution,_services(solution,{'lakehouse','analytics'}),'analytics_workload_id');rows=[];failures=[]
    values,absent=_numbers(solution,['lakehouse_raw_tb','lakehouse_growth_tb']);missing+=absent
    ident=_text(solution,'analytics_storage_node_id',missing);storage=next((n for n in solution.get('nodes',[]) if n['id']==ident),None)
    if storage:
        item=_catalog(solution).get(storage.get('sku'),{})
        if not (item.get('family','').startswith('storage_object') or storage.get('sku')=='object'):failures.append('lakehouse_object_storage')
        supplied=_storage_capacity(solution,storage,missing);required=values['lakehouse_raw_tb']*parameters.get('lakehouse_layer_factor',2.5)+values['lakehouse_growth_tb'] if not absent else None
        if supplied is not None and required is not None and supplied*2**30/1e12<required:failures.append('lakehouse_capacity')
        if node and not _linked(solution,node['id'],ident):failures.append('lakehouse_storage_link')
        rows.append({'node':node['id'] if node else None,'storage':ident,'required_tb':required,'provided_tb':supplied*2**30/1e12 if supplied is not None else None})
    elif ident:failures.append('lakehouse_storage_missing')
    missing.append('lakehouse_access_tiering_plan')
    return _finish(solution,'Raw, cleaned and curated layers are sized separately from growth, in decimal TB.',rows,failures,missing)


@_adapter('ANL-003',partial='Explicit compute node sets must be distinct; operators and supported distribution subscriptions require scoped references.')
def analytics_pools(rule,solution,parameters):
    rows=[];missing=[];failures=[];sets=[];nodes={n['id']:n for n in _guests(solution)}
    for purpose in ('batch','interactive','science'):
        key='analytics_'+purpose+'_node_ids';values=solution.get('facts',{}).get(key)
        if not isinstance(values,list) or not values:missing.append(key);continue
        if any(not isinstance(v,str) or v not in nodes for v in values):failures.append('unknown_compute_node:'+purpose)
        if len(values)!=len(set(values)):failures.append('duplicate_compute_node:'+purpose)
        current=set(values)
        if any(current & previous for previous in sets):failures.append('shared_analytics_pool:'+purpose)
        sets.append(current);rows.append({'purpose':purpose,'node_ids':values})
    missing.append('analytics_distribution_support_reference')
    return _finish(solution,'Batch ETL, interactive SQL and data-science node sets must be explicitly separated.',rows,failures,missing,reviewable=['analytics_distribution_support_reference'])


_fact('managed_service_hours','Managed service coverage','text',values=['24x7','business_hours'])
_fact('managed_response_minutes','Managed priority-one response target (minutes)',minimum=.1,maximum=10080)
_fact('requested_availability_pct','Requested availability (%)',minimum=0,maximum=100)
for key,label in [('migration_simple_vms','Simple migration VMs'),('migration_medium_vms','Medium migration VMs'),('migration_complex_vms','Complex migration VMs'),('migration_wave_planning_hours','Migration wave-planning hours'),('migration_cutover_hours','Migration cutover rehearsal hours')]:_fact(key,label,maximum=1e6)
_fact('migration_hypercare_weeks','Migration hypercare (weeks)',minimum=0,maximum=104)
_fact('new_environment','New environment requires onboarding','boolean')
_fact('onboarding_node_id','Onboarding service component ID','text')
for party,label in [('ntt','NTT'),('customer','Customer'),('third_party','Third party')]:
    _fact('raci_'+party+'_layers',label+' responsible layers','string_list',values=['compute','storage','network','security','operating_system','platform','database','messaging','backup','application','data'])
for key,label,default in [('mig_hours_s','Simple migration effort',4),('mig_hours_m','Medium migration effort',12),('mig_hours_l','Complex migration effort',40)]:_parameter('MS-004',key,label,default,'hours/VM',.1,10000)
_parameter('MS-004','hypercare_weeks','Minimum hypercare',4,'weeks',0,104)


@_adapter('MS-003',partial='Criticality and service-hours requirements are checked; achievable availability and highest response tier need approved service evidence.')
def managed_sla(rule,solution,parameters):
    missing=[];failures=[];rows=[]
    criticality=solution.get('facts',{}).get('criticality_tier');hours=_text(solution,'managed_service_hours',missing)
    values,absent=_numbers(solution,['managed_response_minutes','requested_availability_pct']);missing+=absent
    if criticality not in ('T1','T2','T3','T4'):missing.append('criticality_tier')
    if criticality=='T1' and hours and hours!='24x7':failures.append('tier_one_coverage')
    if criticality=='T4' and hours and hours!='business_hours':missing.append('tier_four_coverage_requirement')
    reviewable=['managed_availability_and_response_service_reference'];missing+=reviewable
    rows.append({'criticality':criticality,'coverage':hours,**values})
    return _finish(solution,'T1 needs round-the-clock coverage; availability and response commitments require an approved service description matched to the actual architecture.',rows,failures,missing,reviewable=reviewable)


@_adapter('MS-004',partial='Scoped migration effort is calculated; the migration service line and commercial mapping must be present separately.')
def migration_effort(rule,solution,parameters):
    keys=['migration_simple_vms','migration_medium_vms','migration_complex_vms','migration_wave_planning_hours','migration_cutover_hours','migration_hypercare_weeks']
    values,missing=_numbers(solution,keys);failures=[];rows=[]
    vm_count=sum(n.get('quantity',1) for n in _guests(solution) if n.get('zone','Primary')=='Primary')
    for key in keys[:3]:_whole(values[key],key)
    if not missing:
        classified=sum(values[key] for key in keys[:3])
        if classified!=vm_count:failures.append('migration_population')
        if values['migration_wave_planning_hours']<=0:failures.append('wave_planning_missing')
        if values['migration_cutover_hours']<=0:failures.append('cutover_rehearsal_missing')
        if values['migration_hypercare_weeks']<parameters.get('hypercare_weeks',4):failures.append('hypercare_duration')
        hours=sum(values[key]*parameters.get(param,default) for key,param,default in zip(keys[:3],('mig_hours_s','mig_hours_m','mig_hours_l'),(4,12,40)))
        hours+=values['migration_wave_planning_hours']+values['migration_cutover_hours']
        rows.append({'source_vm_count':vm_count,'classified_vms':classified,'implementation_hours':hours,'hypercare_weeks':values['migration_hypercare_weeks']})
    for key,code in zip(keys[:3],('NTT-MIG-VM-S','NTT-MIG-VM-M','NTT-MIG-VM-L')):
        required=values[key]
        actual=sum(n.get('quantity',1) for n in solution.get('nodes',[]) if _catalog(solution).get(n.get('sku'),{}).get('sku')==code)
        if required is not None and required!=actual:failures.append('migration_catalog_population:'+code)
    return _finish(solution,'VM complexity counts must reconcile to the migrating guest population. Hypercare duration is separate from implementation hours.',rows,failures,missing)


@_adapter('MS-005')
def onboarding_fee(rule,solution,parameters):
    missing=[];failures=[];rows=[];ident=_text(solution,'onboarding_node_id',missing)
    node=next((n for n in solution.get('nodes',[]) if n['id']==ident),None)
    if node:
        item=_catalog(solution).get(node.get('sku'),{})
        if not item.get('one_time') or item.get('sku') != 'NTT-PS-ONBOARD':failures.append('onboarding_service_type')
        if item.get('price') is None:missing.append('onboarding_catalog_price')
        rows.append({'node':node['id'],'sku':node.get('sku'),'one_time':item.get('one_time'),'quantity':node.get('quantity')})
    elif ident:failures.append('onboarding_service_missing')
    return _finish(solution,'A new environment requires an explicit one-time onboarding service line with a catalog price.',rows,failures,missing)


@_adapter('MS-006')
def responsibility_matrix(rule,solution,parameters):
    required={'compute','storage','network','security','operating_system','platform','backup','application','data'}
    from .rule_context import DATABASE_ENGINES
    if _services(solution,DATABASE_ENGINES):required.add('database')
    if _services(solution,{'kafka','rabbitmq','redis','valkey'}):required.add('messaging')
    assigned={};missing=[];failures=[]
    for party in ('ntt','customer','third_party'):
        key='raci_'+party+'_layers';values=solution.get('facts',{}).get(key)
        if not isinstance(values,list):missing.append(key);continue
        if any(v not in FACT_SCHEMA[key]['values'] for v in values):raise ValueError('Choose a valid responsibility layer.')
        for layer in values:
            if layer in assigned:failures.append('multiple_responsible_parties:'+layer)
            assigned[layer]=party
    missing+=['responsible_party:'+layer for layer in sorted(required-assigned.keys())]
    rows=[{'layer':layer,'responsible':assigned.get(layer)} for layer in sorted(required)]
    return _finish(solution,'Each service layer has one explicit responsible party. The matrix records the proposed scope and does not grant an approval.',rows,failures,missing)


# These are design inputs attached to graph components, not approvals or free-form
# executable rules. Global dates remain common; workload profiles never leak to peers.
SCOPED_RULES = {
    'CMP-003': ['application_min_vcpu','application_min_ram_gib','measured_p95_cpu_pct','measured_p95_ram_gib','measurement_covers_peak','measurement_source'],
    'CMP-004': ['application_min_vcpu','application_min_ram_gib'],
    'DB-002': ['db_data_gib','db_growth_pct','db_peak_qps','db_iops','db_connections','db_reads_per_write'],
    'DB-004': ['db_data_volume_id','db_logs_volume_id','db_temp_volume_id','db_staging_volume_id'],
    'DB-005': ['db_reads_per_write','reporting_on_oltp'],
    'DB-006': ['db_version','db_support_end'],
    'DB-007': ['mongo_edition'],
    'DB-008': ['search_master_nodes','search_heap_gib','search_distribution'],
    'DB-009': ['db_support_owner'],
    'LIC-003': ['sql_edition','sql_buffer_pool_gib','sql_virtual_sockets'],
    'LIC-004': ['sql_edition','sql_buffer_pool_gib','sql_virtual_sockets'],
    'SAP-003': ['sap_cpu_reservation_pct','sap_ram_reservation_pct'],
    'SAP-004': ['sap_net_data_gib','sap_data_volume_id','sap_log_volume_id','sap_shared_volume_id'],
    'SAP-007': ['sap_required_saps','sap_benchmark_saps_per_vcpu'],
    'SAP-009': ['sap_log_backup_minutes'],
    'MSG-001': ['kafka_brokers','kafka_replication_factor','kafka_min_insync_replicas'],
    'MSG-002': ['kafka_brokers','kafka_replication_factor','kafka_min_insync_replicas','kafka_peak_ingress_mbps','kafka_ingress_mbps','kafka_retention_days','messaging_storage_tb'],
    'MSG-003': ['rabbitmq_members','rabbitmq_quorum_queues'],
    'MSG-004': ['cache_dataset_gib','cache_replicas','cache_maxmemory_gib','cache_survives_restart','cache_persistence'],
    'ANL-002': ['lakehouse_raw_tb','lakehouse_growth_tb','analytics_storage_node_id'],
}
_fact('application_engine','Application engine','text',values=['postgresql','mysql','mariadb','mongodb','sqlserver','oracle','sap','sap_hana','sap_ecc','kafka','rabbitmq','redis','valkey','elasticsearch','opensearch','analytics','lakehouse','warehouse','ml','llm','bi','other'])
WORKLOAD_FIELDS = frozenset({'application_engine','ha_member_host_ids','physical_rack_id'} | {key for keys in SCOPED_RULES.values() for key in keys})


def _scoped_nodes(ident, solution):
    from .rule_context import DATABASE_ENGINES
    if ident.startswith('CMP-'): return 'rightsizing_workload_id', _guests(solution)
    if ident.startswith('SAP-'): return 'sap_workload_id', _services(solution, {'sap','sap_hana','sap_ecc'})
    if ident == 'ANL-002': return 'analytics_workload_id', _services(solution, {'analytics','lakehouse'})
    engines = {'DB-007':{'mongodb'}, 'DB-008':{'elasticsearch','opensearch'}, 'DB-009':{'postgresql','mysql','mariadb'},
               'LIC-003':{'sqlserver'}, 'LIC-004':{'sqlserver'},
               'MSG-001':{'kafka'}, 'MSG-002':{'kafka'}, 'MSG-003':{'rabbitmq'}, 'MSG-004':{'redis','valkey'}}.get(ident, DATABASE_ENGINES)
    return ('messaging_workload_id' if ident.startswith('MSG-') else 'database_workload_id'), _services(solution, engines)


def _scoped_adapter(function, ident):
    @wraps(function)
    def evaluate(rule, solution, parameters):
        pointer, nodes = _scoped_nodes(ident, solution)
        if not nodes: return function(rule, solution, parameters)
        from .rule_automation import _out
        outcomes=[]; inputs={}; fields=set(SCOPED_RULES[ident]); legacy=solution.get('facts',{})
        for node in nodes:
            facts=dict(legacy)
            if len(nodes) != 1 and legacy.get(pointer) != node['id']:
                for key in fields: facts.pop(key, None)
            profile=solution.get('workload_inputs',{}).get(node['id'],{})
            facts.update({key:value for key,value in profile.items() if key in fields})
            facts[pointer]=node['id']; local={**solution,'facts':facts}; token=_ACTIVE_WORKLOAD.set((pointer,node['id']))
            try: outcome=function(rule,local,parameters)
            finally: _ACTIVE_WORKLOAD.reset(token)
            outcome['missing']=['workload_inputs:'+node['id']+':'+key if key in fields else key for key in outcome['missing']]
            outcomes.append(outcome);inputs[node['id']]={key:facts[key] for key in fields if key in facts}
        statuses={outcome['status'] for outcome in outcomes}
        missing=sorted({key for outcome in outcomes for key in outcome['missing']})
        result=_out('violated' if 'violated' in statuses else 'unknown' if missing or 'unknown' in statuses else 'satisfied', outcomes[0]['finding'],
                    inputs={'workload_inputs':inputs}, missing=missing,
                    calculation={'rows':[row for outcome in outcomes for row in (outcome.get('calculation') or {}).get('rows',[])],
                                 'failures':[failure for outcome in outcomes for failure in (outcome.get('calculation') or {}).get('failures',[])]},
                    entity_ids=[node['id'] for node in nodes], formula=outcomes[0]['trace'].get('formula'))
        result['reviewable_missing']=sorted({key for outcome in outcomes for key in outcome.get('reviewable_missing',[])} & set(missing))
        return result
    return evaluate


for _ident in SCOPED_RULES:
    REGISTRY[_ident] = _scoped_adapter(REGISTRY[_ident], _ident)
    REQUIRED_FACTS[_ident] = SCOPED_RULES[_ident]
