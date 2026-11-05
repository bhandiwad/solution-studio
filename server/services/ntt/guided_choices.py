"""Checkbox selections are bounded customer inputs, never commercial approvals."""
from copy import deepcopy

CHOICES = {
    'inventory_scope': ('keep_inventory', 'review_powered_off', 'review_sizing'),
    'storage': ('storage_inventory', 'storage_iops'),
    'backup': ('backup_all', 'backup_exceptions'),
    'backup_retention': ('retention_7', 'retention_30', 'retention_90'),
    'backup_resilience': ('backup_immutable', 'backup_restore'),
    'recovery': ('dr_all', 'dr_none'),
    'network': ('network_private', 'network_public'),
    'guest_licensing': ('review_guest_support',),
    'catalog': ('review_catalog',),
    'design_review': ('review_dependencies', 'review_operations', 'review_rollout', 'review_alternatives', 'review_commercials'),
}

DIRECT = {'backup_all', 'dr_all', 'dr_none', 'network_private', 'retention_7', 'retention_30', 'retention_90'}


def direct_response(solution, selections, query, revision):
    """Known scope selections need no generative interpretation or invented SKUs."""
    if not selections or not set(selections.values()) <= DIRECT:
        return None
    if solution.get('baseline') or solution.get('platform') in ('aws', 'azure', 'gcp'):
        return None
    proposed = proposal(solution, {'answers': {}, 'facts': {}, 'components': []}, selections)
    return {'message': 'Your choices are proposed. Apply them to continue; sizing and policy checks remain in the design review.',
            'query': query, 'proposal': proposed, 'solution_revision': revision, 'sources': [], 'provider': 'rules'}


def validate(raw):
    if not isinstance(raw, dict) or any(group not in CHOICES or choice not in CHOICES[group]
                                       for group, choice in raw.items()):
        raise ValueError('Choose a supported design option from each group.')
    return dict(raw)


def proposal(solution, proposed, selections):
    result = deepcopy(proposed)
    answers = result.setdefault('answers', {})
    facts = result.setdefault('facts', {})
    choices = set(validate(selections).values())
    if 'backup_all' in choices:
        answers['backup_scope'] = 'Protect all application workloads, persistent data and system configurations.'
    for days in (7, 30, 90):
        if f'retention_{days}' in choices:
            answers['retention'] = f'{days}-day backup retention.'
            facts['retention_days'] = days
    if 'dr_all' in choices:
        answers['dr_scope'] = 'All application workloads in DR, with standard network and security dependencies.'
        facts['dr_required'] = True
    if 'dr_none' in choices:
        answers['dr_scope'] = 'No DR requested.'
        facts['dr_required'] = False
    if 'network_private' in choices:
        answers['network'] = 'Private application access only; retain administrative access and required platform egress.'
        facts['internet_facing'] = False
    # A review request (including selected public apps) is not a scope confirmation.
    return result
