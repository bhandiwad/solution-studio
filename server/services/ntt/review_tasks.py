"""Role-owned review work and explicit, version-bound business risk exceptions."""
from copy import deepcopy
from datetime import date
from .rules import signature,ENGINEERING

GUIDANCE={
 'sales':('Prepare the commercial request','Confirm customer requirements, request a discount, then submit the revision for review.'),
 'architect':('Approve the solution design','Resolve architecture decisions and confirm applicable technical evidence.'),
 'product':('Confirm product coverage','Map unpriced requests, confirm vendor/licensing coverage and resolve catalog exceptions. Return to Sales if an approved offering is unavailable.'),
 'delivery':('Confirm delivery readiness','Validate capacity, managed-service responsibilities, backup and recovery evidence.'),
 'finance':('Approve the requested price','Review the requested discount and every below-floor line. Approve the price or return it with a counterproposal.'),
 'business_head':('Decide the requested risk exceptions','Review the selected unresolved findings and business justification. Accept with conditions or return for correction.'),
 'customer':('Review the proposal','Review the scope, pricing and disclosed conditions with your account team.'),
}

def owner(rule):
    technical={'OCP-003':'architect','OCP-008':'architect','OCP-009':'architect','OCP-012':'delivery',
               'OCP-015':'delivery','OCV-002':'architect','OCV-003':'delivery','OCV-004':'architect','OCV-009':'delivery'}
    if rule['id'] in technical:return technical[rule['id']]
    text=(rule.get('category','')+' '+rule.get('scope','')).lower()
    if rule['kind']=='discount' or 'commercial' in text:return 'finance'
    if rule['kind'] in ('priced','requires_sku','units') or any(x in text for x in ('licens','oracle','vmware','openshift')):return 'product'
    if rule['kind'] in ENGINEERING|{'managed_coverage'} or any(x in text for x in ('managed','backup','recovery','protection')):return 'delivery'
    return 'architect'


def design_hash(solution):
    value=deepcopy(solution);value.pop('evidence',None)
    return signature(value)


def tasks(solution,checks,rules,approvals,version,*,stage='review'):
    result=[]
    for check in checks:
        if check['level']!='blocking':continue
        key=check['key']
        if key.startswith('rfp-'):
            result.append(dict(id='check:'+key,title=check['message'],finding=check['message'],owner=check['owner'],status='open',blocking=True,waivable=False,action='Review RFP clauses',target='rfp',reason='Open the linked RFP assessment. Attach evidence or customer amendments to the named clauses.',fingerprint=signature(check)))
            continue
        assigned='product' if key.startswith(('custom-','dependency-','catalog-','management-entitlement-')) else 'delivery' if key in ('dr-compute','gpu-benchmark','management-attestation-backup_support') else 'architect'
        if key.startswith(('management-attestation-','management-entitlement-')):
            result.append(dict(id='check:'+key,title=check['message'],finding=check['message'],owner=assigned,status='open',blocking=True,waivable=False,action='Record platform evidence',target='architecture',reason='Open Solution Architecture, expand Platform review and record the versioned evidence for this saved design.',fingerprint=signature(check)))
            continue
        result.append(dict(id='check:'+key,title=check['message'],finding=check['message'],owner=assigned,status='open',blocking=True,waivable=False,action='Map offering' if assigned=='product' else 'Resolve architecture',target='product' if assigned=='product' else 'architecture',reason='Required architecture or catalog correction. Business approval cannot supply missing capacity or a price.',fingerprint=signature(check)))
    for rule in rules:
        if rule.get('disposition'):continue
        if rule.get('gate_stage')=='release' and stage!='release':continue
        if rule.get('gate_status',rule['status']) not in ('unknown','violated') or rule['severity']!='blocking' and rule['kind']!='discount':continue
        assigned=owner(rule);policy=rule.get('definition') and (not rule.get('owner') or not rule.get('review_due') or rule['review_due']<date.today().isoformat() or rule['definition'].get('verify_before_production') and not rule.get('review_note'))
        missing=rule.get('missing',[])
        automated=rule.get('automation',{}).get('mode')=='deterministic'
        applicability_unknown=rule.get('applicability',{}).get('status')=='unknown'
        if automated and rule['status']=='violated':action='Correct the design';reason=rule['finding'];target='architecture'
        elif applicability_unknown:action='Confirm scope';reason=rule.get('applicability',{}).get('reason',rule['question']);target='inputs'
        elif rule.get('review_ready'):action='Review remaining evidence';reason='Calculations cannot be overridden. Confirm only the listed external obligations for this saved design.';target='evidence'
        elif missing and rule.get('automation',{}).get('mode') not in ('manual','reference','customer_confirmation','advisory'):action='Supply missing inputs';reason=rule['question'];target='inputs'
        elif policy:action='Review policy ownership / contract';reason='Maintain the shared policy once for the workspace; contract sign-off remains with its owner.';target='policy'
        elif rule['kind'] in ENGINEERING|{'evidence'}:action='Record evidence or applicability';reason='Record the checked source and conclusion. If the technology is outside this design, record Not applicable with a reason.';target='evidence'
        elif rule['kind']=='discount':action='Approve price or return';reason='Finance reviews the discount and floor-price impact below.';target='commercials'
        else:action='Correct the design';reason=rule['question'];target='architecture'
        if target=='evidence':action='Record scoped evidence';reason='The assigned reviewer records the source, conclusion and expiry for these design inputs.'
        waivable=rule['kind'] in ('required','evidence') and rule['id']!='F01' and not automated and not policy and not applicability_unknown
        result.append(dict(id='rule:'+rule['id'],rule_id=rule['id'],title=rule['name'],finding=rule['finding'],owner=assigned,status='open',blocking=rule['severity']=='blocking' and rule['kind']!='discount',waivable=waivable,action=action,target=target,reason=reason,missing=missing,fingerprint=signature({'rule':{k:v for k,v in rule.items() if k not in ('status','finding','missing','calculation','evidence','evaluation')},'status':rule['status'],'finding':rule['finding']})))
    exception=approvals.get('business_head',{})
    if exception.get('status')=='approved' and exception.get('design_hash')==design_hash(solution) and exception.get('rule_version')==version:
        accepted={item['id']:item['fingerprint'] for item in exception.get('items',[])}
        for task in result:
            if task['waivable'] and accepted.get(task['id'])==task['fingerprint']:task['status']='accepted_exception'
    return result


