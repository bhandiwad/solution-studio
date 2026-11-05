"""Portable PDF and Word proposals built solely from the authorized saved design."""
from io import BytesIO
from decimal import Decimal
from collections import OrderedDict
from html import escape
from pathlib import Path
import base64
import re
import xml.etree.ElementTree as ET
from . import proposal

BLUE = '0072BC'
NAVY = '12314A'
MIME = {'pdf':'application/pdf', 'docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}


def diagram_png(solution):
    from . import diagram_overview, diagram
    import cairosvg
    try:
        artifact = diagram_overview.export(solution)
        root = ET.fromstring(artifact['svg'])
        # D2 emits inline masks. CairoSVG paints those unless they are in defs.
        definitions = ET.Element('{http://www.w3.org/2000/svg}defs')
        for parent in list(root.iter()):
            for child in list(parent):
                if child.tag.rsplit('}', 1)[-1] in ('mask', 'marker'):
                    parent.remove(child)
                    definitions.append(child)
        root.insert(0, definitions)
        # All diagram labels are data. Never resolve an external image or stylesheet.
        for node in root.iter():
            if node.tag.rsplit('}',1)[-1] == 'text':
                node.set('style', re.sub(r'font-size:[^;]+', 'font-size:20px', node.get('style','')) + ';font-family:DejaVu Sans,sans-serif')
            for key,value in list(node.attrib.items()):
                if key.endswith('href') and not value.startswith(('#','data:image/')):
                    del node.attrib[key]
                elif 'url(' in value and re.search(r'url\([\s\"\']*(?!#)',value):
                    del node.attrib[key]
        image = cairosvg.svg2png(bytestring=ET.tostring(root),output_width=1500,background_color='white',unsafe=False)
        return image, f"Saved graph: {artifact['coverage']['nodes']} components, {artifact['coverage']['edges']} relationships."
    except (diagram.DiagramError, ValueError, ET.ParseError) as exc:
        return None, 'Architecture rendering unavailable. The component schedule below retains the saved scope.'


def sections(doc):
    """Shared content model keeps the PDF and editable Word schedules consistent."""
    c=doc['commercials'];env=doc['environment'];currency=c['currency']
    money=lambda value:'Unpriced' if value is None else currency+' '+f'{Decimal(str(value)):,.2f}'
    out=[]
    def add(title, paragraphs=(), headers=(), rows=(), page=False):
        out.append({'title':title,'paragraphs':list(paragraphs),'headers':list(headers),'rows':list(rows),'page':page})
    add('01  Executive summary',[doc['executive_summary']],['Environment','Target','Primary / recovery','Term'],[[proposal._display_label(env['mode']),proposal._display_label(env['platform']),env['primary_region']+' / '+(env.get('recovery_region') or 'No recovery site in current scope'),str(env['term_months'])+' months']])
    add('Requirements & design basis',[],['Requirement','Proposed scope'],[[r['name'],r['value']] for r in doc['requirements']])
    add('02  Solution architecture',[],page=True)

    add('03  Commercial proposal',[c['tax_note'],f"Pricebook: {c['pricebook']}. {c['unpriced_lines']} unpriced lines."],['Monthly recurring','Implementation','Contract value','Term'],[[money(c['monthly']),money(c['setup']),money(c['contract']),str(c['term_months'])+' months']],page=True)
    for group in doc['bom']:
        lines=[];included=OrderedDict()
        for row in group['lines']:
            if row['status'] != 'included':
                lines.append(row)
                continue
            key=(row['sku'],row['zone'])
            if key not in included:included[key]={**row,'name':'Included allocations · '+row['sku'],'quantity':0}
            included[key]['quantity']+=row['quantity']
        lines.extend(included.values())
        add(group['category'],[f"Monthly subtotal {money(group['monthly'])} · One-time subtotal {money(group['setup'])}"],['Offering / SKU','Qty','Unit price','Amount / basis'],[[r['name']+'\n'+r['sku']+' · '+r['zone'],str(r['quantity']), 'Included' if r['status']=='included' else money(r['unit_price']), 'Included' if r['status']=='included' else money(r['total'])+(' one-time' if r['one_time'] else ' / month')] for r in lines])
    add('04  Service levels',["Design targets become contractual commitments only in the approved service schedule."],['Measure','Target','Service boundary / validation'],[[r['measure'],r['target'],r['basis']] for r in doc['service_levels']],page=True)
    add('05  Managed services & responsibilities',[],['Activity','NTT responsibilities','Customer responsibilities'],[[r['activity'],r['ntt'],r['customer']] for r in doc['managed_services']['responsibilities']])
    add('06  Transition & acceptance',[],['Phase','Deliverable'],[[r['phase'],r['deliverable']] for r in doc['transition']],page=True)
    add('Planning assumptions',[a for a in doc['assumptions'] if not a.lower().startswith(('not requested:', 'not required:'))] or ['No additional assumptions recorded.'])
    add('Exclusions',doc['exclusions'])
    add('07  Commercial terms',[],['Subject','Proposed position / confirmation','Owner'],[[r['subject'],r['detail'],r['owner']] for r in doc['terms']],page=True)
    for group in doc.get('proposal_conditions',[]):
        add(group['title']+' · '+proposal._display_label(group['owner']),[],['Control','Acceptance condition'],[[r['id'],r['obligation']] for r in group['items']])
    add('Acceptance checkpoints',doc['acceptance'])
    add('Review & authorization',[],['State','Pending reviewers','Release'],[[proposal._display_label(doc['governance']['deal_status']),', '.join(doc['governance']['pending_reviews']) or 'See recorded review decisions',proposal._display_label(doc['governance']['release_status'])]])
    if doc['governance'].get('decisions'):
        add('Recorded stakeholder decisions', [], ['Role / reviewer', 'Decision', 'Decision time / scope revision'],
            [[r['role']+'\n'+r['reviewer'],r['status'],r['decided_at']+'\nScope revision '+str(r['solution_revision'] or 'Not recorded')]
             for r in doc['governance']['decisions']])
    if doc['governance']['findings']:
        add('Open material findings',[],['Finding','Action / owner'],[[r['name'],r['finding']+' · '+r['owner']] for r in doc['governance']['findings']])
    rfp=doc.get('rfp_response')
    if rfp:
        requirements=rfp['requirements'];open_rows=[r for r in requirements if r['status'] not in ('reviewed','risk_accepted')]
        priority=sorted(open_rows,key=lambda r:r['status']!='gap')[:30]
        add('08  RFP response schedule',[rfp['filename'],f"Source SHA-256: {rfp['sha256']}",f"{len(requirements)} source clauses; {len(open_rows)} open. Priority exceptions are listed below. The full source-linked response matrix is available as a separate CSV from RFP Analyst."],['Requirement','Position / owner','Source'],[[r['title'],proposal._display_label(r['status'])+' · '+proposal._display_label(r['owner']),r['location']] for r in priority],page=True)
    add('Appendix · Component schedule', ['Every saved component is retained below. Included allocations are covered by the priced platform capacity.'],page=True)
    for zone in doc['architecture']['zones']:
        add(zone['name']+' · '+(zone.get('region') or 'Location to be confirmed'),[],['Component','Quantity / scope'],[[n['name'],str(n.get('quantity',''))] for n in zone['components']])
    if doc.get('context_sources'):
        add('Source context',[],['Document','Scope','Version'],[[r['title'],r['scope'],str(r['version'])] for r in doc['context_sources']])
    add('Document basis',[doc['disclaimer'],'Prepared using NTT public service-description structure. Customer-specific MSA, service schedule and approved NTT proposal template take precedence.'],['Reference','Scope'],[[r['title']+'\n'+r['url'],r['scope']] for r in doc['references']])
    return out



def column_weights(headers):
    key=headers[0]
    if key=='Offering / SKU':return [.45,.10,.20,.25]
    if len(headers)==2:
        return {'Control':[.20,.80], 'Requirement':[.24,.76], 'Phase':[.24,.76],
                'Finding':[.30,.70], 'Reference':[.62,.38], 'Component':[.78,.22]}.get(key,[.30,.70])
    if len(headers)==3:return [.24,.48,.28]
    return [1/len(headers)]*len(headers)


def pdf(doc, content, png=None, diagram_note=''):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, LongTable, TableStyle, Image, KeepTogether, CondPageBreak
    from PIL import Image as PILImage
    font='Helvetica';bold='Helvetica-Bold'
    fonts=Path('/usr/share/fonts/truetype/dejavu')
    if (fonts/'DejaVuSans.ttf').exists():
        if 'StudioSans' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('StudioSans',str(fonts/'DejaVuSans.ttf')))
            pdfmetrics.registerFont(TTFont('StudioSansBold',str(fonts/'DejaVuSans-Bold.ttf')))
        font,bold='StudioSans','StudioSansBold'
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='BodyStudio',fontName=font,fontSize=9,leading=13,spaceAfter=8,textColor=colors.HexColor('#'+NAVY),splitLongWords=True))
    styles.add(ParagraphStyle(name='HeadingStudio',fontName=bold,fontSize=17,leading=22,spaceBefore=12,spaceAfter=12,textColor=colors.HexColor('#'+BLUE),keepWithNext=False))
    styles.add(ParagraphStyle(name='CellStudio',fontName=font,fontSize=8,leading=11,splitLongWords=True))
    styles.add(ParagraphStyle(name='HeaderStudio',fontName=bold,fontSize=8,leading=11,textColor=colors.white))
    styles.add(ParagraphStyle(name='CoverStudio',fontName=bold,fontSize=28,leading=34,textColor=colors.HexColor('#'+NAVY),spaceAfter=20))
    styles.add(ParagraphStyle(name='BrandStudio',fontName=bold,fontSize=30,leading=36,textColor=colors.HexColor('#'+BLUE),spaceAfter=18))
    def p(value,kind='BodyStudio'):return Paragraph(escape(str(value or '—')).replace('\n','<br/>'),styles[kind])
    stream=BytesIO();page_w,page_h=A4
    book=SimpleDocTemplate(stream,pagesize=A4,rightMargin=45,leftMargin=45,topMargin=52,bottomMargin=48,title=doc['title'],author='NTT DATA',allowSplitting=1)
    def footer(canvas,document):
        canvas.saveState();canvas.setFillColor(colors.HexColor('#'+BLUE));canvas.rect(0,page_h-9,page_w,9,fill=1,stroke=0)
        canvas.setFont(font,7);canvas.setFillColor(colors.HexColor('#'+NAVY));canvas.drawString(45,28,'Confidential · '+doc['reference']);canvas.drawRightString(page_w-45,28,str(document.page));canvas.restoreState()
    flow=[Spacer(1,55),p('NTT DATA','BrandStudio'),p('SOLUTION PROPOSAL'),Spacer(1,38),p(doc['title'],'CoverStudio'),p('Prepared for '+doc['customer']['name']),Spacer(1,26),p(doc['reference']+' · Revision '+str(doc['revision'])),p(str(doc.get('updated_at') or '')[:10]),p(doc['status']),Spacer(1,50),p(doc['disclaimer']),PageBreak()]
    for section in content:
        if section['page'] and not isinstance(flow[-1],PageBreak):flow.append(PageBreak())
        flow.append(CondPageBreak(115))
        flow.append(p(section['title'],'HeadingStudio'))
        if section['title']=='02  Solution architecture':
            if png:
                im=PILImage.open(BytesIO(png));width,height=im.size;scale=min((page_w-90)/width,540/height)
                flow.append(Image(BytesIO(png),width=width*scale,height=height*scale))
            flow.append(p(diagram_note))
        flow.extend(p(text) for text in section['paragraphs'])
        if section['headers'] and section['rows']:
            weights=column_weights(section['headers'])
            table=LongTable([[p(h,'HeaderStudio') for h in section['headers']]]+[[p(cell,'CellStudio') for cell in row] for row in section['rows']],colWidths=[(page_w-90)*v for v in weights],repeatRows=1,hAlign='LEFT')
            table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#'+BLUE)),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F1F6FA')]),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),('LINEBELOW',(0,0),(-1,0),.5,colors.HexColor('#'+BLUE))]))
            flow.extend([table,Spacer(1,12)])
    book.build(flow,onFirstPage=footer,onLaterPages=footer)
    return stream.getvalue()


