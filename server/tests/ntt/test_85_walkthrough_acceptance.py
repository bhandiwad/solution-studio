"""Actual 85-VM workbook through conditional release and durable local CPQ."""
import json
import os
from pathlib import Path
import uuid

import pytest
from services.ntt import service, release, cpq, connectors, proposal
from services.platform import workspaces as w
from test_walkthrough_acceptance import isolated_workspace, fixture_module, ORG
from test_dpc_planning_offer import OPTIONS


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST') != '1', reason='Isolated database acceptance is opt-in')
def test_original_85_workbook_to_quote_with_no_synthetic_attestations(isolated_workspace, monkeypatch, tmp_path):
    path = Path(os.environ['NTT_85_WORKBOOK'])
    deal = service.create('fixture-sales', ORG, {'role': 'sales', 'customer_id': 'acme',
        'name': '85-VM acceptance', 'mode': 'dedicated', 'brief': 'Rehost the estate in India on NTT DPC; backup, no DR.',
        'entry_intent': 'migration', 'migration_target': 'ntt_dpc', 'request_id': str(uuid.uuid4())})
    def mutate(role, action, **fields):
        nonlocal deal
        deal = service.mutate('fixture-'+role, ORG, deal['id'], {'role':role, 'action':action, 'revision':deal['revision'], **fields})
    preview = service.intake_preview('fixture-sales', ORG, deal['id'], path.read_bytes(), path.name, 'sales', 'openshift_virtualization', deal['revision'])
    mutate('sales', 'intake_apply', intake_id=preview['intake_id'])
    before = json.dumps(deal['solution']['migration']['source_estate'], sort_keys=True)
    assessment = service.migration_preview('fixture-sales', ORG, deal['id'], {'role':'sales', 'revision':deal['revision'], 'options':{'settings':OPTIONS}})
    mutate('sales', 'migration_apply', assessment_id=assessment['assessment_id'])
    if os.environ.get('NTT_LIVE_MODEL_TEST')=='1':
        from services.ntt import context
        for scope,actor in [('organisation','architect'),('customer','sales'),('deal','sales')]:
            doc=context.upload('fixture-'+actor,ORG,('Planning reference '+scope+'\nNTT manages the estate. Back up every imported workload. Application DR is excluded from this opportunity.').encode(),scope+'.txt',{'role':actor,'scope':scope,'customer_id':'acme','deal_id':deal['id']},background=False)
            context.mutate('fixture-'+actor,ORG,doc['id'],{'role':actor,'revision':doc['revision'],'action':'publish'})
        result=service.research('fixture-sales',ORG,deal['id'],{'role':'sales','kind':'design','query':'Use the published context. Confirm backup for all imported workloads and keep no DR. Preserve all imported VM quantities and the current priced architecture.'})
        assert result['harness']['session_id'] and len(result['context_sources'])==3
        mutate('sales','apply',proposal_id=result['proposal_id'])
        assert len(deal['solution']['context_sources'])==3
        assert not any(n['zone']=='Recovery' for n in deal['solution']['nodes'])
        assert proposal.build(deal)['context_sources']
        # A revised design invalidates the prior assessment; recompute before release.
        fresh=service.migration_preview('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision'],'options':{'settings':OPTIONS}})
        mutate('sales','migration_apply',assessment_id=fresh['assessment_id'])
    assert len(deal['solution']['workloads']) == 85
    assert deal['pricing']['complete']
    assert not [t for t in deal['review_work']['items'] if t['blocking'] and t['status']=='open']
    assert deal['review_work']['conditions']
    assert proposal.build(deal)['proposal_conditions']
    assert not deal['solution']['evidence']
    mutate('sales','submit',review_token=deal['review_plan']['token'],confirm_defaults=True)
    assert set(deal['pending']) == {'architect','product','delivery','finance'}
    with pytest.raises(w.Conflict):
        service.release_deal('fixture-sales', ORG, deal['id'], {'role':'sales', 'revision':deal['revision']})
    for role in ('architect','product','delivery','finance'):
        mutate(role,'approve',note='Accept this planning scope and the recorded proposal conditions; delivery acceptance remains outstanding.')
    assert deal['status']=='approved'
    deal = service.release_deal('fixture-sales', ORG, deal['id'], {'role':'sales','revision':deal['revision']})
    assert not deal['release_state']['quote_ready']
    rid = deal['release_state']['id']
    class LocalSecrets:
        def store_secret(self,key,value):return 'synthetic-local-fixture:'+key
    import utils.secrets
    monkeypatch.setattr(utils.secrets,'get_secrets_backend',lambda:LocalSecrets())
    simulator_module = fixture_module('ntt_cpq_simulator')
    connectors.manage('fixture-admin', ORG, simulator_module.connection_payload())
    simulator = simulator_module.SQLiteCPQSimulator(tmp_path/'cpq.sqlite3')
    calls=[]
    def transport(spec,method,path,body=None):
        with w.transaction('fixture-sales',ORG) as (cur,_):
            record=release.load(cur,ORG,isolated_workspace['workspace_id'],rid)
            assert record['snapshot']['proposal_conditions']
        calls.append(method)
        return simulator(spec,method,path,body)
    result=cpq.dispatch('fixture-sales',ORG,rid,{'role':'sales'},transport=transport)
    assert result['quote_ready'] and result['status']=='reconciled',result
    assert cpq.dispatch('fixture-sales',ORG,rid,{'role':'sales'},transport=transport)==result
    assert calls==['POST','GET']
    final=service.detail('fixture-sales',ORG,deal['id'],'sales')
    assert final['release_state']['quote_ready']
    assert json.dumps(final['solution']['migration']['source_estate'],sort_keys=True)==before
    from services.ntt import proposal_files
    for fmt in ('pdf','docx'):
        exported=proposal_files.export(final,fmt)
        assert len(exported['content_base64'])>1000 and not exported['is_quote']
        import base64
        Path('/tmp/ntt85-context-proposal.'+fmt).write_bytes(base64.b64decode(exported['content_base64']))
    report={'live_harness':os.environ.get('NTT_LIVE_MODEL_TEST')=='1','context_sources':len(final['solution'].get('context_sources',[])), 'exports':['pdf','docx'],'workloads':85,'approvals':list(final['approvals']), 'quote_ready':True,'cpq':'local simulator reconciled',
            'no_evidence_fabricated':not final['solution']['evidence'], 'conditions':final['review_work']['conditions'],
            'savings':[{k:r[k] for k in ('product','source_annual','target_annual','savings_percent')} for r in final['solution']['migration']['assessment']['licensing']['benefit']['scenarios']]}
    Path('/tmp/ntt85-acceptance-report.json').write_text(json.dumps(report,indent=2))