GROUPS={'GOV':'Scope and service ownership','CMP':'Compute and placement','OCP':'Platform and licensing',
        'OCV':'Platform and licensing','LIC':'Platform and licensing','ORA':'Platform and licensing',
        'STO':'Storage design','NET':'Network and security','SEC':'Network and security',
        'BKP':'Backup and recovery','DR':'Backup and recovery','MS':'Managed service scope',
        'COM':'Price and commercial terms','DB':'Application services','SAP':'Application services',
        'MSG':'Application services','ANL':'Application services'}


def groups(items):
    """One work card per decision area; every underlying finding remains visible."""
    result={}
    for item in items:
        if item['status']!='open':continue
        title='Shared policy maintenance' if item['target']=='policy' else GROUPS.get((item.get('rule_id') or '').split('-')[0],
              'Product coverage' if item['target']=='product' else 'Platform design')
        key=item['owner']+':'+title
        entry=result.setdefault(key,{'id':key,'title':title,'owner':item['owner'],'items':[],'blocking_count':0})
        entry['items'].append(item);entry['blocking_count']+=bool(item['blocking'])
    return list(result.values())


def packet(solution,checks,rules,approvals,version,role):
    items=tasks(solution,checks,rules,approvals,version)
    mine=[t for t in items if t['owner']==role]
    assigned=approvals.get(role)
    from .proposal_policy import condition_register
    conditions=condition_register(rules,checks)
    return dict(conditions=conditions,my_conditions=[c for c in conditions if c['owner']==role],title=GUIDANCE[role][0],instruction=GUIDANCE[role][1],assigned=bool(assigned),status=assigned['status'] if assigned else 'not_required',items=items,my_items=mine,groups=groups(items),my_groups=groups(mine),blocking_count=sum(t['blocking'] and t['status']=='open' for t in mine),can_approve=bool(assigned and assigned['status']=='pending' and not any(t['blocking'] and t['status']=='open' for t in mine)),exception=approvals.get('business_head'),roles=[dict(role=r,title=GUIDANCE[r][0],instruction=GUIDANCE[r][1],status=approvals.get(r,{}).get('status','not_required'),open_count=sum(t['owner']==r and t['blocking'] and t['status']=='open' for t in items)) for r in ('architect','product','delivery','finance','business_head')])