def word(doc, content, png=None, diagram_note=''):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    document=Document();section=document.sections[0]
    section.page_width=Inches(8.27);section.page_height=Inches(11.69)
    section.top_margin=section.bottom_margin=Inches(.7);section.left_margin=section.right_margin=Inches(.65)
    normal=document.styles['Normal'];normal.font.name='Calibri';normal.font.size=Pt(10);normal.paragraph_format.space_after=Pt(7)
    for style in ('Title','Heading 1','Heading 2'):
        document.styles[style].font.color.rgb=RGBColor.from_string(BLUE)
    document.core_properties.title=doc['title'];document.core_properties.author='NTT DATA'
    section.header.paragraphs[0].text='NTT DATA  |  Solution proposal'
    foot=section.footer.paragraphs[0];foot.text='Confidential · '+doc['reference']+'  |  '
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');foot._p.append(field)
    document.add_paragraph('NTT DATA','Title');document.add_paragraph('SOLUTION PROPOSAL','Subtitle')
    document.add_paragraph('\n');document.add_heading(doc['title'],0);document.add_paragraph('Prepared for '+doc['customer']['name'])
    document.add_paragraph(doc['reference']+' · Revision '+str(doc['revision']));document.add_paragraph(str(doc.get('updated_at') or '')[:10]);document.add_paragraph(doc['status'])
    document.add_paragraph('\n');document.add_paragraph(doc['disclaimer']);document.add_page_break()
    for item in content:
        if item['page']:document.add_page_break()
        document.add_heading(item['title'],1)
        if item['title']=='02  Solution architecture':
            if png:document.add_picture(BytesIO(png),width=Inches(5.5))
            document.add_paragraph(diagram_note)
        for text in item['paragraphs']:document.add_paragraph(str(text))
        if item['headers'] and item['rows']:
            table=document.add_table(rows=1,cols=len(item['headers']));table.style='Light Shading Accent 1'
            weights=column_weights(item['headers'])
            table.autofit=False
            for column,weight in zip(table.columns,weights):column.width=Inches(6.97*weight)
            for cell,title,weight in zip(table.rows[0].cells,item['headers'],weights):
                cell.width=Inches(6.97*weight);cell.text=title
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),BLUE);cell._tc.get_or_add_tcPr().append(shade)
                for run in cell.paragraphs[0].runs:run.bold=True;run.font.color.rgb=RGBColor(255,255,255)
            header_repeat=OxmlElement('w:tblHeader');table.rows[0]._tr.get_or_add_trPr().append(header_repeat)
            for values in item['rows']:
                cells=table.add_row().cells
                for cell,value,weight in zip(cells,values,weights):
                    cell.width=Inches(6.97*weight);cell.text=str(value if value is not None else '—')
                    for paragraph in cell.paragraphs:
                        paragraph.paragraph_format.space_after=Pt(4)
                        for run in paragraph.runs:run.font.size=Pt(9)
                no_split=OxmlElement('w:cantSplit');table.rows[-1]._tr.get_or_add_trPr().append(no_split)
            document.add_paragraph()
    stream=BytesIO();document.save(stream);return stream.getvalue()


def export(deal, file_format):
    if file_format not in MIME:raise ValueError('Choose PDF or Word export.')
    doc=proposal.build(deal);content=sections(doc);png,note=diagram_png(deal['solution'])
    data=(pdf if file_format=='pdf' else word)(doc,content,png,note)
    return {'filename':doc['reference']+'.'+file_format,'mime_type':MIME[file_format],
            'content_base64':base64.b64encode(data).decode('ascii'),'revision':doc['revision'],'is_quote':False}
