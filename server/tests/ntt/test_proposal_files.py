from io import BytesIO
import base64
from docx import Document
from pypdf import PdfReader
import pytest
from services.ntt import proposal,proposal_files
from test_proposal import deal


def test_pdf_and_word_preserve_pricing_and_draft_boundary(monkeypatch):
    sample=deal()
    monkeypatch.setattr(proposal_files,'diagram_png',lambda _: (None,'Saved component schedule included.'))
    pdf=proposal_files.export(sample,'pdf');word=proposal_files.export(sample,'docx')
    assert pdf['is_quote'] is False and word['revision']==sample['revision']
    data=base64.b64decode(pdf['content_base64']);assert data.startswith(b'%PDF')
    reader=PdfReader(BytesIO(data));text='\n'.join(page.extract_text() for page in reader.pages)
    assert 'Managed services & responsibilities' in text and 'Commercial terms' in text
    assert 'NTT Dedicated Private Cloud' in ' '.join(text.split()) and 'not an issued quote' in text
    doc=Document(BytesIO(base64.b64decode(word['content_base64'])))
    content='\n'.join(p.text for p in doc.paragraphs)+'\n'+'\n'.join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    assert 'Dedicated hosts' in content and sample['customer']['name'] in content
    assert proposal.build(sample)['commercials']['monthly'] in content.replace(',','')


def test_export_format_is_bounded():
    with pytest.raises(ValueError):proposal_files.export(deal(),'exe')


def test_inline_d2_mask_does_not_hide_exported_architecture(monkeypatch):
    from services.ntt import diagram_overview
    from PIL import Image
    svg='''<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect width="100" height="100" fill="white"/><rect x="10" y="10" width="80" height="80" fill="#0072BC"/><mask id="m"><rect width="100" height="100" fill="white"/></mask></svg>'''
    monkeypatch.setattr(diagram_overview,'export',lambda _: {'svg':svg,'coverage':{'nodes':1,'edges':0}})
    png,_=proposal_files.diagram_png({})
    image=Image.open(BytesIO(png)).convert('RGB')
    assert image.getpixel((image.width//2,image.height//2))==(0,114,188)
