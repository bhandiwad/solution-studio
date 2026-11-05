from copy import deepcopy

import pytest

from services.ntt import catalog, rule_workloads as pack


def node(ident='intake-1', sku='vm-m', software=None, **extra):
    return {'id': ident, 'sku': sku, 'quantity': 1, 'zone': 'Primary',
            **({'software': software} if software else {}), **extra}


def solution(engine=None, **facts):
    return {'platform': 'openshift_virtualization', 'mode': 'dedicated', 'pricebook': catalog.PRICEBOOK,
            'term': 12, 'region': 'Mumbai', 'facts': facts, 'nodes': [node(software=engine)], 'edges': [],
            'workloads': [{'vcpu': 4, 'ram_gib': 16, 'guest_os': 'Windows Server 2022', 'engine': engine}],
            'management': {'nodes': {}}, 'workload_inputs': {}}


def host(s, ident='worker', cores=64, vcpu=64, sockets=2, quantity=3, pool='main'):
    s['nodes'].append(node(ident, 'host', quantity=quantity))
    s['management']['nodes'][ident] = {'role': 'worker', 'pool': pool,
        'host_profile': {'physical_cores': cores, 'sockets': sockets, 'cores_per_socket': cores // sockets,
                         'allocatable_vcpu': vcpu, 'memory_gib': 1024, 'memory_ratio': 1}}
    return ident


def edge(s, source, target):
    s['edges'].append({'id': f'{source}-{target}', 'source': source, 'target': target})


def run(ident, s=None, **parameters):
    s = s if s is not None else solution()
    before = deepcopy(s)
    defaults = {field['key']: field['default'] for field in pack.PARAMETER_SCHEMAS.get(ident, [])}
    result = pack.REGISTRY[ident]({'id': ident}, s, {**defaults, **parameters})
    assert s == before
    assert set(result['reviewable_missing']) <= set(result['missing'])
    assert not result.get('inputs_complete')
    return result


@pytest.mark.parametrize('ident', sorted(pack.REGISTRY))
def test_every_adapter_handles_missing_inputs_without_a_false_pass(ident):
    result = run(ident, {'nodes': [], 'edges': [], 'facts': {}, 'workloads': [], 'management': {}, 'term': 12})
    assert result['status'] in ('unknown', 'violated')


def test_family_uses_both_dimensions_and_template():
    s = solution()
    assert run('CMP-002', s)['status'] == 'satisfied'
    s['nodes'][0]['template_sku'] = 'NTT-VM-C2x4'
    assert run('CMP-002', s)['status'] == 'violated'
    s['workloads'][0]['ram_gib'] = 8
    assert run('CMP-002', s)['status'] == 'satisfied'
    with pytest.raises(ValueError): run('CMP-002', s, compute_ratio_max=10)
    del s['workloads'][0]['vcpu']
    assert run('CMP-002',s)['status']=='unknown'


def test_per_component_profiles_can_resolve_multiple_databases_and_do_not_leak():
    s = solution('postgresql')
    s['nodes'].append(node('intake-2', software='mysql'))
    s['workloads'].append({'vcpu': 8, 'ram_gib': 32, 'engine': 'mysql'})
    values = {'db_data_gib': 10, 'db_growth_pct': 0, 'db_peak_qps': 100, 'db_iops': 500,
              'db_connections': 20, 'db_reads_per_write': 2}
    s['facts'].update(values, database_workload_id='intake-1')
    result = run('DB-002', s)
    assert result['status'] == 'unknown'
    assert 'workload_inputs:intake-2:db_iops' in result['missing']
    s['workload_inputs']['intake-2'] = {**values, 'db_iops': 1000}
    result = run('DB-002', s)
    assert result['status'] == 'satisfied'
    assert [r['db_iops'] for r in result['calculation']['rows']] == [500, 1000]
    s['workload_inputs']['intake-2']['db_iops'] = -1
    with pytest.raises(ValueError): run('DB-002', s)


