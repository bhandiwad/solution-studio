"""Context provenance, policy impact and a real scoped harness/deal journey."""
import asyncio
from copy import deepcopy
from io import BytesIO
import json
import os
from types import SimpleNamespace
from uuid import uuid4
import pytest
from openpyxl import Workbook
from services.context_handler import documents
from services.ntt import ai, context, service, rule_store, rule_impact
from services.ntt.domain import new_solution, validate
from services.ntt.topology import wire, findings
from services.platform import workspaces as w
from test_walkthrough_acceptance import isolated_workspace, ORG


def test_spreadsheet_preserves_cells_and_does_not_execute_formula():
    workbook=Workbook();sheet=workbook.active;sheet.title='Requirements'
    sheet.append(['Service','Quantity']);sheet.append(['Application VMs',10]);sheet['C2']='=B2*4'
    stream=BytesIO();workbook.save(stream)
    parsed=documents.parse(stream.getvalue(),'requirements.xlsx')
    assert any(u['location']=='Requirements!B2' and '10' in u['text'] for u in parsed['units'])
    formula=next(u for u in parsed['units'] if u.get('formula'))
    assert formula['formula']=='=B2*4' and not formula['cached']
    assert parsed['issues'][0]['location']=='Requirements!C2'
    assert documents.parse(b'Requirement,Value\nBackup,All workloads','scope.csv')['units'][1]['location']=='Row 2'
    with pytest.raises(ValueError):documents.parse(b'broken','bad.docx')


def test_scanned_pdf_uses_context_handler_ocr():
    from pypdf import PdfWriter
    pdf=PdfWriter();pdf.add_blank_page(width=600,height=800);stream=BytesIO();pdf.write(stream)
    calls=[]
    def ocr(data,number):calls.append(number);return 'All production workloads require backup for thirty days.'
    parsed=documents.parse(stream.getvalue(),'scan.pdf',ocr=ocr)
    assert calls==[1] and parsed['units'][0]['extraction']=='ocr'
    assert parsed['units'][0]['location']=='Page 1' and parsed['issues']


def test_application_connections_use_groups_and_preserve_explicit_edges():
    from sample_estate import sample_estate
    solution=sample_estate('Applications','shared','')
    db=next(n for n in solution['nodes'] if n['sku']=='db');db['application_group']='checkout'
    app=next(n for n in solution['nodes'] if n['sku'].startswith('vm-'));app['application_group']='checkout'
    other=deepcopy(db);other.update(id='reporting-db',label='Reporting',application_group='reporting');solution['nodes'].append(other)
    # Remove legacy sample relationships to exercise actual generation.
    solution['edges']=[]
    result=wire(deepcopy(solution))
    pairs={(e['source'],e['target']) for e in result['edges'] if e['kind']=='traffic'}
    assert (app['id'],db['id']) in pairs and (app['id'],other['id']) not in pairs
    lb=next(n for n in solution['nodes'] if n['sku']=='lb')
    assert (lb['id'],app['id']) in pairs
    manual={'id':'flow-user-confirmed','basis':'confirmed','source':app['id'],'target':other['id'],'kind':'traffic','label':'Read-only reporting'}
    result['edges'].append(manual)
    assert manual in wire(result,replace=True)['edges']
    assert wire(deepcopy(result))==result


