"""Explicit, workspace-scoped provisioning for the durable operations process.

The account cannot log in interactively, has no organization administration grant,
and cannot select model profiles or run published agents as itself. Jobs continue
under their original actors. Run with the migration identity and a real workspace
administrator's user/org IDs; never run this during API startup.
"""
import argparse
import json
import uuid
from services.platform import workspaces as w,access_permissions,versions
from services.ntt import service


def provision(owner,org):
    with w.transaction(owner,org,manage=True) as (cur,manager):
        wid=service.workspace(cur,owner,org,manager)
        ident='svc:'+str(uuid.uuid5(uuid.NAMESPACE_URL,'ntt-operations:'+org+':'+wid))
        cur.execute("INSERT INTO users(id,org_id,email,name,password_hash,role) VALUES(%s,%s,%s,'Solution Studio Operations','!non-interactive!','unassigned') ON CONFLICT(id) DO NOTHING",(ident,org,ident[4:]+'@service.invalid'))
        cur.execute('SELECT org_id,password_hash FROM users WHERE id=%s',(ident,))
        if cur.fetchone()!=(org,'!non-interactive!'):
            raise w.Conflict('Worker identity is already bound to another account.')
        cur.execute("INSERT INTO platform_service_accounts(org_id,workspace_id,user_id,name,enabled,revision,profiles,release_ids,created_by) VALUES(%s,%s,%s,'Solution Studio Operations',true,1,'[]','[]',%s) ON CONFLICT DO NOTHING",(org,wid,ident,owner))
        cur.execute('SELECT enabled FROM platform_service_accounts WHERE org_id=%s AND workspace_id=%s AND user_id=%s',(org,wid,ident))
        if not cur.fetchone()[0]:raise w.Conflict('The worker identity was disabled. Review its access before re-enabling.')
        cur.execute('INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES(%s,%s,%s,true) ON CONFLICT DO NOTHING',(org,wid,ident))
        cur.execute("INSERT INTO ntt_worker_principals(org_id,workspace_id,user_id,created_by) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(org,wid,ident,owner))
        worker_changed=bool(cur.rowcount)
        cur.execute('SELECT enabled FROM ntt_worker_principals WHERE org_id=%s AND workspace_id=%s AND user_id=%s',(org,wid,ident))
        if not cur.fetchone()[0]:raise w.Conflict('The operations grant was disabled.')
        # Upgrade only this verified non-interactive account; preserve human members.
        cur.execute('DELETE FROM ntt_members WHERE org_id=%s AND workspace_id=%s AND user_id=%s',(org,wid,ident))
        worker_changed=worker_changed or bool(cur.rowcount)
        domain=access_permissions.application_domain(org,'ntt')
        cur.execute("INSERT INTO casbin_rule(ptype,v0,v1,v2) SELECT 'g',%s,'fabric_solution_operator',%s WHERE NOT EXISTS(SELECT 1 FROM casbin_rule WHERE ptype='g' AND v0=%s AND v1='fabric_solution_operator' AND v2=%s)",(ident,domain,ident,domain))
        changed=bool(cur.rowcount) or worker_changed
        if changed:
            cur.execute('UPDATE platform_workspaces SET revision=revision+1 WHERE org_id=%s AND id=%s RETURNING revision',(org,wid))
            revision=cur.fetchone()[0]
            w.event(cur,org,wid,revision,owner,'service_account.updated',{'id':ident,'purpose':'ntt_durable_operations','capability':'durable_operations','application':'ntt','non_interactive':True})
    from utils.auth.enforcer import increment_policy_version
    increment_policy_version()
    return {'user':ident,'org':org,'workspace_id':wid,'non_interactive':True}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--owner',required=True);parser.add_argument('--org',required=True)
    args=parser.parse_args();print(json.dumps(provision(args.owner,args.org)))
