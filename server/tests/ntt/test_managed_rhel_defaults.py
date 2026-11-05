"""Imported RHEL service defaults are deterministic design inputs, not rights."""
from copy import deepcopy
from io import BytesIO

import pytest
from openpyxl import Workbook

from services.ntt import catalog, defaults, domain
from services.ntt.design import apply_intake, compile_solution
from services.ntt.guest_os_policy import assess_guest_os
from services.ntt.intake import parse_rvtools


def imported(guests, dpc=True):
    book=Workbook();sheet=book.active;sheet.title='vInfo'
    sheet.append(['VM','CPUs','Memory','Provisioned MB','OS according to the configuration file','Powerstate','Datacenter','Cluster'])
    for index,guest in enumerate(guests,1):
        sheet.append(['app-'+str(index),2,8192,102400,guest,'poweredOn','Mumbai','Applications'])
    stream=BytesIO();book.save(stream)
    preview=parse_rvtools(stream.getvalue(),'openshift_virtualization')
    solution=domain.new_solution('Managed guest operations','dedicated' if dpc else 'shared','VM migration, backup, no DR')
    if dpc:solution['management']={'profile':'ntt_dpc','dpc_options':{'management_host_count':3}}
    return apply_intake(solution,preview),preview


def managed_units(solution):
    return sum(n['quantity'] for n in solution['nodes'] if n['sku']=='managed-24')


@pytest.mark.parametrize('dpc',[True,False])
def test_real_intake_sets_managed_rhel9_and_quantities_survive_recompile(dpc):
    solution,preview=imported(['Red Hat Enterprise Linux 9 (64-bit)']*24,dpc)
    assert solution['workloads']==preview['workloads']
    assert managed_units(solution)==24
    assert solution['facts']['management_model']=='managed'
    assert solution['facts']['management_tier']==solution['facts']['managed_service_hours']=='24x7'
    assert 'RHEL 9 patching and monitoring' in solution['answers']['management']
    assert 'Product must confirm' in solution['answers']['licenses']
    assert not solution['evidence']
    assert not any(c['key']=='question-management' for c in domain.checks(solution))
    again=compile_solution(solution)
    assert managed_units(again)==24
    assert again==compile_solution(again)
    # Actual guest quantity changes require corresponding OS management units.
    next(n for n in again['nodes'] if n['id']=='intake-1')['quantity']=3
    again['facts']['vm_count']=26
    changed=compile_solution(again)
    assert managed_units(changed)==26
    if dpc:
        assert changed['management']['licensing']['Primary']['rhel']['quantity']==26


def test_rhel_defaults_preserve_explicit_service_lines_and_do_not_double_charge():
    solution,_=imported(['RHEL 9']*3)
    existing=next(n for n in solution['nodes'] if n['sku']=='managed-24')
    manual={**deepcopy(existing),'id':'customer-agreed-os-service','quantity':2}
    solution['nodes'].append(manual)
    result=compile_solution(solution)
    assert managed_units(result)==3
    assert next(n for n in result['nodes'] if n['id']==manual['id'])==manual
    assert managed_units(compile_solution(result))==3


def test_windows_and_unknown_guest_lifecycle_are_not_changed_by_rhel_default():
    solution,_=imported(['Windows Server 2016','Unknown Linux'])
    before=deepcopy(solution)
    result=defaults.compilation_defaults(solution)
    assert result==before
    assert 'rhel' not in result['management']['licensing']['Primary']
    assert result['management']['licensing']['Primary']['windows']['quantity']>0
    assert assess_guest_os('Windows Server 2016')['status']=='review_required'
    assert assess_guest_os('Unknown Linux')['status']=='version_required'


def test_managed_rhel_minor_is_not_assumed_certified_or_licensed():
    solution,_=imported(['RHEL 9.2'])
    assert managed_units(solution)==1
    assert assess_guest_os('RHEL 9.2')['status']=='review_required'
    assert assess_guest_os('RHEL 9.2')['support_end'] is None
    plan=solution['management']['licensing']['Primary']['rhel']
    assert plan['status']=='unknown'
    assert not solution['management']['attestations']


def test_shared_ha_intent_preserves_tenant_and_vip_billing_quantities():
    solution=domain.new_solution('Shared services','shared','2 VMs, backup, no DR')
    before={n['id']:n['quantity'] for n in solution['nodes'] if n['sku'] in ('firewall','lb')}
    result=compile_solution(solution)
    assert result['facts']['ha_required'] is True
    assert {n['id']:n['quantity'] for n in result['nodes'] if n['id'] in before}==before


def test_hyperscaler_is_not_given_an_ntt_managed_service_default():
    solution={'platform':'aws','facts':{},'nodes':[],'workloads':[{'guest_os':'RHEL 9'}]}
    assert defaults.compilation_defaults(deepcopy(solution))==solution
