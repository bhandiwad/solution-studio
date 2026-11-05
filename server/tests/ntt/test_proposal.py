"""Saved commercial arithmetic, contractual boundaries and portable proposal exports."""
from copy import deepcopy
from decimal import Decimal
import pytest
from services.ntt import proposal


def deal():
    catalog = [
        {'id': 'host', 'sku': 'NTT-HOST', 'category': 'Compute', 'family': 'compute_dedicated', 'unit': 'host / month', 'price': 416.666666, 'one_time': False, 'status': 'estimated', 'spec': '64 physical cores'},
        {'id': 'vm', 'sku': 'NTT-VM', 'category': 'Compute', 'family': 'compute_vm', 'unit': 'VM / month', 'price': 100, 'one_time': False, 'spec': '{"vcpu":2,"ram_gib":4}', 'cpu': 2, 'memory': 4},
        {'id': 'storage', 'sku': 'NTT-STORE', 'category': 'Storage', 'family': 'storage_array', 'unit': 'array / month', 'price': 1000, 'one_time': False},
        {'id': 'install', 'sku': 'NTT-INSTALL', 'category': 'Services', 'family': 'professional_service', 'unit': 'engagement', 'price': 2500, 'one_time': True},
    ]
    nodes = [{'id': 'h1', 'sku': 'host', 'label': 'Dedicated hosts', 'quantity': 2, 'zone': 'Primary'},
             {'id': 'v1', 'sku': 'vm', 'label': 'Application VMs', 'quantity': 42, 'zone': 'Primary'},
             {'id': 's1', 'sku': 'storage', 'label': 'Array', 'quantity': 1, 'zone': 'Primary'},
             {'id': 'i1', 'sku': 'install', 'label': 'Implementation', 'quantity': 1, 'zone': 'Primary'},
             {'id': 'u1', 'sku': 'custom', 'label': 'Dedicated firewall', 'quantity': 2, 'zone': 'Recovery', 'architecture_role': 'firewall'}]
    return {'id': 'proposal-deal-1', 'revision': 9, 'updated_at': '2026-10-16T09:00:00Z', 'customer': {'name': 'Acme Bank', 'industry': 'Banking'},
            'status': 'approved', 'design_state': 'review_pending', 'pending': ['product'], 'rule_version': 4, 'catalog': catalog,
            'solution': {'name': 'Bank platform', 'brief': 'Migrate the customer platform.', 'mode': 'dedicated', 'platform': 'openshift_virtualization', 'region': 'Mumbai', 'recovery_region': 'Bangalore',
                         'term': 36, 'discount': 5, 'nodes': nodes, 'edges': [{'id': 'e1', 'source': 'h1', 'target': 's1', 'kind': 'dependency', 'label': 'storage'}],
                         'management': {'nodes': {'v1': {'cost_treatment': 'included'}}}, 'answers': {'workload': '42 VMs'}, 'facts': {'availability_percent': 99.95, 'rpo_minutes': 15, 'rto_minutes': 60}},
            'pricing': {'currency': 'USD', 'complete': False, 'monthly': 1833.33, 'setup': 2500, 'contract': 68499.88, 'pricebook': 'NTT-DPC-TEST', 'lines': [
                {'node': 'h1', 'unit_price': 416.67, 'total': 833.33, 'one_time': False, 'estimated': True},
                {'node': 's1', 'unit_price': 1000, 'total': 1000, 'one_time': False},
                {'node': 'i1', 'unit_price': 2500, 'total': 2500, 'one_time': True}]}, 'checks': [{'key': 'capacity', 'message': 'Validate placement.', 'level': 'blocking'}], 'rule_results': [],
            'release_state': {'status': 'reconciled', 'quote_ready': True}}


def test_grouped_saved_line_totals_match_pricing_and_do_not_multiply_rounded_unit_prices():
    doc = proposal.build(deal())
    assert sum(Decimal(g['monthly']) for g in doc['bom']) == Decimal('1833.33')
    assert sum(Decimal(g['setup']) for g in doc['bom']) == Decimal('2500.00')
    compute = next(g for g in doc['bom'] if g['category'] == 'Compute')
    assert compute['monthly'] == '833.33'
    assert compute['included'] == 1
    assert compute['lines'][1]['total'] == '0.00'
    assert compute['lines'][1]['configuration'] == '2 vCPU · 4 GiB RAM'
    assert doc['commercials']['contract'] == '68499.88'


