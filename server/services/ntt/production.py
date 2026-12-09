"""Server-owned production controls. Request bodies cannot select this policy."""
import os
from datetime import date


def enabled():
    value = os.environ.get('NTT_OPERATING_MODE', 'planning')
    if value not in ('planning', 'production'):
        raise ValueError('NTT_OPERATING_MODE must be planning or production.')
    return value == 'production'


def commercial_findings(solution, pricing, *, as_of=None):
    from .catalog import items_for
    from .management import included
    today = as_of or date.today()
    items = items_for(solution.get('pricebook'))
    findings = []
    for node in solution['nodes']:
        if included(solution, node['id']):
            continue
        item = items.get(node['sku'], {})
        reasons = []
        if item.get('price_status', item.get('status')) != 'approved':
            reasons.append('Approve the sell rate and floor')
        approval = item.get('commercial_approval', {})
        if not isinstance(approval, dict):
            approval = {}
        if not approval.get('actor') or not approval.get('reference'):
            reasons.append('Attach commercial approval evidence')
        try:
            if not date.fromisoformat(approval['valid_from']) <= today <= date.fromisoformat(approval['valid_until']):
                reasons.append('Renew the commercial approval')
        except (KeyError, TypeError, ValueError):
            reasons.append('Set commercial validity dates')
        if reasons:
            findings.append({'id': 'commercial:' + node['id'], 'layer': 'commercial',
                             'status': 'unknown', 'owner': 'product', 'severity': 'blocking',
                             'title': node.get('label') or item.get('name') or node['sku'], 'remedy': '; '.join(reasons),
                             'resource_id': node['id'], 'stage': 'release'})
    if not pricing['complete']:
        findings.append({'id': 'commercial:unpriced', 'layer': 'commercial', 'status': 'fail',
                         'owner': 'product', 'severity': 'blocking', 'title': 'Unpriced components',
                         'remedy': 'Map every billable component to an approved rate.', 'stage': 'release'})
    return findings


def assert_identity(assigned):
    if not enabled():
        return
    from services.platform import workspaces as w
    if assigned == 'demo-admin':
        raise w.Forbidden('Production access requires a provisioned individual role.')
    from flask import has_request_context, request
    if not has_request_context():
        # Trusted workers recheck the persisted actor and membership in the
        # platform transaction; HTTP callers must still supply verified SSO.
        return
    if not request.headers.get('X-NTT-Identity'):
        raise w.Forbidden('Sign in with the configured enterprise identity provider.')