def test_explicit_engine_mapping_on_imported_vm_and_catalog_product_precedence():
    s=solution()
    assert 'workload_inputs:intake-1:application_engine' in run('DB-002',s)['missing']
    s['workload_inputs']['intake-1']={'application_engine':'postgresql','db_data_gib':10,'db_growth_pct':0,
        'db_peak_qps':1,'db_iops':100,'db_connections':10,'db_reads_per_write':2}
    assert run('DB-002',s)['status']=='satisfied'
    s['nodes'][0]['sku']='sql'
    assert pack._engine(s,s['nodes'][0])=='sqlserver'
    s['nodes'][0]['sku']='NTT-DB-MONGO-MGD'
    assert pack._engine(s,s['nodes'][0])=='mongodb'


def test_rightsizing_keeps_like_for_like_and_does_not_apply_option():
    s = solution(application_min_vcpu=2, application_min_ram_gib=4, measured_p95_cpu_pct=50,
                 measured_p95_ram_gib=6, measurement_covers_peak=True, measurement_source='Observed peak week')
    result = run('CMP-003', s)
    row = result['calculation']['rows'][0]
    assert row['option_a'] == {'vcpu': 4, 'ram_gib': 16}
    assert row['option_b'] == {'vcpu': 3, 'ram_gib': 7.2}
    assert row['automatically_applied'] is False
    assert result['status'] == 'unknown'
    assert run('CMP-004', s)['status'] == 'unknown'
    assert run('CMP-004', s)['reviewable_missing'] == ['application_minimum_reference:intake-1']
    s['facts']['application_min_vcpu'] = 8
    assert run('CMP-004', s)['status'] == 'violated'


def test_dedicated_does_not_make_entire_zone_latency_sensitive():
    s = solution('postgresql'); host(s, 'app-pool', vcpu=230); host(s, 'db-pool', vcpu=64)
    edge(s, 'intake-1', 'db-pool')
    result = run('CMP-008', s)
    assert result['status'] == 'unknown' and not result['calculation']['failures']
    assert 'approved_catalog_overcommit_tier:app-pool' in result['reviewable_missing']
    edge(s, 'intake-1', 'app-pool')
    assert run('CMP-008', s)['status'] == 'violated'
    s['edges'] = []
    assert 'sensitive_workload_host_pool:intake-1' in run('CMP-008', s)['missing']


def test_dedicated_trigger_and_byol_are_distinct():
    s = solution(single_tenancy_required=False)
    assert run('CMP-011', s)['status'] == 'satisfied'
    s['mode'] = 'shared'; s['workloads'][0]['vcpu'] = 64
    assert run('CMP-011', s)['status'] == 'violated'
    s['mode'] = 'dedicated'; s['facts']['byol'] = True
    result = run('CMP-011', s)
    assert result['status'] == 'unknown' and result['reviewable_missing'] == ['commercial_mobility_rights']


@pytest.mark.parametrize('ident', ['CMP-012', 'DB-003'])
def test_redundancy_counts_surviving_hosts_and_preserves_mapping_gap(ident):
    s = solution('postgresql', criticality_tier='T2'); host(s, quantity=3)
    s['nodes'][0]['database_config'] = {'topology': 'primary_replica', 'replicas': 1}
    result = run(ident, s)
    assert result['status'] == 'unknown' and not result['calculation']['failures']
    s['nodes'][0]['database_config']['replicas'] = 0
    assert run(ident, s)['status'] == 'violated'


def test_tier_one_requires_a_real_dr_replica_but_not_a_second_dr_of_dr():
    s = solution('postgresql', criticality_tier='T1');host(s)
    s['nodes'][0]['database_config']={'topology':'primary_replica','replicas':1}
    assert 'dr_replica:intake-1' in run('DB-003',s)['calculation']['failures']
    s['nodes'].append(node('db-recovery',software='postgresql',zone='Recovery',recovery_of='intake-1',database_config={'topology':'primary_replica','replicas':1}))
    failures=run('DB-003',s)['calculation']['failures']
    assert not any(f.startswith('dr_replica:') for f in failures)