def test_unknown_firewall_keeps_security_category_and_unpriced_status():
    doc = proposal.build(deal())
    security = next(g for g in doc['bom'] if g['category'] == 'Security')
    assert security['unpriced'] == 1
    assert security['lines'][0]['total'] is None
    assert doc['commercials']['unpriced_lines'] == 1
    assert doc['commercials']['complete'] is False


def test_current_recovery_scope_and_recorded_reviewers_replace_stale_brief():
    data = deal()
    data['solution']['brief'] = 'No DR initially.'
    data['approvals'] = {'architect': {'status': 'approved', 'actor': 'architect-1',
        'assignment': {'name': 'Priya Sharma', 'user_id': 'architect-1'},
        'decided_at': '2026-10-17T02:00:00Z', 'solution_revision': 8}}
    doc = proposal.build(data)
    assert 'Recovery infrastructure is included in Bangalore' in doc['executive_summary']
    assert 'No DR initially' not in doc['executive_summary']
    assert doc['governance']['decisions'][0]['reviewer'] == 'Priya Sharma'
    assert doc['governance']['decisions'][0]['solution_revision'] == 8
    data['approvals']['architect']['actor'] = 'actual-reviewer-2'
    assert proposal.build(data)['governance']['decisions'][0]['reviewer'] == 'actual-reviewer-2'


def test_unknown_family_is_not_silently_classified_as_compute_or_priced():
    assert proposal.commercial_category({'family': 'new_product'}) == 'Other / Product Review'
    assert proposal.commercial_category({'family': 'storage_software', 'category': 'Storage'}) == 'Storage'
    assert proposal.commercial_category({'family': 'openshift_licence'}) == 'Platform & Licences'
    assert proposal.commercial_category({'family': 'managed_service'}) == 'Managed Services'


def test_proposal_remains_draft_even_after_a_separately_reconciled_release():
    data = deal(); before = deepcopy(data)
    doc = proposal.build(data)
    assert doc['artifact_type'] == 'draft_proposal'
    assert doc['is_quote'] is False
    assert doc['status'] == 'Discussion draft'
    assert doc['governance']['quote_ready'] is True
    assert data == before
    assert all(term['status'] == 'Confirmation required' for term in doc['terms'])


def test_sla_targets_come_from_customer_facts_not_advertised_ntt_product_slas():
    doc = proposal.build(deal())
    assert [row['target'] for row in doc['service_levels'][:3]] == ['99.95%', '15 minutes', '60 minutes']
    assert doc['service_levels'][-1]['target'] == 'To be agreed'
    missing = deal(); missing['solution']['facts'] = {}
    assert proposal.build(missing)['service_levels'][0]['target'] == 'To be confirmed'
    assert '99.99%' not in proposal.render_html(proposal.build(missing))


def test_html_escapes_customer_text_and_preserves_pricing_scope_and_recovery():
    data = deal(); data['solution']['name'] = '<script>alert("x")</script>'
    doc = proposal.build(data); html = proposal.render_html(doc)
    assert '<script>' not in html
    assert '&lt;script&gt;' in html
    assert 'Content-Security-Policy' in html
    assert 'Discussion draft' not in html or 'DISCUSSION DRAFT' in html
    assert 'Draft solution proposal for discussion' in html
    assert 'Bangalore' in html and 'Recovery' in html
    assert 'USD 833.33' in html and 'Included' in html and 'Unpriced' in html
    assert 'Pricebook: NTT-DPC-TEST' in html
    assert 'Service credits' in html and 'To be agreed' in html
    assert 'Architecture relationship schedule' in html
    assert '36-month priced value' in html
    priced = deepcopy(doc); priced['commercials']['complete'] = True
    assert '36-month value' in proposal.render_html(priced)


def test_optional_svg_has_no_external_renderer_dependency_and_rejects_active_content():
    doc = proposal.build(deal())
    assert 'data:image/svg+xml;base64,' in proposal.render_html(doc, architecture_svg='<svg xmlns="http://www.w3.org/2000/svg"><text>Architecture</text></svg>')
    for svg in ['<svg onload="alert(1)"/>', '<svg><script>alert(1)</script></svg>', '<svg><foreignObject/></svg>']:
        with pytest.raises(ValueError):
            proposal.render_html(doc, architecture_svg=svg)


