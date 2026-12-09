from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json

import pytest

from services.ntt import domain, dpc, service

@pytest.fixture(autouse=True)
def scoped_test_workspace(monkeypatch):
    from types import SimpleNamespace
    from services.platform import scoped_access
    monkeypatch.setattr(scoped_access,'context',lambda *args:SimpleNamespace(application='ntt'))
    from services.ntt import accounts
    monkeypatch.setattr(accounts,'list_accounts',lambda *args:service.CUSTOMERS)


def summary_row():
    solution=dpc.activate(domain.new_solution('Compact opportunity','dedicated','24 VMs, backup, no DR'))
    solution['migration']={'source_estate':{'workloads':[{'name':'source'}]*100},'assessment':{'large':'x'*50000}}
    return ('deal-id','acme',solution,3,'in_review',{'architect':{'status':'pending'},'product':{'status':'approved'}},datetime.now(timezone.utc))


def test_summary_preserves_exact_prices_included_allocations_and_unknown_catalog_lines():
    row=summary_row();before=deepcopy(row)
    result=service.deal_summary(row,'sales');expected=domain.price(row[2])
    assert result['pricing']=={key:expected[key] for key in result['pricing']}
    assert result['component_count']==len(row[2]['nodes'])
    assert result['pending']==['architect']
    assert result['summary_only'] and result['validation_pending']
    assert not {'checks','rule_results','review_plan','release_state','approvals'}&result.keys()
    assert not {'nodes','migration','evidence','workloads','edges'}&result['solution'].keys()
    assert len(json.dumps(result))<4000
    assert row==before
    row[2]['nodes'].append({'id':'unpriced','sku':'custom','label':'Unmapped service','quantity':1,'zone':'Primary'})
    assert service.deal_summary(row,'sales')['pricing']['complete'] is False


def test_summary_hides_internal_pending_reviews_and_pricing_floors_from_customer():
    result=service.deal_summary(summary_row(),'customer')
    assert result['pending']==[]
    assert not {'lines','floor','finance_required','approvals'}&result['pricing'].keys()


def test_snapshot_bulk_reads_without_running_full_validation_or_taking_write_locks(monkeypatch):
    row=summary_row();calls=[];active={'transaction':False}
    class Cursor:
        def execute(self,sql,args):
            calls.append((sql,args))
            assert 'FOR UPDATE' not in sql
            self.sql=sql
        def fetchone(self):
            if 'platform_workspaces' in self.sql:return ('workspace-id',)
            if 'ntt_members' in self.sql:return ('architect',)
            if 'ntt_rulebooks' in self.sql:return None
            raise AssertionError(self.sql)
        def fetchall(self):return [deepcopy(row)]*100 if 'FROM ntt_deals' in self.sql else []
    @contextmanager
    def transaction(user,org):
        assert (user,org)==('reviewer','tenant')
        active['transaction']=True
        try:yield Cursor(),False
        finally:active['transaction']=False
    monkeypatch.setattr(service.w,'transaction',transaction)
    monkeypatch.setattr(service.w,'get',lambda cur,org,wid,user,manager:None)
    from services.ntt import identity
    monkeypatch.setattr(identity,'enforce_request',lambda user,org,assigned:None)
    def forbidden(*args,**kwargs):raise AssertionError('Full deal validation must not run during a list refresh.')
    for name in ('public','released_public','load','evaluate','checks'):monkeypatch.setattr(service,name,forbidden)
    original=service.deal_summary
    def summary(row,role):
        assert not active['transaction']
        return original(row,role)
    monkeypatch.setattr(service,'deal_summary',summary)
    result=service.snapshot('reviewer','tenant','architect')
    assert len(result['deals'])==100
    assert len(calls)==8  # One bounded workspace-persona directory read, never per deal.
    assert sum('FROM ntt_deals' in sql for sql,_ in calls)==1
    assert all(args[:2]==('tenant','workspace-id') for sql,args in calls if 'FROM ntt_deals' in sql)
    assert result['role']=='architect' and not result['administrator']
    with pytest.raises(service.w.Forbidden):service.snapshot('reviewer','tenant','finance')


def test_workspace_writers_still_take_exclusive_lock(monkeypatch):
    calls=[]
    class Cursor:
        def execute(self,sql,args):calls.append(sql)
        def fetchone(self):return ('workspace-id',)
    monkeypatch.setattr(service.w,'get',lambda *args:None)
    assert service.workspace(Cursor(),'user','tenant',True)=='workspace-id'
    assert calls[0].endswith('FOR UPDATE')