def appliance_solution():
    s=solution(criticality_tier='T3');s['management']['profile']='ntt_dpc'
    for index in range(1,4):
        ident='management-'+str(index)
        host(s,ident,quantity=1)
        s['management']['nodes'][ident]['role']='management_host'
        s['workload_inputs'][ident]={'physical_rack_id':'rack-'+str(index)}
    for ident,sku,role in [('firewall','dpc-palo','firewall'),('f5','dpc-f5','ingress_load_balancer')]:
        s['nodes'].append(node(ident,sku,quantity=2))
        s['management']['nodes'][ident]={'role':role}
        s['workload_inputs'][ident]={'ha_member_host_ids':['management-1','management-2']}
        for index in range(1,4):edge(s,ident,'management-'+str(index))
    s['nodes'].append(node('api','dpc-f5'))
    s['management']['nodes']['api']={'role':'api_load_balancer','covered_by':'f5','cost_treatment':'included'}
    edge(s,'api','f5')
    return s


def test_dpc_ha_pairs_use_actual_hosts_racks_and_shared_api_service():
    result=run('CMP-012',appliance_solution())
    assert result['status']=='satisfied'
    rows=result['calculation']['rows']
    assert [r['node'] for r in rows]==['firewall','f5','api']
    assert rows[-1]['covered_by']=='f5' and 'members' not in rows[-1]
    assert all(len(row['member_host_ids'])==2 for row in rows[:-1])


def test_dpc_ha_needs_explicit_inventory_and_placement_not_just_pair_quantity():
    s=appliance_solution();s['workload_inputs'].pop('firewall')
    result=run('CMP-012',s)
    assert result['status']=='unknown'
    assert 'workload_inputs:firewall:ha_member_host_ids' in result['missing']
    assert not result['reviewable_missing']
    s=appliance_solution();s['facts']['criticality_tier']='T1';s['workload_inputs']['management-1'].clear()
    assert 'workload_inputs:management-1:physical_rack_id' in run('CMP-012',s)['missing']
    s=appliance_solution();s['edges']=[e for e in s['edges'] if e['source']!='firewall']
    assert 'ha_placement_edges:firewall' in run('CMP-012',s)['missing']


@pytest.mark.parametrize('fault', ['same_host','same_rack','unknown_host','cross_site','no_spare','one_member'])
def test_dpc_ha_rejects_invalid_member_domains_and_insufficient_hosts(fault):
    s=appliance_solution()
    if fault=='same_host':s['workload_inputs']['firewall']['ha_member_host_ids']=['management-1','management-1']
    elif fault=='same_rack':
        s['facts']['criticality_tier']='T1';s['workload_inputs']['management-2']['physical_rack_id']='rack-1'
    elif fault=='unknown_host':s['workload_inputs']['firewall']['ha_member_host_ids']=['management-1','ghost']
    elif fault=='cross_site':next(n for n in s['nodes'] if n['id']=='management-2')['zone']='Recovery'
    elif fault=='no_spare':s['edges']=[e for e in s['edges'] if e['target']!='management-3']
    elif fault=='one_member':next(n for n in s['nodes'] if n['id']=='firewall')['quantity']=1
    assert run('CMP-012',s)['status']=='violated'


def test_dpc_api_service_needs_actual_same_site_coverage_edge():
    s=appliance_solution();s['edges']=[e for e in s['edges'] if e['source']!='api']
    result=run('CMP-012',s)
    assert result['status']=='unknown' and 'ha_api_pair_coverage:api' in result['missing']
    s=appliance_solution();s['management']['nodes']['api']['covered_by']='ghost'
    assert run('CMP-012',s)['status']=='unknown'