def test_public_references_do_not_assert_uk_or_american_terms_as_india_commitments():
    doc = proposal.build(deal())
    assert any('Not an India contract' in row['scope'] for row in doc['references'])
    assert any('not automatically' in row['scope'] for row in doc['references'])
    assert any('governing MSA' in row['detail'] for row in doc['terms'])
    assert any('no limits are asserted' in row['detail'] for row in doc['terms'])


@pytest.mark.parametrize('mode,platform,environment,platform_name', [
    ('dedicated', 'openshift_virtualization', 'Dedicated environment', 'NTT Dedicated Private Cloud'),
    ('shared', 'aws', 'Shared environment', 'Amazon Web Services'),
    ('hybrid', 'azure', 'Hybrid environment', 'Microsoft Azure'),
    ('shared', 'gcp', 'Shared environment', 'Google Cloud'),
])
def test_export_formats_environment_platform_and_requirement_acronyms(mode, platform, environment, platform_name):
    data = deal(); data['solution'].update(mode=mode, platform=platform)
    data['solution']['answers'] = {'rpo': '15 minutes', 'rto': '1 hour', 'dr_scope': 'All workloads',
                                   'vm_sizing': '4 vCPU', 'db_replication': 'Synchronous', 'dns': 'Private'}
    doc = proposal.build(data); html = proposal.render_html(doc)
    assert '<td>' + environment + '</td>' in html
    assert '<td>' + platform_name + '</td>' in html
    assert [row['name'] for row in doc['requirements']] == ['RPO', 'RTO', 'DR scope', 'VM sizing', 'DB replication', 'DNS']
    assert 'openshift_virtualization' not in html
    assert '>Rpo<' not in html and '>Dr Scope<' not in html


def test_export_embeds_server_diagram_from_same_saved_revision(monkeypatch):
    from services.ntt import diagram_overview
    data = deal(); before = deepcopy(data); calls = []
    coverage = {'nodes': 5, 'edges': 3, 'groups': 4, 'relationships': 2, 'aggregated_edges': 2, 'internal_edges': 1,
                'displayed_relationships': 1, 'displayed_edges': 1, 'detail_edges': 1}
    def render(solution):
        calls.append(solution)
        return {'svg': '<svg xmlns="http://www.w3.org/2000/svg"><text>Saved graph</text></svg>', 'graph_sha256': 'saved-graph-digest', 'coverage': coverage}
    monkeypatch.setattr(diagram_overview, 'export', render)
    result = proposal.export_html(data)
    assert calls == [data['solution']]
    assert result['revision'] == 9 and result['is_quote'] is False
    assert result['architecture'] == {'status': 'rendered', 'view': 'grouped_overview', 'graph_sha256': 'saved-graph-digest', 'coverage': coverage}
    assert 'data:image/svg+xml;base64,' in result['html']
    assert 'Revision 9' in result['html'] and 'DISCUSSION DRAFT' in result['html']
    assert 'Grouped architecture overview: 5 graph nodes across 4 groups' in result['html']
    assert '1 displayed group links represent 1 saved relationships' in result['html']
    assert '1 additional relationships and 1 within-group relationships' in result['html']
    assert 'Appendix A, which includes all 3 saved relationships' in result['html']
    assert 'Architecture relationship schedule' in result['html'] and 'Dedicated hosts' in result['html']
    assert data == before


def test_export_labels_expected_diagram_failure_and_keeps_saved_schedule(monkeypatch):
    from services.ntt import diagram, diagram_overview
    def unavailable(solution):
        raise diagram.DiagramError('Architecture lint failed: <missing edge>.')
    monkeypatch.setattr(diagram_overview, 'export', unavailable)
    result = proposal.export_html(deal())
    assert result['architecture']['status'] == 'unavailable'
    assert 'Architecture diagram unavailable:' in result['html']
    assert '&lt;missing edge&gt;' in result['html']
    assert 'Architecture relationship schedule' in result['html'] and 'Dedicated hosts' in result['html']
    assert 'data:image/svg+xml;base64,' not in result['html']


def test_export_does_not_hide_unrelated_renderer_failures(monkeypatch):
    from services.ntt import diagram_overview
    def failed(solution):
        raise RuntimeError('Unexpected renderer failure')
    monkeypatch.setattr(diagram_overview, 'export', failed)
    with pytest.raises(RuntimeError, match='Unexpected renderer failure'):
        proposal.export_html(deal())
