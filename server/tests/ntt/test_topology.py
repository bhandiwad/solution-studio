from sample_estate import sample_estate as new_solution
import copy
import pytest
from services.ntt.domain import validate,checks,price,mermaid
from services.ntt.topology import plan,role,sync_recovery,wire
from services.ntt.requirements import ensure_request
from services.ntt.conversation import apply_proposal


def loan():
    s=new_solution('Loan origination','hybrid','30 VMs with dedicated Palo Alto firewalls in HA')
    s['region']='Bengaluru';s['recovery_region']='Mumbai';s['answers']['rpo']='Under 5 minutes'
    s['nodes']=[n for n in s['nodes'] if n['sku']!='firewall']
    ids={n['id'] for n in s['nodes']};s['edges']=[e for e in s['edges'] if e['source'] in ids and e['target'] in ids]
    ensure_request(s,'dmz','Partner API DMZ',1,'Isolated partner segment','network')
    ensure_request(s,'kafka','Kafka cluster',1,'Sizing pending','service')
    ensure_request(s,'logs','Audit logging / SIEM · 5 years',1,'Retention sizing pending','logging')
    return s


def test_directional_flow_and_storage_dependencies():
    s=plan(loan());nodes={n['id']:n for n in s['nodes']}
    triples={(role(nodes[e['source']]),role(nodes[e['target']]),e['kind']) for e in s['edges']}
    for a,b in [('internet','firewall'),('firewall','dmz'),('dmz','load_balancer'),('load_balancer','app'),('app','database'),('app','messaging')]:assert (a,b,'traffic') in triples
    for component in ('app','database','messaging'):assert (component,'storage','dependency') in triples
    assert not any(a=='storage' and kind=='traffic' for a,b,kind in triples)


def test_recovery_is_unpriced_pending_scope_and_plan_is_idempotent():
    original=loan();before=copy.deepcopy(original);s=plan(original)
    assert original==before
    sources={n['id']:n for n in s['nodes'] if n['zone']=='Primary'}
    recovery=[n for n in s['nodes'] if n.get('recovery_of')]
    assert {'app','database','messaging','storage','firewall','load_balancer','internet','dmz','logging'}<={role(n) for n in recovery}
    assert all(n['recovery_of'] in sources and n['sku']=='custom' and n['quantity']==1 for n in recovery if role(n) not in ('internet','firewall','load_balancer'))
    assert all(e['decision']=='pending' and e['mode']=='unknown' for key,e in s['recovery_plan'].items() if role(sources[key]) not in ('internet','firewall','load_balancer'))
    assert price(s)['monthly']>price(original)['monthly'] and not price(s)['complete']
    assert any(c['key'].startswith('dr-scope-') for c in checks(s))
    assert any('Database replication' in e['label'] and e['kind']=='replication' for e in s['edges'])
    assert '-.->' in mermaid(s)
    assert plan(s)==s


def test_exclusion_removes_counterpart_and_requires_rationale():
    s=plan(loan());source=next(n for n in s['nodes'] if n['zone']=='Primary' and role(n)=='messaging');key=source['id']
    s['recovery_plan'][key]={'decision':'exclude','mode':'unknown','note':''}
    changed=validate(wire(sync_recovery(s)))
    assert not any(n.get('recovery_of')==key for n in changed['nodes'])
    assert any(c['key']=='dr-exclusion-'+key for c in checks(changed))
    changed['recovery_plan'][key]['note']='Kafka has a separate recovery plan requiring delivery review.'
    assert not any(c['key']=='dr-exclusion-'+key for c in checks(changed))


def test_scope_confirmation_does_not_approve_prices_and_preserves_manual_edges():
    s=plan(loan());a,b=s['nodes'][:2]
    s['edges'].append({'id':'manual-review','source':a['id'],'target':b['id'],'label':'Reviewed link','kind':'dependency'})
    for entry in s['recovery_plan'].values():entry.update(decision='include',mode='warm')
    changed=apply_proposal(s,{'answers':{},'facts':{},'components':[]})
    assert any(e['id']=='manual-review' for e in changed['edges'])
    assert not price(changed)['complete'] and any(c['key'].startswith('custom-') for c in checks(changed))


def test_invalid_counterpart_and_edge_kind_are_rejected():
    s=plan(loan());next(n for n in s['nodes'] if n.get('recovery_of'))['recovery_of']='missing'
    with pytest.raises(ValueError):validate(s)
    s=plan(loan());s['edges'][0]['kind']='execute'
    with pytest.raises(ValueError):validate(s)


