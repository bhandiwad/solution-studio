from copy import deepcopy

from services.ntt import domain, planning_defaults, tracking, builder, rules, review_tasks
from services.ntt.rule_context import Context
from test_v04_routes import http_workspace,auth


def test_unrequested_services_do_not_fan_out_into_specialist_reviews():
    solution=domain.new_solution('VM hosting','dedicated','10 VMs, 1 TB storage, backup, no DR')
    assert solution['facts']['application_scope']=='listed_services'
    assert Context(solution).engines({'sap_hana','oracle','kafka'}).value is False
    assert solution['facts']['rpo_minutes']==1440
    assert solution['facts']['management_model']=='managed'
    assert 'application_inventory_complete' not in solution['facts']
    assert not solution['evidence']
    assert solution==planning_defaults.apply(solution)
    solution['facts']['application_inventory_complete']=False
    assert Context(solution).engines({'oracle'}).value is None


def test_explicit_scopes_and_custom_values_override_defaults():
    solution=domain.new_solution('Banking','dedicated','30 VMs, PostgreSQL and Kafka, RBI, RPO 5 minutes and DR')
    assert Context(solution).engines({'postgresql'}).value is True
    assert Context(solution).engines({'kafka'}).value is True
    assert 'compliance_frameworks' not in solution['facts']
    solution['facts'].update(retention_days=7,management_model='customer',rpo_minutes=5)
    after=planning_defaults.apply(solution)
    assert after['facts']['retention_days']==7 and after['facts']['rpo_minutes']==5
    assert after['facts']['management_model']=='customer'
    assert 'rto_minutes' not in after['facts']


def test_new_scope_reopens_prior_negative_defaults_without_rewriting_inventory():
    solution=domain.new_solution('Base','dedicated','10 VMs, backup, no DR')
    solution['brief']='10 VMs, GPU and DR'
    solution['answers'].pop('dr_scope',None)
    solution['answers']['workload']=solution['brief']
    after=planning_defaults.apply(solution)
    assert 'gpu_required' not in after['facts']
    assert 'dr_required' not in after['facts']
    assert 'rpo_minutes' not in after['facts']
    solution['facts']['gpu_required']=True
    assert planning_defaults.apply(solution)['facts']['gpu_required'] is True


def test_personas_can_be_represented_only_by_workspace_admin_and_correct_role():
    people={
        'admin':{'user_id':'admin','roles':list(tracking.REVIEW_ROLES),'administrator':True},
        'architect':{'user_id':'architect','roles':['architect'],'administrator':False},
        'persona:architect':{'user_id':'persona:architect','roles':['architect'],'administrator':False,'persona':True},
        'real-other':{'user_id':'real-other','roles':['architect'],'administrator':False},
    }
    approval={'requested_by':'sales','assignment':{'user_id':'persona:architect'}}
    assert tracking.may_decide(people,'admin','architect',approval,True)
    assert not tracking.may_decide(people,'architect','architect',approval,False)
    assert not tracking.may_decide(people,'admin','finance',approval,True)
    approval['assignment']['user_id']='real-other'
    assert not tracking.may_decide(people,'admin','architect',approval,True)


def test_grouping_retains_all_findings_and_keeps_failed_calculations_blocking():
    solution=domain.new_solution('Basic','dedicated','10 VMs, backup, no DR')
    evaluated=rules.evaluate(solution,builder.imported_rules())
    work=review_tasks.tasks(solution,domain.checks(solution),evaluated,{},0)
    grouped=review_tasks.groups(work)
    assert sorted(t['id'] for g in grouped for t in g['items'])==sorted(t['id'] for t in work if t['status']=='open')
    assert sum(g['blocking_count'] for g in grouped)==sum(t['blocking'] for t in work)
    assert len(grouped)<len(work)


def test_provisioned_personas_auto_assign_without_creating_login_accounts(http_workspace):
    from services.ntt import personas,service
    client,conn=http_workspace
    personas.provision('admin-a','a')
    snapshot=service.snapshot('admin-a','a','sales')
    deal=service.detail('admin-a','a',snapshot['deals'][0]['id'],'sales')
    submitted=service.mutate('admin-a','a',deal['id'],{'role':'sales','action':'submit','revision':deal['revision'],
                'review_token':deal['review_plan']['token'],'confirm_defaults':True})
    assert submitted['tracking']['pending']
    assert all(p['user_id'].startswith('persona:') for p in submitted['tracking']['pending'])
    architect=service.detail('admin-a','a',deal['id'],'architect')
    assert architect['review_work']['can_decide']
    assert not service.detail('architect-a','a',deal['id'],'architect')['review_work']['can_decide']
    returned=service.mutate('admin-a','a',deal['id'],{'role':'architect','action':'return','revision':architect['revision'],'note':'Please confirm application scope.'})
    assert returned['approvals']['architect']['actor']=='admin-a'
    assert returned['approvals']['architect']['assignment']['name']=='Priya Sharma'
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM users WHERE id LIKE 'persona:%'")
        assert cur.fetchone()[0]==0
        cur.execute("SELECT count(*) FROM ntt_members WHERE user_id LIKE 'persona:%'")
        assert cur.fetchone()[0]==0
    assert client.get('/ntt',headers=auth('unprovisioned-token')).status_code in (401,404)


def test_discount_reason_survives_submission_and_is_visible_to_finance(http_workspace):
    from services.ntt import service, personas
    client, conn = http_workspace
    personas.provision('admin-a', 'a')
    snapshot = service.snapshot('admin-a', 'a', 'sales')
    deal = service.detail('admin-a', 'a', snapshot['deals'][0]['id'], 'sales')
    requested = service.mutate('admin-a', 'a', deal['id'], {'role':'sales','action':'discount',
        'revision':deal['revision'],'discount':15,'note':'Competitive renewal offer for a three-year commitment.'})
    assert requested['status']=='draft' and not requested['approvals']
    assert requested['discount_request']['percentage']==15
    submitted = service.mutate('admin-a', 'a', deal['id'], {'role':'sales','action':'submit',
        'revision':requested['revision'],'review_token':requested['review_plan']['token'],'confirm_defaults':True})
    finance = service.detail('admin-a', 'a', deal['id'], 'finance')
    assert finance['discount_request']==requested['discount_request']
    assert submitted['status']=='in_review'
    assert any(owner['role']=='finance' and owner['name'] for owner in finance['tracking']['pending'])
    assert finance['pricing']['finance_required']
    revised = service.mutate('admin-a','a',deal['id'],{'role':'sales','action':'discount',
        'revision':finance['revision'],'discount':12,'note':'Updated competitive offer after customer discussion.'})
    assert revised['status']=='draft' and not revised['approvals']
    assert revised['discount_request']['percentage']==12
    assert revised['discount_request']['reason'].startswith('Updated competitive')
