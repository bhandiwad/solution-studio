import asyncio
import os
from datetime import timedelta
from temporalio import workflow, activity
from temporalio.common import RetryPolicy

@activity.defn(name='ntt_review_status')
async def review_status(payload):
    def read():
        from .service import detail
        deal=detail(payload['user'],payload['org'],payload['deal'],None)
        if deal['approvals'] and any(a['solution_revision']!=payload['solution_revision'] for a in deal['approvals'].values()):return 'superseded'
        return deal['status']
    return await asyncio.to_thread(read)

@workflow.defn(name='NttDealReview')
class NttDealReview:
    @workflow.run
    async def run(self,payload):
        for _ in range(30*24*60):
            state=await workflow.execute_activity('ntt_review_status',payload,start_to_close_timeout=timedelta(seconds=30),retry_policy=RetryPolicy(maximum_attempts=3))
            if state!='in_review':return state
            await workflow.sleep(timedelta(minutes=1))
        return 'review_window_elapsed'

def dispatch(user,org,deal,revision):
    async def start():
        from temporalio.client import Client
        from temporalio.exceptions import WorkflowAlreadyStartedError
        client=await Client.connect(os.getenv('TEMPORAL_ADDRESS','temporal:7233'),namespace=os.getenv('TEMPORAL_NAMESPACE','default'))
        try:
            await client.start_workflow('NttDealReview',{'user':user,'org':org,'deal':deal,'solution_revision':revision},id=f'ntt-{deal}-{revision}',task_queue=os.getenv('TEMPORAL_TASK_QUEUE','aurora-workflows-v2'),execution_timeout=timedelta(days=31))
        except WorkflowAlreadyStartedError:pass
    asyncio.run(start())
