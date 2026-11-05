"""Evidence binds to reviewed inputs, independently of a technical verdict."""
from copy import deepcopy
from datetime import date
import hashlib
import json

VERSION = 'ntt-rules-2.4'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def semantic_inputs(solution):
    value = deepcopy(solution)
    for key in ('name', 'evidence', 'assumptions', 'diagram_layout'):
        value.pop(key, None)
    for node in value.get('nodes', []):
        node.pop('position', None)
    value['nodes'] = sorted(value.get('nodes', []), key=lambda node: node['id'])
    value['edges'] = sorted(value.get('edges', []), key=lambda edge: edge['id'])
    management = value.get('management', {})
    # Reviewer identity is not an engineering input. The conclusions still are.
    for record in management.get('attestations', {}).values():
        for key in ('actor', 'role', 'revision', 'scope_fingerprint', 'status', 'at'):
            record.pop(key, None)
    value.get('migration', {}).pop('assessment', None)
    return value


def input_hash(solution, result=None):
    trace = (result or {}).get('trace', {})
    # A declared complete dependency trace permits selective invalidation.
    if trace.get('inputs_complete') is True:
        return digest({'inputs': trace.get('inputs'), 'parameters': trace.get('parameters'),
                       'entities': trace.get('entity_ids'),
                       'adapter': (result or {}).get('automation')})
    return digest(semantic_inputs(solution))


def binding(rule, solution, result=None, *, input_digest=None):
    from .rules import signature
    return {'version': VERSION, 'rule_signature': signature(rule),
            'input_hash': input_digest or input_hash(solution, result)}


def inspect(record, rule, solution, result=None, *, as_of=None, input_digest=None):
    if not record:
        return {'status': 'missing', 'reason': 'A scoped review or published reference is required.'}
    if not record.get('actor') or not record.get('role'):
        return {'status': 'stale', 'reason': 'Evidence has no authenticated reviewer.'}
    from .review_tasks import owner
    if record['role'] != owner(rule) or record.get('status') not in ('satisfied', 'violated'):
        return {'status': 'stale', 'reason': 'Evidence needs the assigned reviewer and an explicit conclusion.'}
    expected = binding(rule, solution, result,input_digest=input_digest)
    if record.get('binding') != expected:
        return {'status': 'stale', 'reason': 'The reviewed inputs, rule or evaluator have changed.'}
    today = as_of or date.today()
    try:
        expiry = date.fromisoformat(record['valid_until'])
    except (KeyError, TypeError, ValueError):
        return {'status': 'stale', 'reason': 'Evidence has no valid expiry date.'}
    if expiry < today:
        return {'status': 'expired', 'reason': 'The evidence review has expired.'}
    return {'status': 'current', 'reason': record.get('note', ''),
            'valid_until': expiry.isoformat()}
