"""Provision a local walkthrough team and refresh pending designs through normal services.

Run with the backend Python runtime. This does not create login accounts, record
review decisions, invent vendor evidence, release quotes or call external CPQ.
"""
import argparse
import json
import logging
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--user',required=True)
    parser.add_argument('--org',required=True)
    parser.add_argument('--backup',type=Path,required=True)
    args=parser.parse_args()
    logging.disable(logging.CRITICAL)
    from services.ntt import service,personas,design,tracking
    from services.platform import workspaces as w,versions
    before=service.snapshot(args.user,args.org,'sales')
    active=[service.detail(args.user,args.org,d['id'],'sales') for d in before['deals'] if d['status']=='in_review']
    with args.backup.open('x') as backup:
        json.dump({'rulebook':before['rulebook'],'deals':active},backup,default=str)
    configured=personas.provision(args.user,args.org)
    updated=[]
    for original in active:
        deal=service.detail(args.user,args.org,original['id'],'sales')
        compiled=design.compile_solution(deal['solution'])
        if compiled!=deal['solution']:
            deal=service.mutate(args.user,args.org,deal['id'],{'action':'save','role':'sales','revision':deal['revision'],
                    'solution':deal['solution'],'note':'Apply requested standard planning defaults and current platform dependencies; retain imported allocations.'})
        if deal['status']=='draft':
            deal=service.mutate(args.user,args.org,deal['id'],{'action':'submit','role':'sales','revision':deal['revision'],
                    'review_token':deal['review_plan']['token'],'confirm_defaults':True,
                    'note':'Standard assumptions authorized by the workspace owner; assign the revised proposal for individual review.'})
        else:
            with w.transaction(args.user,args.org) as (cur,manager):
                wid=service.workspace(cur,args.user,args.org,manager)
                current=service.load(cur,args.org,wid,deal['id'])
                approvals=tracking.assign_defaults(cur,args.org,wid,deal['id'],current['revision'],current['approvals'],args.user,'sales')
                if approvals!=current['approvals']:
                    cur.execute('UPDATE ntt_deals SET approvals=%s,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s',
                                (versions.canonical(approvals),args.org,wid,deal['id']))
            deal=service.detail(args.user,args.org,deal['id'],'sales')
        updated.append({'id':deal['id'],'name':deal['solution']['name'],'revision':deal['revision'],
                        'workloads':len(deal['solution'].get('workloads',[])),
                        'before_checks':len(original['review_work']['items']),
                        'remaining_checks':len(deal['review_work']['items']),
                        'decisions':[{k:g[k] for k in ('title','owner','blocking_count')} for g in deal['review_work']['groups']],
                        'owners':[{k:p[k] for k in ('role','name')} for p in deal['tracking']['pending']]})
    print(json.dumps({'configured':configured,'updated':updated},indent=2))


if __name__=='__main__':main()