def test_dpc_racks_are_tier_one_only_and_failure_count_is_explicit():
    s=appliance_solution()
    for ident in ('management-1','management-2','management-3'):s['workload_inputs'][ident].clear()
    assert run('CMP-012',s)['status']=='satisfied'
    s['facts'].pop('criticality_tier')
    assert 'criticality_tier' in run('CMP-012',s)['missing']
    s['facts']['criticality_tier']='T1'
    assert run('CMP-012',s)['status']=='unknown'
    s['facts'].update(criticality_tier='T3',failed_hosts=2)
    result=run('CMP-012',s)
    assert result['status']=='violated'
    assert result['calculation']['rows'][0]['minimum_eligible_hosts']==4
    s['facts']['failed_hosts']=1.5
    with pytest.raises(ValueError,match='whole number'):run('CMP-012',s)


def test_dpc_database_replication_is_not_satisfied_by_appliance_coverage():
    s=appliance_solution()
    s['workloads'][0]['engine']='postgresql'
    s['nodes'][0]['database_config']={'topology':'primary_replica','replicas':1}
    result=run('CMP-012',s)
    assert result['status']=='unknown'
    assert 'anti_affinity_host_rack_mapping:intake-1' in result['missing']


def test_lifecycle_uses_calendar_term_and_pinned_guest_support():
    s = solution(go_live_date='2026-10-16')
    assert run('CMP-014', s)['status'] == 'satisfied'
    s['workloads'][0]['guest_os'] = 'Windows Server 2016'
    assert run('CMP-014', s)['status'] == 'violated'
    s['workloads'][0]['guest_os'] = 'Unknown Linux'
    assert run('CMP-014', s)['status'] == 'unknown'


def test_gpu_unknown_rights_cannot_be_supplied_as_boolean():
    s = solution(mlops_required=False, rag_required=False)
    s['nodes'] += [node('g', 'gpu'), node('s', 'block')]
    result = run('ANL-005', s)
    assert result['status'] == 'unknown' and not result['calculation']['failures']
    s['nodes'] = [n for n in s['nodes'] if n['id'] != 'g']
    assert run('CMP-013', s)['status'] == 'violated'


def test_management_population_and_scheduled_runtime():
    s = solution(scheduled_hours_per_day=16)
    s['management']['dpc_options'] = {'management_host_count': 2}
    s['nodes'].append(node('management', 'host', quantity=2))
    s['management']['nodes']['management'] = {'role': 'management_host'}
    s['management']['profile'] = 'ntt_dpc'
    result = run('CMP-016', s)
    assert result['status'] == 'satisfied'
    s['nodes'][-1]['quantity'] = 1
    assert run('CMP-016', s)['status'] == 'violated'
    assert run('CMP-017', s)['status'] == 'satisfied'
    s['facts']['scheduled_hours_per_day'] = 8
    result = run('CMP-017', s)
    assert result['status'] == 'unknown' and result['calculation']['rows'][0]['annual_runtime_hours'] == 2920


def test_database_volumes_must_be_separate_and_linked():
    s = solution('postgresql')
    for purpose in ('data', 'logs', 'temp', 'staging'):
        s['nodes'].append(node(purpose, 'block', quantity=1)); edge(s, 'intake-1', purpose)
        s['facts']['db_' + purpose + '_volume_id'] = purpose
    assert run('DB-004', s)['status'] == 'satisfied'
    s['facts']['db_logs_volume_id'] = 'data'
    assert run('DB-004', s)['status'] == 'violated'


def test_read_replica_reporting_alternative_is_not_ignored():
    s = solution('postgresql', db_reads_per_write=1, reporting_on_oltp=False)
    s['nodes'][0]['database_config'] = {'replicas': 0}
    assert run('DB-005', s)['status'] == 'satisfied'
    s['facts']['reporting_on_oltp'] = True
    assert run('DB-005', s)['status'] == 'violated'
    del s['facts']['reporting_on_oltp']
    assert run('DB-005', s)['status'] == 'unknown'


def test_database_lifecycle_keeps_vendor_reference_required():
    s = solution('postgresql', db_version='16', db_support_end='2030-01-01', go_live_date='2026-10-16')
    result = run('DB-006', s)
    assert result['status'] == 'unknown' and result['reviewable_missing'] == ['vendor_database_lifecycle_reference']
    s['facts']['db_support_end'] = '2027-01-01'
    assert run('DB-006', s)['status'] == 'violated'


