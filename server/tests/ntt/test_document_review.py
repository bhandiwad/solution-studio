from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from threading import BoundedSemaphore
import re

import pytest
from openpyxl import Workbook
from services.context_handler import documents
from services.ntt import context, rfp_analysis
from test_v04_routes import http_workspace


def dimensionless_book(sparse=False):
    workbook=Workbook();sheet=workbook.active
    sheet['A1']='Workloads';sheet['B2']=10
    if sparse:sheet['A60000']='Beyond intake limit'
    raw=BytesIO();workbook.save(raw);result=BytesIO()
    with ZipFile(raw) as source, ZipFile(result,'w',ZIP_DEFLATED) as dest:
        for item in source.infolist():
            data=source.read(item)
            if item.filename.startswith('xl/worksheets/'):
                data=re.sub(rb'<dimension\b[^>]*/>',b'',data)
            dest.writestr(item.filename,data)
    return result.getvalue()


def test_dimensionless_spreadsheet_preserves_values_and_bounds_sparse_rows():
    result=documents.parse(dimensionless_book(),'context.xlsx')
    assert any(u['cell']=='B2' and '10' in u['text'] for u in result['units'])
    with pytest.raises(ValueError,match='50,000'):
        documents.parse(dimensionless_book(sparse=True),'sparse.xlsx')


def test_split_rfp_keeps_context_sources_and_agent_contributions(monkeypatch):
    source={'document_id':'org-1','version':2,'title':'NTT baseline'}
    def extract(units,**kwargs):
        return {'clauses':units,'facts':[],'context_sources':[source],
                'context_notes':[{'source_id':'passage-1','effect':'gap','summary':units[0]['text']}],
                'model':'test','harness':{'session_id':units[0]['id'],'trace':[],'contributions':[{'id':units[0]['id']}]}}
    monkeypatch.setattr(rfp_analysis,'extract',extract)
    units=[{'id':str(i),'text':'Requirement '+str(i)} for i in range(4)]
    result=rfp_analysis.extract_parts(units)
    assert result['clauses']==units and result['context_sources']==[source]
    assert len(result['context_notes'])==2
    assert result['harness']['sessions']==['0','2']
    assert len(result['harness']['contributions'])==2


def test_processing_capacity_is_retryable_and_old_attempt_cannot_overwrite(http_workspace,monkeypatch):
    _,conn=http_workspace
    slots=BoundedSemaphore(1);slots.acquire()
    monkeypatch.setattr(context,'_slots',slots)
    row=context.upload('admin-a','a',b'Backup all workloads.','baseline.txt',
        {'scope':'organisation','role':'architect'})
    assert row['status']=='failed' and 'busy' in row['error']
    queued=[]
    class Executor:
        def submit(self,fn):queued.append(fn)
    monkeypatch.setattr(context,'_workers',Executor())
    slots.release()
    resumed=context.mutate('admin-a','a',row['id'],{'role':'architect','revision':1,'action':'retry'})
    assert resumed['status']=='processing' and len(queued)==1
    original=context.parse
    def parse_then_supersede(data,filename):
        parsed=original(data,filename)
        with conn.cursor() as cur:
            cur.execute("UPDATE ntt_context_documents SET updated_at=clock_timestamp()+interval '1 second' WHERE id=%s",(row['id'],))
        return parsed
    monkeypatch.setattr(context,'parse',parse_then_supersede)
    queued.pop()()
    assert context.detail('admin-a','a',row['id'],'architect')['status']=='processing'
    assert slots.acquire(blocking=False)
    slots.release()
