"""Review preparation with explicit, revision-bound planning assumptions."""
import hashlib
import json
from .conversation import apply_proposal
from .domain import checks, price
from .catalog import items_for
from .rules import evaluate, blockers

COMPUTE={'vm-s','vm-m','vm-l','vm-xl','host','host-xl','gpu','gpu-cluster'}


def review_roles(solution,pricing,results,work):
    from .proposal_policy import active as planning_offer
    roles=['architect','product','delivery']
    if planning_offer(solution) or pricing['finance_required'] or any(r['kind']=='discount' and r['status']=='violated' for r in results):
        roles.append('finance')
    return list(dict.fromkeys(roles+[task['owner'] for task in work if task['blocking']]))


def prepare(solution,book,*,calculated_checks=None,calculated_rules=None,calculated_pricing=None):
    answers=solution['answers'];facts=solution.get('facts',{});skus={n['sku'] for n in solution['nodes']}
    proposal={'answers':{},'facts':{},'components':[]};assumptions=[]
    def answer(key,value,explanation):
        if not answers.get(key):
            proposal['answers'][key]='Confirmed planning assumption: '+value
            assumptions.append(explanation)
    if solution['brief'].strip():answer('workload',solution['brief'][:900],'Use the customer brief as the initial workload scope; the architect will validate sizing.')
    if not facts.get('management_model') and not answers.get('management'):
        tier='business-hours' if 'managed' in skus or 'managed-24' not in items_for(solution.get('pricebook')) else '24x7'
        managed_sku='managed-24' if tier=='24x7' else 'managed'
        proposal['facts'].update(management_model='managed',management_tier=tier)
        answer('management',tier+' managed OS for listed compute; application operations remain customer-owned.','Include '+tier+' managed OS for each compute instance. Database and firewall operations remain bundled with those services; application operations are excluded.')
        for zone in ('Primary','Recovery','Edge'):
            for placement in ('shared','dedicated'):
                group=[n for n in solution['nodes'] if n['zone']==zone and n.get('placement',solution['mode'])==placement]
                count=sum(n['quantity'] for n in group if n['sku'] in COMPUTE)
                if count and not any(n['sku'] in ('managed','managed-24') for n in group):
                    proposal['components'].append({'sku':managed_sku,'placement':placement,'quantity':count,'zone':zone,'reason':'Confirmed planning assumption: '+tier+' OS operations for listed compute.'})
    if skus & {'backup','dpc-rubrik'}:
        answer('backup_scope','All listed persistent volumes, database data and compute system/configuration; validate application consistency with delivery.','Include all listed persistent volumes, database data and compute system/configuration in backup scope.')
        days=facts.get('retention_days',30)
        answer('retention',f'Daily backup of the confirmed backup scope, retained for {days:g} days; application consistency and repository sizing require technical review.',f'Back up the confirmed scope daily, with {days:g}-day retention. This does not prove backup coverage or restore performance.')
        if not answers.get('retention') and 'retention_days' not in facts:proposal['facts']['retention_days']=30
        if 'dr' not in skus and not any(node.get('zone')=='Recovery' for node in solution['nodes']):
            answer('rpo','24 hours, subject to customer acceptance and backup policy validation.','Use a 24-hour data-loss objective for backup-only recovery; no DR service is implied.')
            if 'rto_minutes' not in facts:answer('rto','24 hours, subject to restore testing.','Use a 24-hour recovery-time objective for planning; measured restore throughput is still required.')
    from .targets import forbidden_product
    retired_target=solution.get('platform') in ('vmware','mixed') or any(forbidden_product(n) for n in solution['nodes'])
    if retired_target:
        # Preserve historical records for review without executing retired targets.
        proposal={'answers':{},'facts':{},'components':[]};assumptions=[]
    preview=apply_proposal(solution,proposal) if assumptions else solution
    # Reuse only this invocation's unchanged input. A proposed assumption changes
    # the design and must always receive its own full validation and price.
    preview_checks=calculated_checks if not assumptions and calculated_checks is not None else checks(preview)
    preview_rules=calculated_rules if not assumptions and calculated_rules is not None else evaluate(preview,book['rules'])
    before_price=calculated_pricing if calculated_pricing is not None else price(solution)
    after_price=price(preview) if assumptions else before_price
    pending_checks=[c for c in preview_checks if c['level']=='blocking']
    pending_rules=blockers(preview_rules)
    from .review_tasks import tasks,groups
    work=tasks(preview,preview_checks,preview_rules,{},book['version'])
    grouped=groups(work)
    roles=review_roles(preview,after_price,preview_rules,work)
    fingerprint=hashlib.sha256(json.dumps({'solution':solution,'proposal':proposal,'rule_version':book['version']},sort_keys=True).encode()).hexdigest()
    return {'token':fingerprint,'assumptions':assumptions,'proposal':proposal,'monthly_before':before_price['monthly'],'monthly_after':after_price['monthly'],'review_roles':roles,
            'groups':[{'id':g['id'],'title':g['title'],'owner':g['owner'],'check_count':len(g['items'])} for g in grouped],
            'checks':pending_checks,'rules':[{'id':r['id'],'name':r['name'],'finding':r['finding'],'status':r['status']} for r in pending_rules]}
