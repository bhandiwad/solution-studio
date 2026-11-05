from services.ntt.workflow import dispatch
from temporalio.client import Client


def test_review_workflow_tracks_submitted_revision(monkeypatch):
    calls=[]
    class LocalClient:
        async def start_workflow(self,name,payload,**kwargs):calls.append((name,payload,kwargs))
    async def connect(*args,**kwargs):return LocalClient()
    monkeypatch.setattr(Client,'connect',connect)
    dispatch('user','org','deal',8)
    assert calls[0][1]['solution_revision']==8
    assert calls[0][2]['id']=='ntt-deal-8'


def test_review_poll_uses_provisioned_role_not_sales_impersonation(monkeypatch):
    import asyncio
    from services.ntt.workflow import review_status
    calls=[]
    def detail(user,org,deal,requested):
        calls.append(requested)
        return {'status':'in_review','approvals':{'architect':{'solution_revision':8}}}
    monkeypatch.setattr('services.ntt.service.detail',detail)
    assert asyncio.run(review_status({'user':'architect','org':'org','deal':'deal','solution_revision':8}))=='in_review'
    assert calls==[None]
