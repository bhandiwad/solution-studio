from sample_estate import sample_estate as new_solution
import copy
import pytest
from services.ntt.rules import SEED
from services.ntt.review import prepare
from services.ntt.service import chat_text

BOOK={'version':1,'rules':SEED}

@pytest.mark.parametrize('text',['all backup','all backup\n','all\nbackup','all\r\nbackup','all\tbackup'])
def test_chat_accepts_normal_whitespace(text):
    assert chat_text(text).strip()

@pytest.mark.parametrize('text',['','   ','a'*1501,'all\x00backup','all\x1bbackup',None])
def test_chat_rejects_empty_oversize_and_unsafe_controls(text):
    with pytest.raises(ValueError):chat_text(text)


def test_defaults_are_visible_priced_and_do_not_fabricate_evidence():
    s=new_solution('GPU','dedicated','GPU inference service');before=copy.deepcopy(s)
    plan=prepare(s,BOOK)
    assert s==before and plan['assumptions']
    assert plan['monthly_after']>plan['monthly_before']
    assert plan['proposal']['facts']['retention_days']==30
    assert any(r['id']=='C07' and r['status']=='unknown' for r in plan['rules'])
    assert 'evidence' not in plan['proposal']
    assert prepare(s,{**BOOK,'version':2})['token']!=plan['token']
    s['facts']['failed_hosts']=0
    assert prepare(s,BOOK)['token']!=plan['token']


def test_existing_customer_requirements_are_never_overwritten():
    s=new_solution('GPU','dedicated','GPU inference service')
    s['answers'].update(retention='7 days only',rpo='1 hour',rto='2 hours',management='Customer operated',availability='No HA')
    s['facts'].update(retention_days=7,failed_hosts=0,management_model='customer')
    plan=prepare(s,BOOK)
    assert not set(plan['proposal']['answers'])&{'retention','management','availability','rto','rpo'}
    assert not set(plan['proposal']['facts'])&{'retention_days','failed_hosts','management_model'}


def test_legacy_pricebook_defaults_do_not_silently_reprice():
    s=new_solution('GPU','dedicated','GPU inference service');s['pricebook']='INR-2026-10-01'
    plan=prepare(s,BOOK)
    assert plan['assumptions'] and s['pricebook']=='INR-2026-10-01'


def dpc_backup_solution():
    from services.ntt import domain, dpc
    s=dpc.activate(domain.new_solution('Clean DPC','dedicated','24 VMs, 1 TB storage, backup, no DR'))
    for key in ('backup_scope','retention','rpo','rto'):
        s['answers'].pop(key,None)
    for key in ('retention_days','rto_minutes'):
        s['facts'].pop(key,None)
    return s


def test_dpc_rubrik_defaults_require_confirmation_without_fabricating_evidence():
    s=dpc_backup_solution();before=copy.deepcopy(s)
    assert 'dpc-rubrik' in {node['sku'] for node in s['nodes']}
    assert 'backup' not in {node['sku'] for node in s['nodes']}
    plan=prepare(s,BOOK)
    assert s==before
    assert set(plan['proposal']['answers'])>={'backup_scope','retention','rpo','rto'}
    assert all(plan['proposal']['answers'][key].startswith('Confirmed planning assumption:')
               for key in ('backup_scope','retention','rpo','rto'))
    assert plan['proposal']['facts']['retention_days']==30
    assert any('does not prove backup coverage or restore performance' in item for item in plan['assumptions'])
    assert set(plan['proposal'])=={'answers','facts','components'}
    assert not any(check['key']=='management-attestation-backup_support' for check in plan['checks'])
    from services.ntt.domain import checks
    from services.ntt.conversation import apply_proposal
    condition=next(c for c in checks(apply_proposal(s,plan['proposal'])) if c['key']=='management-attestation-backup_support')
    assert condition['disposition']['stage']=='proposal_condition'


def test_dpc_backup_defaults_preserve_requirements_and_do_not_apply_backup_only_rpo_to_dr():
    from services.ntt import dpc
    s=dpc_backup_solution()
    s['answers'].update(backup_scope='All application volumes',retention='14 days')
    s['facts']['retention_days']=14
    primary=next(node for node in s['nodes'] if node['sku']=='vm-m')
    s['nodes'].append({**copy.deepcopy(primary),'id':'dr-application','zone':'Recovery','recovery_of':primary['id']})
    s['recovery_region']='Bengaluru'
    s=dpc.activate(s)
    plan=prepare(s,BOOK)
    assert not set(plan['proposal']['answers'])&{'backup_scope','retention','rpo','rto'}
    assert 'retention_days' not in plan['proposal']['facts']
