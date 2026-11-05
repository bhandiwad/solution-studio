"""Source-preserving builder baseline and bounded dependency expansion."""
from copy import deepcopy
from pathlib import Path
import fnmatch
import json
import uuid

BASELINE=json.loads(Path(__file__).with_name('data').joinpath('builder_baseline.json').read_text())
from .targets import forbidden_product
TEMPLATES={r['sku']:r for r in BASELINE['sku_catalog_template'] if not forbidden_product(r)}


def imported_rules():
    scopes={'backup':'backup','disaster_recovery':'dr','database':'database','managed_services':'managed','oracle':'oracle','sap':'sap','openshift':'openshift','openshift_virtualization':'openshift_virtualization','licensing_vmware':'vmware','messaging_cache':'messaging','analytics_ai':'analytics','licensing_os_db':'licenses'}
    result=[]
    for r in BASELINE['rules']:
        kind={'BKP-004':'retained_backup','GOV-008':'priced'}.get(r['id'],'evidence')
        result.append({'id':r['id'],'name':r['name'],'category':r['category'],'scope':scopes.get(r['category'],'all'),'kind':kind,'field':'','threshold':0,'sku':'','severity':{'block':'blocking','warn':'warning','info':'info'}[r['severity']],'enabled':True,'question':' '.join(r['ask_if_missing']) or 'Confirm applicability and provide evidence for '+r['id']+'.','rationale':r['then'],'source':'ntt_builder_rules.json · 2026-10-03 · '+r['id'],'basis':r['source_type'],'definition':deepcopy(r),'owner':'','review_due':'','review_note':'','parameter_values':{p['key']:deepcopy(p['value']) for p in BASELINE['parameters'] if p['key'] in r['params']}})
    return result


def source_nodes(solution,zone='Primary'):
    from .catalog import PRICEBOOK, ACTIVE_BY_ID
    return {code:n['id'] for n in solution['nodes'] if n['zone']==zone
            for code in [n.get('template_sku') or (ACTIVE_BY_ID.get(n['sku'],{}).get('sku') if solution.get('pricebook')==PRICEBOOK else None)] if code}


def dependency_plan(solution,root,zone='Primary'):
    if root not in TEMPLATES:raise ValueError('Choose a supplied SKU template.')
    existing=source_nodes(solution,zone)
    items=[];connections=[];open_items=[];seen=set()
    def visit(code,parent=None):
        if parent:connections.append({'source':parent,'target':code})
        if code in seen:return
        seen.add(code)
        t=TEMPLATES[code]
        items.append({**deepcopy(t),'existing_node':existing.get(code),'placeholder':bool('<' in code or '*' in code)})
        for requirement in t['requires']:
            if 'NTT-VMW-' in requirement:
                requirement='NTT-OVE-SUB-BM|NTT-OCP-SUB-BM-SOCKETPAIR'
            options=requirement.split('|')
            if any(any(fnmatch.fnmatchcase(bundled,opt) for opt in options) for bundled in t['includes']):continue
            matched=next((s for s in sorted(set(existing)|seen) if any(fnmatch.fnmatchcase(s,opt) for opt in options)),None)
            if matched:
                connections.append({'source':code,'target':matched});continue
            if len(options)==1 and requirement in TEMPLATES:visit(requirement,code)
            else:
                candidates=[s for s in TEMPLATES if any(fnmatch.fnmatchcase(s,opt) for opt in options)]
                open_items.append({'parent':code,'requirement':requirement,'candidates':candidates})
    visit(root)
    return {'root':root,'items':items,'connections':connections,'open_items':open_items}


def add_template(solution,root):
    from .domain import validate
    s=deepcopy(solution);plan=dependency_plan(s,root);ids=source_nodes(s)
    for item in plan['items']:
        code=item['sku']
        if code in ids:continue
        ident=uuid.uuid4().hex;ids[code]=ident
        s['nodes'].append({'id':ident,'sku':'custom','template_sku':code,'label':item['name'][:120],'quantity':1,'zone':'Primary','placement':'dedicated' if s['mode']=='dedicated' else 'shared','position':{'x':40+(len(s['nodes'])%3)*270,'y':700+(len(s['nodes'])//3)*200},'note':'SKU template '+code+'. Unpriced; quantity is provisional. Confirm purchasable configuration, quantity, region and commercial mapping.'})
    for e in plan['connections']:
        if e['source'] not in ids or e['target'] not in ids or ids[e['source']]==ids[e['target']]:continue
        a,b=ids[e['source']],ids[e['target']]
        if not any(x['source']==a and x['target']==b for x in s['edges']):s['edges'].append({'id':uuid.uuid4().hex,'source':a,'target':b,'label':'Required dependency'})
    s['evidence']={}
    return validate(s)