def test_manual_kafka_host_is_a_hosting_dependency_not_a_second_platform():
    s=loan()
    s['nodes'].append({'id':'kafka-host','sku':'vm-s','label':'Kafka · VM-hosted','quantity':3,'software':'Kafka','zone':'Primary','placement':'shared','position':{'x':0,'y':0},'note':'Manual Kafka hosts'})
    s=plan(s);by_id={n['id']:n for n in s['nodes']};host=by_id['kafka-host']
    assert role(host)=='service_host'
    assert any(e['target']==host['id'] and role(by_id[e['source']])=='messaging' and e['label']=='Runs on' for e in s['edges'])
    assert not any(e['target']==host['id'] and role(by_id[e['source']])=='app' and e['kind']=='traffic' for e in s['edges'])


def test_explicit_recovery_removal_is_not_silently_recreated():
    s=plan(loan());target=next(n for n in s['nodes'] if n.get('recovery_of') and role(n)=='messaging')
    changed=apply_proposal(s,{'answers':{},'facts':{},'components':[],'remove_components':[target['id']]})
    assert not any(n['id']==target['id'] for n in changed['nodes'])
    assert changed['recovery_plan'][target['recovery_of']]['decision']=='exclude'
    assert any(c['key']=='dr-exclusion-'+target['recovery_of'] for c in checks(changed))


@pytest.mark.parametrize('dedicated', [False, True])
def test_imported_templates_keep_capacity_protection_and_manual_links_without_generated_app_traffic(dedicated):
    from collections import Counter
    import json
    from pathlib import Path
    from services.ntt.domain import new_solution as current_solution
    from services.ntt.design import apply_intake, compile_solution
    from services.ntt.migration import manual_estate
    from services.ntt.migration_design import prepare
    from services.ntt.topology import is_template_workload
    from services.ntt import management, dpc

    fixture = json.loads((Path(__file__).parent / 'fixtures/rvtools_42_workloads.json').read_text())
    initial = current_solution('Imported template traffic', 'dedicated' if dedicated else 'shared', 'Migrate the inventory with backup; no DR')
    if dedicated:
        initial['migration'] = {'intent': 'migration', 'source_estate': manual_estate('vmware', fixture['workloads'])}
        candidate, _ = prepare(initial, {'settings': {'target': 'ntt_dpc', 'dr_scope': 'all'}},
                               actor='architect-user', role='architect', confirmed_at='2026-10-16T12:00:00Z')
    else:
        candidate = apply_intake(initial, {**fixture, 'target': 'openshift_virtualization'})
    templates = {node['id'] for node in candidate['nodes'] if is_template_workload(candidate, node)}
    assert len(candidate['workloads']) == 42 and candidate['facts']['vm_count'] == 42
    assert len(templates) == (4 if dedicated else 2)
    assert not any(edge['kind'] == 'traffic' and (edge['source'] in templates or edge['target'] in templates) for edge in candidate['edges'])
    for ident in templates:
        assert any(e['source'] == ident and e['kind'] == 'backup' for e in candidate['edges'])
        assert any(e['source'] == ident and e['kind'] == 'dependency' for e in candidate['edges'])
    if dedicated:
        assert candidate['management']['licensing']['Primary']['aap']['quantity'] == 42
        assert candidate['management']['licensing']['Recovery']['aap']['quantity'] == 42
    template = next(node for node in candidate['nodes'] if node['id'] in templates and node['zone'] == 'Primary')
    ingress = next(node for node in candidate['nodes'] if node['zone'] == 'Primary' and
                   candidate['management']['nodes'].get(node['id'], {}).get('role') == 'ingress_load_balancer')
    manual = {'id': 'manual-template-maintenance', 'source': ingress['id'], 'target': template['id'],
              'label': 'Explicit operator connection', 'kind': 'traffic'}
    candidate['edges'].extend([manual, {**manual, 'id': 'flow-stale-template-ingress'},
                               {**manual, 'id': (dpc.PREFIX if dedicated else management.PREFIX) + 'stale-template-ingress'}])
    compiled = compile_solution(candidate)
    assert manual in compiled['edges']
    assert not any(e['id'].endswith('stale-template-ingress') for e in compiled['edges'])
    assert not any(e['kind'] == 'traffic' and e['id'] != manual['id'] and
                   (e['source'] in templates or e['target'] in templates) for e in compiled['edges'])
    assert compiled['workloads'] == candidate['workloads']
    assert compile_solution(compiled) == compiled
    # The explicit canvas rebuild path also recalculates these generated links.
    rebuild_input = copy.deepcopy(candidate)
    rebuild_input['edges'] = [edge for edge in rebuild_input['edges'] if edge['id'] != manual['id']]
    rebuilt = compile_solution(plan(rebuild_input, include_recovery=False))
    assert not any(e['kind'] == 'traffic' and (e['source'] in templates or e['target'] in templates) for e in rebuilt['edges'])
    assert Counter((n['zone'], n['sku'], n['quantity']) for n in rebuilt['nodes']) == Counter((n['zone'], n['sku'], n['quantity']) for n in candidate['nodes'])
    assert {n['id'] for n in rebuilt['nodes'] if is_template_workload(rebuilt, n)} == templates
    assert price(rebuilt)['monthly'] == price(candidate)['monthly']
