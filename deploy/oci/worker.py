"""Run the existing NTT review workflow on its dedicated deployment queue."""
import asyncio
import os
from temporalio.client import Client
from temporalio.worker import Worker
from services.ntt.workflow import NttDealReview, review_status

async def main():
    client = await Client.connect(os.environ['TEMPORAL_ADDRESS'])
    worker = Worker(client, task_queue=os.environ['TEMPORAL_TASK_QUEUE'],
                    workflows=[NttDealReview], activities=[review_status])
    await worker.run()

if __name__ == '__main__':
    asyncio.run(main())
