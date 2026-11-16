"""Deployment contracts for current AgentFabric access and harness governance."""
import os
from uuid import uuid4
import pytest
from sqlalchemy import text
from services.ntt import ai, service
from services.platform import governance, versions, workspaces as w
from test_walkthrough_acceptance import isolated_workspace, ORG

pytestmark = pytest.mark.skipif(os.getenv('NTT_WALKTHROUGH_TEST') != '1', reason='Disposable database acceptance is opt-in')


def test_bootstrap_classifies_workspace_and_revoked_membership_blocks_reads(isolated_workspace):
    wid = isolated_workspace['workspace_id']
    deal = service.create('fixture-sales', ORG, {'request_id': str(uuid4()), 'role': 'sales', 'customer_id': 'acme', 'name': 'Access contract', 'mode': 'shared', 'brief': '10 VMs, backup, no DR'})
    with w.transaction('fixture-admin', ORG) as (cur, _):
        cur.execute('SELECT application,personal_building FROM platform_access_workspaces WHERE org_id=%s AND workspace_id=%s', (ORG, wid))
        assert cur.fetchone() == ('ntt', False)
        cur.execute('UPDATE platform_workspace_members SET enabled=false WHERE org_id=%s AND workspace_id=%s AND user_id=%s', (ORG, wid, 'fixture-sales'))
    with pytest.raises(w.NotFound):
        service.detail('fixture-sales', ORG, deal['id'], 'sales')
    assert service.detail('fixture-architect', ORG, deal['id'], 'architect')['id'] == deal['id']
    with w.transaction('fixture-admin', ORG) as (cur, _):
        cur.execute("UPDATE platform_access_workspaces SET application='itops' WHERE org_id=%s AND workspace_id=%s", (ORG, wid))
    with pytest.raises(w.NotFound):
        service.detail('fixture-architect', ORG, deal['id'], 'architect')


def test_organisation_ceiling_prevents_unmetered_ntt_model_call(isolated_workspace, monkeypatch):
    wid = isolated_workspace['workspace_id']
    async def unexpected(*args, **kwargs):
        pytest.fail('An organisation ceiling must stop the model before dispatch.')
    monkeypatch.setattr(ai.PlatformProvider, 'generate', unexpected)
    with w.transaction('fixture-admin', ORG) as (cur, _):
        policy = {**governance.DEFAULT, 'monthly_usd': '100'}
        cur.execute('INSERT INTO platform_governance_policies(org_id,revision,command_id,policy,actor,note) VALUES(%s,1,%s,%s,%s,%s)',
                    (ORG, str(uuid4()), versions.canonical(policy), 'fixture-admin', 'Fixture governance ceiling'))
    with ai.bound(ai.Scope('fixture-sales', ORG, wid, 'sales', 'fixture', 1)):
        with pytest.raises(w.Conflict, match='cannot enforce the current organisation policy'):
            ai.invoke('design', [('system', 'Propose a design.'), ('human', '10 VMs')])


def test_ntt_harness_role_can_read_but_cannot_edit_workspace_policy():
    from pandita_harness.agent.storage import check_role
    check_role(ai.engine())
    with ai.engine().connect() as conn:
        assert conn.execute(text('SELECT current_user')).scalar_one() == 'ntt_agent_runtime'
        assert conn.execute(text("SELECT has_table_privilege(current_user,'agent.workspace_policies','SELECT')")).scalar_one()
        for permission in ('INSERT', 'UPDATE', 'DELETE'):
            assert not conn.execute(text("SELECT has_table_privilege(current_user,'agent.workspace_policies',:permission)"), {'permission': permission}).scalar_one()
