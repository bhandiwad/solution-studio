"""Chat-origin DC/DR uses the same deterministic review and proposal pipeline."""
import os
import uuid
import pytest
from services.ntt import service, proposal
from test_walkthrough_acceptance import isolated_workspace, ORG
from test_chat_dpc_scope import BRIEF


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST')!='1', reason='Isolated committed workflow is opt-in')
def test_chat_dc_dr_reaches_independent_reviews_and_priced_proposal(isolated_workspace):
    deal=service.create('fixture-sales',ORG,{'role':'sales','customer_id':'acme',
        'name':'Managed application DC and DR','mode':'dedicated','brief':BRIEF,'request_id':str(uuid.uuid4())})
    assert not deal['solution'].get('workloads')
    assert deal['pricing']['complete']
    blocking=[(t['id'],t.get('title'),t.get('detail')) for t in deal['review_work']['items'] if t['blocking'] and t['status']=='open']
    assert not blocking, blocking
    deal=service.mutate('fixture-sales',ORG,deal['id'],{'role':'sales','action':'submit',
        'revision':deal['revision'],'review_token':deal['review_plan']['token'],'confirm_defaults':True})
    assert set(deal['pending'])=={'architect','product','delivery','finance'}
    for role in ('architect','product','delivery','finance'):
        deal=service.mutate('fixture-'+role,ORG,deal['id'],{'role':role,'action':'approve',
            'revision':deal['revision'],'note':'Accept this planning proposal and owned conditions; delivery performance evidence remains due.'})
    assert deal['status']=='approved'
    document=proposal.build(deal)
    assert document['commercials']['complete']
    assert document['environment']['recovery_region']=='Bengaluru'
    assert document['proposal_conditions']
    assert all(a['actor']=='fixture-'+role for role,a in deal['approvals'].items())
