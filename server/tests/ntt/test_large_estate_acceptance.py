"""Synthetic 150-VM estate: DR change, independent decisions, export and local CPQ."""
import base64
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
import json
import os
from pathlib import Path
import uuid

import pytest
from pypdf import PdfReader
from docx import Document
from services.ntt import service, release, cpq, connectors, proposal, proposal_files
from services.platform import workspaces as w
from test_walkthrough_acceptance import isolated_workspace, fixture_module, ORG
from test_dpc_planning_offer import OPTIONS


@pytest.mark.skipif(os.getenv('NTT_LARGE_ESTATE_WORKBOOK') is None, reason='Isolated workbook acceptance is opt-in')
def test_large_estate_dr_change_and_stakeholder_approval(isolated_workspace, monkeypatch, tmp_path):
    path=Path(os.environ['NTT_LARGE_ESTATE_WORKBOOK'])
    deal=service.create('fixture-sales', ORG, {'role':'sales','customer_id':'acme',
        'name':'Enterprise private cloud migration','mode':'dedicated',
        'brief':'Rehost the imported enterprise estate to NTT DPC in India. Fully managed RHEL 9, backup all VMs, no DR initially.',
        'entry_intent':'migration','migration_target':'ntt_dpc','request_id':str(uuid.uuid4())})
    def mutate(role,action,**fields):
        nonlocal deal
        deal=service.mutate('fixture-'+role,ORG,deal['id'],{'role':role,'action':action,'revision':deal['revision'],**fields})
    def assess(scope):
        nonlocal deal
        preview=service.migration_preview('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision'],'options':{'settings':{**OPTIONS,'dr_scope':scope}}})
        mutate('sales','migration_apply',assessment_id=preview['assessment_id'])
    def submit():
        mutate('sales','submit',review_token=deal['review_plan']['token'],confirm_defaults=True)
    preview=service.intake_preview('fixture-sales',ORG,deal['id'],path.read_bytes(),path.name,'sales','openshift_virtualization',deal['revision'])
    assert not preview['issues']
    mutate('sales','intake_apply',intake_id=preview['intake_id'])
    source=json.dumps(deal['solution']['migration']['source_estate'],sort_keys=True)
    assess('none')
    initial=deal['solution']['migration']['assessment']['licensing']['benefit']['scenarios'][0]
    assert initial['source_annual']=='229515.26' and initial['target_annual']=='72000.00'
    assert deal['pricing']['complete'] and deal['pricing']['setup']==24000*(1-deal['solution']['discount']/100)
    assert not [t for t in deal['review_work']['items'] if t['blocking'] and t['status']=='open']
    submit()
    assert set(deal['pending'])=={'architect','product','delivery','finance'}
    mutate('architect','approve',note='Accept initial platform design and declared planning conditions.')
    assert deal['approvals']['architect']['status']=='approved'
    assess('all')
    assert deal['status']=='draft' and not deal['approvals']
    assert len(deal['solution']['workloads'])==150
    assert all(v['mode']=='warm' for k,v in deal['solution']['recovery_plan'].items() if k.startswith('intake-'))
    assert len([n for n in deal['solution']['nodes'] if n.get('recovery_of','').startswith('intake-')])==150
    assert deal['pricing']['complete'] and deal['pricing']['setup']==25500*(1-deal['solution']['discount']/100)
    assert not [t for t in deal['review_work']['items'] if t['blocking'] and t['status']=='open']
    dr=deal['solution']['migration']['assessment']['licensing']['benefit']['scenarios'][0]
    assert dr['target_annual']=='144000.00' and dr['savings_percent']=='37.26'
    # A cost scenario is persisted independently and must not reprice the quote.
    quoted=deepcopy(deal['pricing'])
    base=service.cost_scenario('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision']})
    changed=service.cost_scenario('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision'],
        'save':True,'inputs':{'name':'Egress sensitivity','additional':[{'id':'egress','label':'Egress','side':'target','cadence':'monthly','quantity':'1','unit_cost':'100'}]}})
    assert service.detail('fixture-sales',ORG,deal['id'],'sales')['pricing']==quoted
    assert Decimal(base['summary']['savings_total'])-Decimal(changed['summary']['savings_total'])==Decimal(3600)
    # The same editable graph payload used by the canvas must reach pricing and
    # Product's exception queue; a new request never acquires an invented price.
    original_monthly=deal['pricing']['monthly']
    design=deepcopy(deal['solution'])
    design['nodes'].append({'id':'extra-registry','sku':'custom','label':'Additional managed image registry',
        'quantity':1,'zone':'Primary','placement':'dedicated','security_zone':'management',
        'position':{'x':100,'y':100},'note':'Product must confirm a purchasable registry service.'})
    design['edges'].append({'id':'registry-access','source':'intake-1','target':'extra-registry','kind':'dependency','label':'Image pull','basis':'confirmed'})
    mutate('sales','save',solution=design)
    assert not deal['pricing']['complete']
    assert any(t['owner']=='product' and t['blocking'] for t in deal['review_work']['items'])
    mutate('product','map_product',node_id='extra-registry',sku='dpc-registry',quantity=1,
           note='Approved existing managed registry offering covers this additional service request.')
    assert deal['pricing']['complete'] and deal['status']=='draft' and not deal['approvals']
    expected=100*(1-deal['solution']['discount']/100)
    assert deal['pricing']['monthly']==original_monthly+expected
    assert any(e['id']=='registry-access' for e in deal['solution']['edges'])
    mapped=next(line for line in deal['pricing']['lines'] if line['node']=='extra-registry')
    assert mapped['sku']=='NTT-DPC-REGISTRY' and mapped['total']==expected
    mutate('sales','discount',discount=10,note='Request ten percent discount for the enterprise migration commitment.')
    submit()
    with pytest.raises(w.Forbidden):
        service.mutate('fixture-sales',ORG,deal['id'],{'role':'sales','action':'request_price_exception','revision':deal['revision'],'note':'Unauthorized self escalation must fail.'})
    mutate('finance','request_price_exception',note='Request Business Head acceptance of this strategic ten percent price concession.')
    assert 'business_head' in deal['pending']
    price_request=deal['approvals']['business_head']['price_acceptance']
    assert price_request['monthly']==deal['pricing']['monthly'] and price_request['discount']==10
    with pytest.raises(w.Conflict):
        service.release_deal('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision']})
    for role in ('architect','product','delivery','finance'):
        mutate(role,'approve',note='Accept revised primary and DR scope, commercial request and owned proposal conditions. Delivery validation remains due.')
    assert deal['status']=='in_review' and deal['pending']==['business_head']
    mutate('business_head','approve_exception',note='Accept the exact ten percent concession for this revision; Finance owns the commercial conditions.')
    assert deal['status']=='approved'
    assert all(a['actor']=='fixture-'+role for role,a in deal['approvals'].items())
    assert not deal['solution']['evidence']
    assert json.dumps(deal['solution']['migration']['source_estate'],sort_keys=True)==source
    document=proposal.build(deal)
    assert document['commercials']['complete']
    assert document['environment']['recovery_region']=='Bengaluru'
    assert 'No DR initially' not in document['executive_summary']
    assert 'Recovery infrastructure is included in Bengaluru' in document['executive_summary']
    assert document['proposal_conditions']
    exports={}
    for fmt in ('pdf','docx'):
        exported=proposal_files.export(deal,fmt)
        assert not exported['is_quote']
        data=base64.b64decode(exported['content_base64'])
        Path('/tmp/NTT_150VM_Proposal_With_DR.'+fmt).write_bytes(data)
        if fmt=='pdf':
            reader=PdfReader(BytesIO(data));text='\n'.join(p.extract_text() for p in reader.pages)
            exports['pdf_pages']=len(reader.pages)
        else:
            doc=Document(BytesIO(data));text='\n'.join(p.text for p in doc.paragraphs)+'\n'+'\n'.join(c.text for t in doc.tables for r in t.rows for c in r.cells)
        assert 'Commercial proposal' in text and 'Managed services & responsibilities' in text and 'Commercial terms' in text
        assert 'Bengaluru' in text and '10%' in text
        assert 'Recorded stakeholder decisions' in text
        assert f'{Decimal(str(deal["pricing"]["monthly"])):,.2f}' in text
    deal=service.release_deal('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision']})
    assert not deal['release_state']['quote_ready']
    rid=deal['release_state']['id']
    class LocalSecrets:
        def store_secret(self,key,value):return 'synthetic-local-fixture:'+key
    import utils.secrets
    monkeypatch.setattr(utils.secrets,'get_secrets_backend',lambda:LocalSecrets())
    module=fixture_module('ntt_cpq_simulator')
    connectors.manage('fixture-admin',ORG,module.connection_payload())
    simulator=module.SQLiteCPQSimulator(tmp_path/'cpq.sqlite3')
    calls=[]
    def transport(spec,method,path,body=None):
        with w.transaction('fixture-sales',ORG) as (cur,_):
            assert release.load(cur,ORG,isolated_workspace['workspace_id'],rid)
        calls.append(method)
        return simulator(spec,method,path,body)
    result=cpq.dispatch('fixture-sales',ORG,rid,{'role':'sales'},transport=transport)
    assert result['quote_ready'] and result['status']=='reconciled'
    assert cpq.dispatch('fixture-sales',ORG,rid,{'role':'sales'},transport=transport)==result
    assert calls==['POST','GET']
    from concurrent.futures import ThreadPoolExecutor
    from time import perf_counter
    def measured_read(_):
        started=perf_counter();read=service.detail('fixture-sales',ORG,deal['id'],'sales')
        assert read['release_state']['quote_ready'] and len(read['solution']['workloads'])==150
        return round((perf_counter()-started)*1000,2)
    with ThreadPoolExecutor(max_workers=4) as readers:
        read_ms=list(readers.map(measured_read,range(4)))
    report={'workloads':150,'source_cores':576,'initial_savings':initial,'dr_savings':dr,
            'approvals':deal['approvals'],'pricing_with_dr_and_discount':deal['pricing'],
            'approval_reset_on_dr_change':True,'no_synthetic_attestations':True,
            'exports':exports,'concurrent_detail_read_ms':read_ms,
            'cpq':'Local simulator reconciled; no live quote sent'}
    Path('/tmp/ntt150-acceptance-report.json').write_text(json.dumps(report,indent=2,default=str))