def test_database_specific_constraints_and_support_owner():
    s = solution('mongodb', mongo_edition='community')
    s['nodes'][0]['database_config'] = {'replicas': 2}
    assert not run('DB-007', s)['calculation']['failures']
    s['nodes'][0]['database_config']['replicas'] = 1
    assert run('DB-007', s)['status'] == 'violated'
    s = solution('elasticsearch', search_master_nodes=3, search_heap_gib=8, search_distribution='elasticsearch')
    assert not run('DB-008', s)['calculation']['failures']
    s['facts']['search_heap_gib'] = 12
    assert run('DB-008', s)['status'] == 'violated'
    s = solution('postgresql', db_support_owner='customer')
    assert run('DB-009', s)['status'] == 'satisfied'
    s['facts']['db_support_owner'] = 'ntt'
    assert run('DB-009', s)['status'] == 'unknown'


def test_oracle_counts_physical_cores_without_assuming_factor_or_rights():
    s = solution('oracle'); host(s)
    result = run('ORA-002', s); row = result['calculation']['rows'][0]
    assert row['physical_cores'] == 192 and row['processors'] is None
    assert 'oracle_core_factor' not in result['reviewable_missing']
    s['facts']['oracle_core_factor'] = .5
    result = run('ORA-002', s)
    assert result['status'] == 'unknown' and result['calculation']['rows'][0]['processors'] == 96
    s['management']['nodes']['worker']['host_profile']['sockets'] = 4
    assert run('ORA-003', s)['status'] == 'violated'
    s['facts'].update(oracle_options=[], oracle_encryption_required=True)
    assert run('ORA-004', s)['status'] == 'violated'
    assert 'oracle_standby_workload' in run('ORA-005', s)['missing']


def test_oracle_isolation_uses_real_nonoracle_host_links():
    s = solution('oracle'); host(s); edge(s, 'intake-1', 'worker')
    assert not run('ORA-001', s)['calculation']['failures']
    s['nodes'].append(node('app')); edge(s, 'app', 'worker')
    assert run('ORA-001', s)['status'] == 'violated'


def test_oracle_domain_uses_complete_pool_without_including_separate_application_pool():
    s=solution('oracle',oracle_core_factor=.5)
    host(s,'oracle-pool',quantity=2,pool='Oracle');host(s,'same-pool-unlinked',quantity=1,pool='Oracle')
    host(s,'application-pool',quantity=3,pool='Apps')
    edge(s,'intake-1','oracle-pool');s['nodes'].append(node('app'));edge(s,'app','application-pool')
    result=run('ORA-001',s)
    assert not result['calculation']['failures']
    row=result['calculation']['rows'][0]
    assert row['eligible_hosts']==3 and row['physical_cores']==192 and row['eligible_pools']==['Oracle']
    assert 'oracle_processor_entitlement_catalog_mapping:Primary' in result['missing']
    assert 'oracle_processor_entitlement_catalog_mapping:Primary' not in result['reviewable_missing']
    edge(s,'app','same-pool-unlinked')
    assert run('ORA-001',s)['status']=='violated'


def test_sql_minimum_cores_and_replicas_never_assume_free_passive_rights():
    s = solution('sqlserver', sql_edition='standard', sql_buffer_pool_gib=64, sql_virtual_sockets=1)
    s['workloads'][0]['vcpu'] = 2; s['nodes'][0]['database_config'] = {'replicas': 2}
    result = run('LIC-003', s); row = result['calculation']['rows'][0]
    assert row['cores_per_vm'] == 4 and row['gross_core_population'] == 12
    assert row['passive_replicas_exempted'] == 0 and result['status'] == 'unknown'
    assert 'sql_licence_catalog_mapping:intake-1' in result['missing']
    assert 'sql_licence_catalog_mapping:intake-1' not in result['reviewable_missing']
    s['nodes'].append(node('licence','NTT-LIC-SQL-STD-CORE',quantity=4));edge(s,'intake-1','licence')
    assert 'sql_licence_population:intake-1' in run('LIC-003',s)['calculation']['failures']
    s['facts']['sql_buffer_pool_gib'] = 129
    assert run('LIC-004', s)['status'] == 'violated'


