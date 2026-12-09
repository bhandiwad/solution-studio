"""Resolve imported guests or an explicit, homogeneous conversational estate.

Derived chat records are calculation inputs, never fabricated RVTools evidence.
Ambiguous, partial and mixed OS descriptions remain unknown.
"""
import re


OS_DECLARATION = re.compile(
    r"\b(\d+)\s+(RHEL\s+\d+(?:\.\d+)?|Windows\s+Server\s+\d{4}|"
    r"Ubuntu\s+\d+\.\d+(?:\s+LTS)?)\s+"
    r"(?:(?:application|app|production|web)\s+)?(?:VMs?|virtual machines?)\b", re.I)
NEGATED = re.compile(r"\b(?:no|not|without|exclude)(?:\s+(?:use|include|require|need))?\s*$", re.I)


def records(solution):
    imported = {record.get('node_id') or f'intake-{i+1}': record
                for i, record in enumerate(solution.get('workloads', []))}
    if imported or solution.get('intake'):
        return imported
    from .catalog import is_vm, items_for
    metadata = solution.get('management', {}).get('nodes', {})
    guests = [node for node in solution.get('nodes', [])
              if node.get('zone') == 'Primary' and is_vm(node.get('sku'))
              and not metadata.get(node['id'], {}).get('generated')]
    count = sum(node['quantity'] for node in guests)
    brief = solution.get('brief', '')
    matches = list(OS_DECLARATION.finditer(brief))
    if not count or not matches or any(NEGATED.search(brief[:match.start()]) for match in matches):
        return {}
    declarations = [match.groups() for match in matches]
    if any(int(quantity) != count for quantity, _ in declarations):
        return {}
    if len({os.lower() for _, os in declarations}) != 1:
        return {}
    families = (r'\bRHEL\b', r'\bWindows\b', r'\bUbuntu\b',
                r'\b(?:Debian|SUSE|CentOS|Rocky|AlmaLinux)\b')
    if sum(bool(re.search(pattern, brief, re.I)) for pattern in families) != 1:
        return {}
    catalog = items_for(solution.get('pricebook'))
    return {node['id']: {
        'id': node['id'], 'node_id': node['id'], 'name': node['label'],
        'guest_os': declarations[0][1], 'quantity': node['quantity'],
        'vcpu': catalog.get(node['sku'], {}).get('cpu'),
        'ram_gib': catalog.get(node['sku'], {}).get('memory'),
        'source': 'customer_brief',
    } for node in guests}
