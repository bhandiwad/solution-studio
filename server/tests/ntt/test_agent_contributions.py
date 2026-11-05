import json
import os
from io import BytesIO
import pytest
from services.ntt import agent_activity as activity, context, rfp, service
from test_walkthrough_acceptance import isolated_workspace, ORG
from test_rfp import workbook_bytes, extracted


def reference():
    return {'passages': [{'id': 'context:1', 'document_id': 'doc1', 'title': 'Change window', 'scope': 'customer', 'version': 1,
                          'location': 'Row 2', 'text': 'Production freezes apply in October.'}]}


def test_activity_reports_actual_outputs_and_validated_sources():
    finding = {'title': 'October cutover', 'source_id': 'p1', 'area': 'Delivery'}
    note = {'source_id': 'context:1', 'effect': 'conflict', 'summary': 'October cutover conflicts with the account freeze.'}
    state = {'agent_id': 'rfp-coordinator', 'run': {'ntt_context': [{'content': json.dumps({'reference_context': reference()})}],
             'frames': [{'messages': [{'role': 'assistant', 'call_id': 'c1', 'call': {'name': 'harness_delegate', 'arguments': {'agent': 'rfp-contract-delivery'}}},
                                     {'role': 'tool', 'call_id': 'c1', 'content': json.dumps({'clauses': [finding], 'facts': [], 'context_notes': [note]})}]}]}}
    events = [{'kind': 'model.started', 'data': {'agent': 'rfp-contract-delivery'}}, {'kind': 'model.completed', 'data': {'agent': 'rfp-contract-delivery', 'elapsed_seconds': 2.5}}]
    cards = activity.contributions(state, events)
    assert len(cards) == 1 and cards[0]['id'] == 'rfp-contract-delivery'
    assert cards[0]['finding_count'] == 1 and cards[0]['seconds'] == 2.5
    assert cards[0]['context_notes'][0]['excerpt'] == reference()['passages'][0]['text']
    assert activity.contributions(state, []) == []
    with pytest.raises(ValueError, match='unavailable source'):
        activity.validate_notes([{**note, 'source_id': 'another-customer'}], reference())


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST') != '1', reason='Scoped database integration opt-in')
def test_rfp_customer_scope_deduplication_and_handover(isolated_workspace, monkeypatch):
    for scope, customer in [('organisation', None), ('customer', 'acme'), ('customer', 'meridian')]:
        role = 'architect' if scope == 'organisation' else 'sales'
        doc = context.upload('fixture-'+role, ORG, f'Planning reference for {scope} {customer}: validate the cutover window.'.encode(), str(customer)+'.txt',
                             {'role': role, 'scope': scope, 'customer_id': customer}, background=False)
        context.mutate('fixture-'+role, ORG, doc['id'], {'role': role, 'revision': doc['revision'], 'action': 'publish'})
    data = workbook_bytes()
    first = rfp.upload('fixture-sales', ORG, data, 'scope.docx', 'sales', 'acme')
    again = rfp.upload('fixture-sales', ORG, data, 'scope.docx', 'sales', 'acme')
    other = rfp.upload('fixture-sales', ORG, data, 'scope.docx', 'sales', 'meridian')
    assert first['id'] == again['id'] and first['id'] != other['id']
    captured = []
    def inspect(units, reference_context=None):
        captured.extend(reference_context['sources']); return extracted(units)
    monkeypatch.setattr(rfp.rfp_analysis, 'extract', inspect)
    row = rfp.step('fixture-sales', ORG, first['id'], {'role': 'sales'})
    assert {r['title'] for r in captured} == {'None.txt', 'acme.txt'}
    linked = rfp.handover('fixture-sales', ORG, row['id'], {'role': 'sales', 'revision': row['revision']}, apply=True)
    assert service.detail('fixture-sales', ORG, linked['deal_id'], 'sales')['customer_id'] == 'acme'
    with pytest.raises(ValueError): rfp.upload('fixture-sales', ORG, data, 'scope.docx', 'sales', 'foreign-customer')


@pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST') != '1', reason='Scoped database integration opt-in')
def test_brief_analysis_retrieves_using_requirements_not_button_label(isolated_workspace, monkeypatch):
    from uuid import uuid4
    from services.ntt import conversation
    brief='10 VMs, backup, no DR. Production cutover in October.'
    deal=service.create('fixture-sales',ORG,{'request_id':str(uuid4()),'role':'sales','customer_id':'meridian','name':'Context relevance','mode':'shared','brief':brief})
    queries=[];original=context.retrieve
    def retrieve(*args,**kwargs):
        queries.append(kwargs['query']);return original(*args,**kwargs)
    monkeypatch.setattr(context,'retrieve',retrieve)
    monkeypatch.setattr(conversation,'design',lambda *args,**kwargs:{'message':'Scope retained.','proposal':{'answers':{},'facts':{},'components':[]}})
    result=service.research('fixture-sales',ORG,deal['id'],{'role':'sales','kind':'design','query':'Analyze the customer brief','analyze_brief':True})
    assert queries==[brief]
    assert result['preview_solution']['facts']['vm_count']==10
    assert result['preview_solution']['facts']['dr_required'] is False