def test_explicit_workload_node_id_preserves_sizing_and_never_substitutes_catalog_default():
    s=solution('sqlserver',sql_edition='standard',sql_buffer_pool_gib=64,sql_virtual_sockets=1)
    s['nodes'][0]['id']='imported-sql';s['workloads'][0].update(node_id='imported-sql',vcpu=32)
    s['nodes'][0]['database_config']={'replicas':0}
    result=run('LIC-003',s)
    assert result['calculation']['rows'][0]['cores_per_vm']==32
    assert 'sql_standard_limits:imported-sql' in result['calculation']['failures']
    s['workloads'][0]['vcpu']=0
    assert pack._capacity(s,s['nodes'][0])['vcpu']==0
    assert 'sql_vm_vcpu:imported-sql' in run('LIC-003',s)['missing']


def test_sap_reservation_and_benchmark_formulas():
    s = solution('sap_hana', sap_cpu_reservation_pct=100, sap_ram_reservation_pct=100,
                 sap_required_saps=1000, sap_benchmark_saps_per_vcpu=250)
    host(s); edge(s, 'intake-1', 'worker')
    assert not run('SAP-003', s)['calculation']['failures']
    s['facts']['sap_cpu_reservation_pct'] = 99
    assert run('SAP-003', s)['status'] == 'violated'
    result = run('SAP-007', s)
    assert result['calculation']['rows'][0]['required_vcpu'] == 4 and result['status'] == 'unknown'
    s['facts']['sap_required_saps'] = 1001
    assert run('SAP-007', s)['status'] == 'violated'


def test_hana_storage_and_log_interval():
    s = solution('sap_hana', sap_net_data_gib=100, sap_log_backup_minutes=15, rpo_minutes=15)
    for purpose in ('data','log','shared'):
        s['nodes'].append(node(purpose, 'block', quantity=1)); edge(s, 'intake-1', purpose)
        s['facts']['sap_' + purpose + '_volume_id'] = purpose
    result = run('SAP-004', s)
    assert result['status'] == 'unknown' and not result['calculation']['failures']
    assert result['calculation']['rows'][0]['volumes'][0]['required_gib'] == 120
    s['facts']['sap_net_data_gib'] = 10000
    assert run('SAP-004', s)['status'] == 'violated'
    assert not run('SAP-009', s)['calculation']['failures']
    s['facts']['rpo_minutes'] = 5
    assert run('SAP-009', s)['status'] == 'violated'
    s['facts']['sap_log_backup_minutes']=0;s['facts']['rpo_minutes']=0
    with pytest.raises(ValueError):run('SAP-009',s)


def test_sap_landscape_uses_declared_environment():
    s=solution('sap_hana',sap_qas_performance_testing=False)
    s['workloads'][0]['environment_label']='PRD'
    for i, environment in enumerate(('QAS','DEV'),2):
        s['nodes'].append(node(f'intake-{i}',software='sap_hana'))
        s['workloads'].append({'vcpu':4,'ram_gib':16,'engine':'sap_hana','environment_label':environment})
    assert not run('SAP-006',s)['calculation']['failures']
    s['workloads'][1]['vcpu']=2
    assert run('SAP-006',s)['status']=='violated'


def test_kafka_decimal_storage_math_and_broker_threshold():
    s=solution('kafka',kafka_brokers=3,kafka_replication_factor=3,kafka_min_insync_replicas=2,
               kafka_peak_ingress_mbps=50,kafka_ingress_mbps=10,kafka_retention_days=7,messaging_storage_tb=24)
    result=run('MSG-002',s); row=result['calculation']['rows'][0]
    assert row['required_brokers']==3 and row['required_storage_tb']==23.5872
    assert result['status']=='unknown' and not result['calculation']['failures']
    s['facts']['kafka_peak_ingress_mbps']=101
    assert run('MSG-002',s)['status']=='violated'
    s['facts']['kafka_min_insync_replicas']=4
    assert run('MSG-001',s)['status']=='violated'


