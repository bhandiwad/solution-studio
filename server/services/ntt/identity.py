"""OIDC identity intersection behind the existing workspace actor interface.

Auth.js verifies signature, issuer, audience, state and PKCE. Only the trusted
Next.js proxy supplies these claims, copied from its signed session; this module
never accepts a role from a browser payload or provisions a user.
"""
import base64
import hmac
import json
import os
import math
import time
from datetime import datetime

from services.platform import workspaces as w

WORKSPACE_ROLES = {'sales', 'architect', 'product', 'finance', 'delivery', 'business_head', 'customer'}


def resolve_verified_claims(claims, user, org, assigned, issuer, mappings, policy):
    if not isinstance(claims, dict) or claims.get('issuer') != issuer or not isinstance(claims.get('subject'), str) or not 1 <= len(claims['subject']) <= 255:
        raise w.Forbidden('Enterprise issuer or subject is invalid.')
    if not issuer or not issuer.startswith('https://'):
        raise w.Forbidden('Enterprise identity is not configured.')
    expiry = claims.get('expires_at')
    now = time.time()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= now or expiry > now + 3660:
        raise w.Forbidden('Enterprise identity token expired or is invalid. Sign in again.')
    mapping = mappings.get(issuer + '|' + claims['subject']) if isinstance(mappings, dict) else None
    if not isinstance(mapping, dict) or mapping.get('userId') != user or mapping.get('orgId') != org:
        raise w.Forbidden('Enterprise identity is not provisioned for this user and organization.')
    if not isinstance(policy, dict) or policy.get('issuer') != issuer or not isinstance(policy.get('version'), str) or not 1 <= len(policy['version']) <= 100 or not isinstance(policy.get('confirmed_by'), str) or not policy['confirmed_by'].strip():
        raise w.Forbidden('NTT must confirm the enterprise group-to-role policy before SSO access.')
    try:
        datetime.fromisoformat(policy['confirmed_at'].replace('Z', '+00:00'))
    except (KeyError, ValueError, TypeError, AttributeError):
        raise w.Forbidden('The enterprise group-to-role policy needs a confirmation date.') from None
    if claims.get('policy_version') != policy['version']:
        raise w.Forbidden('Enterprise access policy changed. Sign in again.')
    groups = claims.get('groups')
    if not isinstance(groups, list) or len(groups) > 200 or any(not isinstance(g, str) or not 1 <= len(g) <= 256 for g in groups):
        raise w.Forbidden('A bounded enterprise group claim is required.')
    if assigned not in WORKSPACE_ROLES:
        raise w.Forbidden('Walkthrough administrator accounts cannot use enterprise SSO.')
    rules = policy.get('groups', {})
    if not isinstance(rules, dict):
        raise w.Forbidden('The enterprise group-to-role policy is invalid.')
    allowed = set()
    for group in groups:
        entry = rules.get(group, {})
        roles = entry.get('workspace_roles', []) if isinstance(entry, dict) else []
        if not isinstance(roles, list) or any(not isinstance(role, str) or role not in WORKSPACE_ROLES for role in roles):
            raise w.Forbidden('The enterprise group-to-role policy contains an invalid workspace role.')
        allowed.update(roles)
    if assigned not in allowed:
        raise w.Forbidden('Enterprise groups do not permit the provisioned workspace role.')
    return {'user_id': user, 'org_id': org, 'role': assigned, 'issuer': issuer,
            'subject': claims['subject'], 'policy_version': policy['version']}


def enforce_request(user, org, assigned):
    from flask import has_request_context, request
    if not has_request_context():
        return  # Background work rechecks provisioned membership in w.transaction.
    encoded = request.headers.get('X-NTT-Identity')
    if not encoded:
        return  # Existing password authentication retains its provisioned actor.
    secret = os.getenv('INTERNAL_API_SECRET', '')
    if not secret or not hmac.compare_digest(secret, request.headers.get('X-Internal-Secret', '')):
        raise w.Forbidden('Enterprise claims require the authenticated application proxy.')
    if len(encoded) > 18000:
        raise w.Forbidden('Enterprise identity claim is too large.')
    try:
        claims = json.loads(base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True))
        mappings = json.loads(os.getenv('ENTERPRISE_OIDC_IDENTITIES', '{}'))
        policy = json.loads(os.getenv('ENTERPRISE_OIDC_GROUP_POLICY', '{}'))
    except (ValueError, UnicodeDecodeError):
        raise w.Forbidden('Enterprise identity configuration or claim is invalid.') from None
    return resolve_verified_claims(claims, user, org, assigned, os.getenv('ENTERPRISE_OIDC_ISSUER'), mappings, policy)