def test_rule_impact_ignores_unrelated_scope_but_detects_applicable_policy():
    from test_rule_drafts import custom
    rule=custom(scope='dr');changed={**rule,'threshold':30}
    no_dr=new_solution('No recovery','shared','10 VMs, backup, no DR')
    assert rule_impact.affected(no_dr,[rule],[changed])==[]
    all_rule=custom();all_changed={**all_rule,'threshold':30}
    assert rule_impact.affected(no_dr,[all_rule],[all_changed])==[all_rule['id']]


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST')!='1',reason='Real scoped database journey is opt-in')
def test_context_scopes_publication_harness_delegation_and_stale_apply(isolated_workspace,monkeypatch):
    wid=isolated_workspace['workspace_id']
    deal=service.create('fixture-sales',ORG,{'request_id':str(uuid4()),'role':'sales','customer_id':'acme','name':'Context journey','mode':'shared','brief':'10 VMs, 1 TB storage, backup, no DR'})
    other=service.create('fixture-sales',ORG,{'request_id':str(uuid4()),'role':'sales','customer_id':'meridian','name':'Separate customer','mode':'shared','brief':'2 VMs, no DR'})
    ids=[]
    for scope,actor in [('organisation','fixture-architect'),('customer','fixture-sales'),('deal','fixture-sales')]:
        row=context.upload(actor,ORG,('Source '+scope+'\nAll workloads must have backup. Preserve the explicit no DR scope.').encode(),scope+'.txt',{'role':actor[8:],'scope':scope,'customer_id':'acme','deal_id':deal['id']},background=False)
        ids.append(row['id'])
        before=context.detail(actor,ORG,row['id'],actor[8:]);assert before['status']=='draft'
        context.mutate(actor,ORG,row['id'],{'role':actor[8:],'revision':1,'action':'publish'})
    with w.transaction('fixture-sales',ORG) as (cur,_):
        mine=context.retrieve(cur,ORG,wid,customer_id='acme',deal_id=deal['id'],query='backup')
        theirs=context.retrieve(cur,ORG,wid,customer_id='meridian',deal_id=other['id'])
    assert len(mine['sources'])==3 and len(theirs['sources'])==1
    with pytest.raises(w.Forbidden):context.upload('fixture-sales',ORG,b'Unapproved organisational policy.','bad.txt',{'role':'sales','scope':'organisation'},background=False)
    with pytest.raises(w.Forbidden):context.listing('fixture-customer',ORG,{'role':'customer'})
    with w.transaction('fixture-sales',ORG) as (cur,_):
        # Save a real revision-bound proposal with current references.
        proposal={'answers':{},'facts':{},'components':[]}
        from services.platform import versions
        proposal_id=str(uuid4())
        cur.execute("INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,'conversation',%s)",(proposal_id,ORG,wid,deal['id'],deal['revision'],'fixture-sales','sales',versions.canonical({'proposal':proposal,'context_digest':mine['digest'],'context_sources':mine['sources']})))
    updated=context.upload('fixture-sales',ORG,b'New customer evidence: backup all workloads, no DR.','customer-v2.txt',{'role':'sales','replace_id':ids[1],'revision':1},background=False)
    # Draft replacement does not change active retrieval.
    with w.transaction('fixture-sales',ORG) as (cur,_):assert context.retrieve(cur,ORG,wid,customer_id='acme',deal_id=deal['id'])['digest']==mine['digest']
    context.mutate('fixture-sales',ORG,ids[1],{'role':'sales','revision':2,'action':'publish'})
    with pytest.raises(w.Conflict,match='documents changed'):
        service.mutate('fixture-sales',ORG,deal['id'],{'role':'sales','revision':deal['revision'],'action':'apply','proposal_id':proposal_id})
    assert service.detail('fixture-sales',ORG,deal['id'],'sales')['revision']==deal['revision']
    from pandita_harness.agent.contracts import ModelResult
    original=ai.PlatformProvider.generate
    async def fixture_provider(self,model,instructions,messages,tools,max_tokens,request_timeout):
        if model.model_ref=='rfp-coordinator':return await original(self,model,instructions,messages,tools,max_tokens,request_timeout)
        return ModelResult(text=json.dumps({'clauses':[{'specialist':model.model_ref}],'facts':[]}),input_tokens=50,output_tokens=20)
    monkeypatch.setattr(ai.PlatformProvider,'generate',fixture_provider)
    schema={'type':'object','properties':{'clauses':{'type':'array','items':{'type':'object','properties':{'specialist':{'type':'string'}},'required':['specialist'],'additionalProperties':False}},'facts':{'type':'array','items':{'type':'string'}}},'required':['clauses','facts'],'additionalProperties':False}
    with ai.bound(ai.Scope('fixture-sales',ORG,wid,'sales',deal['id'],deal['revision'])):
        result=ai.invoke('rfp-test',[('system','Extract source-grounded facts.'),('human','Test evidence')],schema=schema,delegated=True)
    assert len(json.loads(result.content)['clauses'])==3
    assert len([t for t in result.response_metadata['harness']['trace'] if t['event']=='agent.delegated'])==3