def test_rabbit_and_cache_failures_are_actual_configurations():
    s=solution('rabbitmq',rabbitmq_members=3,rabbitmq_quorum_queues=True)
    assert not run('MSG-003',s)['calculation']['failures']
    s['facts']['rabbitmq_quorum_queues']=False
    assert run('MSG-003',s)['status']=='violated'
    s=solution('valkey',cache_dataset_gib=8,cache_replicas=0,cache_maxmemory_gib=10,
               cache_survives_restart=False,cache_persistence='none')
    assert run('MSG-004',s)['status']=='satisfied'
    s['facts']['cache_survives_restart']=True
    assert run('MSG-004',s)['status']=='violated'
    s['facts']['cache_survives_restart']=False;s['facts']['cache_maxmemory_gib']=13
    assert run('MSG-004',s)['status']=='violated'


def test_lakehouse_capacity_and_separate_analytics_pools():
    s=solution('lakehouse',lakehouse_raw_tb=1,lakehouse_growth_tb=.5,analytics_storage_node_id='store')
    s['nodes'].append(node('store','object',quantity=3));edge(s,'intake-1','store')
    result=run('ANL-002',s)
    assert result['calculation']['rows'][0]['required_tb']==3 and not result['calculation']['failures']
    s['nodes'][-1]['quantity']=2
    assert run('ANL-002',s)['status']=='violated'
    s['nodes'] += [node('sql'),node('science')]
    s['facts'].update(analytics_batch_node_ids=['intake-1'],analytics_interactive_node_ids=['sql'],analytics_science_node_ids=['science'])
    assert not run('ANL-003',s)['calculation']['failures']
    s['facts']['analytics_science_node_ids']=['sql']
    assert run('ANL-003',s)['status']=='violated'


def test_managed_sla_and_migration_effort_are_not_approvals():
    s=solution(criticality_tier='T1',managed_service_hours='24x7',managed_response_minutes=15,requested_availability_pct=99.95)
    assert run('MS-003',s)['status']=='unknown'
    s['facts']['managed_service_hours']='business_hours'
    assert run('MS-003',s)['status']=='violated'
    s['facts'].update(migration_simple_vms=1,migration_medium_vms=0,migration_complex_vms=0,
                      migration_wave_planning_hours=2,migration_cutover_hours=3,migration_hypercare_weeks=4)
    s['nodes'].append(node('migration-service','NTT-MIG-VM-S'))
    result=run('MS-004',s)
    assert result['calculation']['rows'][0]['implementation_hours']==9
    assert result['status']=='satisfied'
    s['facts']['migration_medium_vms']=1
    assert run('MS-004',s)['status']=='violated'


def test_onboarding_is_one_time_catalog_service_not_generic_node():
    s=solution(onboarding_node_id='intake-1')
    assert run('MS-005',s)['status']=='violated'


def test_raci_has_exactly_one_responsible_party_for_every_layer():
    s=solution(raci_ntt_layers=['compute','storage','network','security','operating_system','platform','backup'],
               raci_customer_layers=['application','data'],raci_third_party_layers=[])
    assert run('MS-006',s)['status']=='satisfied'
    s['facts']['raci_customer_layers'].append('compute')
    assert run('MS-006',s)['status']=='violated'
    s['facts']['raci_customer_layers']=['application']
    assert 'responsible_party:data' in run('MS-006',s)['missing']


def test_scoped_inputs_cannot_set_prices_roles_or_vendor_approvals():
    assert not {'price','role','approval','vendor_approved','oracle_contract_confirmed'} & pack.WORKLOAD_FIELDS
    assert all(set(fields)<=pack.WORKLOAD_FIELDS for fields in pack.SCOPED_RULES.values())
    assert all(key in pack.FACT_SCHEMA for key in pack.WORKLOAD_FIELDS)