@pytest.mark.skipif(os.getenv('NTT_LIVE_RFP_TEST')!='1',reason='Configured-provider acceptance is opt-in')
@pytest.mark.parametrize('filename',['2150_2025080121344641874.pdf','Etisalat_Afghanistan_VMware_Migration_RFP_EA_02-11-2025.docx'])
def test_real_rfp_delegation_citations_and_handover(isolated_workspace,filename):
    from pathlib import Path
    from services.ntt import rfp,proposal
    import time
    started=time.monotonic()
    data=(Path('/tmp/ntt-rfps')/filename).read_bytes()
    row=rfp.upload('fixture-sales',ORG,data,filename,'sales')
    counts={'resumed':0,'fresh':0};extractor=None;retries=0
    if os.getenv('NTT_RESUME_RFP_RECEIPTS')=='1':
        from recorded_rfp import completed_receipts,resume_extractor
        extractor=resume_extractor(completed_receipts(),counts)
    for _ in range(row['progress']['total']+4):
        if row['status']=='complete':break
        row=rfp.step('fixture-sales',ORG,row['id'],{'role':'sales'},extractor=extractor)
        if row['status']=='failed':
            retries+=1
            assert retries<=2,row['error']
    assert row['status']=='complete' and len(row['specialists'])==3
    assert row['assessment']['clauses'] and row['agent_runs']
    assert all(len([e for e in run['trace'] if e['event']=='agent.delegated'])==3 for run in row['agent_runs'])
    handed=rfp.handover('fixture-sales',ORG,row['id'],{'role':'sales','revision':row['revision']},apply=True)
    deal=service.detail('fixture-sales',ORG,handed['deal_id'],'sales')
    assert deal['status']=='draft' and not deal['approvals']
    assert proposal.build(deal)['rfp_response']['sha256']==row['document']['sha256']
    report={'file':filename,'receipt_recovery':counts,'resume_attempts':retries,'seconds':round(time.monotonic()-started,2),'sections':row['progress']['total'],'clauses':len(row['assessment']['clauses']),'delegated_calls':3*len(row['agent_runs']),'handover':True,'approval_fabricated':False}
    Path('/tmp/ntt-rfp-'+Path(filename).stem+'.json').write_text(json.dumps(report,indent=2))


@pytest.mark.skipif(os.getenv('NTT_LIVE_ADVICE_TEST')!='1',reason='Configured-provider advice acceptance is opt-in')
def test_read_only_advice_paths_use_harness(isolated_workspace):
    from services.ntt import rfp
    from test_rfp import workbook_bytes,extracted
    deal=service.create('fixture-sales',ORG,{'request_id':str(uuid4()),'role':'sales','customer_id':'acme','name':'Advice verification','mode':'shared','brief':'10 VMs, backup, no DR'})
    advice=service.research('fixture-sales',ORG,deal['id'],{'role':'sales','kind':'assistant','query':'Explain the backup scope and any material missing inputs. Do not change this design.'})
    assert advice['harness']['purpose']=='solution-advice'
    assert service.detail('fixture-sales',ORG,deal['id'],'sales')['revision']==deal['revision']
    row=rfp.upload('fixture-sales',ORG,workbook_bytes(),'Advice fixture.docx','sales')
    row=rfp.step('fixture-sales',ORG,row['id'],{'role':'sales'},extractor=extracted)
    answer=rfp.chat('fixture-sales',ORG,row['id'],{'role':'sales','question':'Which technical requirements need human evidence? Cite the RFP.'})
    assert answer['harness']['purpose']=='rfp-advice' and answer['sources']


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST')!='1',reason='Real scoped database journey is opt-in')
def test_rfp_background_progress_and_duplicate_submission(isolated_workspace):
    from threading import Event
    import time
    from services.ntt import rfp
    from test_rfp import workbook_bytes,extracted
    started,finish=Event(),Event();calls=[]
    row=rfp.upload('fixture-sales',ORG,workbook_bytes(),'Background assessment.docx','sales')
    def slow(units):
        calls.append(1);started.set()
        assert finish.wait(10)
        return extracted(units)
    before=time.monotonic()
    try:
        row=rfp.step('fixture-sales',ORG,row['id'],{'role':'sales'},extractor=slow,background=True)
        assert time.monotonic()-before<2 and row['status']=='analysing'
        assert started.wait(3)
        again=rfp.step('fixture-sales',ORG,row['id'],{'role':'sales'},extractor=slow,background=True)
        assert again['status']=='analysing' and len(calls)==1
    finally:
        finish.set()
    for _ in range(30):
        row=rfp.detail('fixture-sales',ORG,row['id'],'sales')
        if row['status']=='complete':break
        time.sleep(.1)
    assert row['status']=='complete' and len(calls)==1
