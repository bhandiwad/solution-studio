"""Identify the source journey without changing target capacity or source evidence."""
import re
from copy import deepcopy


def vmware_request(text):
    for sentence in re.split(r'[.!?\n]', text or ''):
        if not re.search(r'\b(?:vmware|vsphere|vcenter)\b', sentence, re.I):
            continue
        if not re.search(r'\b(?:migrat\w*|mov(?:e|ing)|transition\w*|exit\w*|switch\w*)\b', sentence, re.I):
            continue
        if re.search(r"\b(?:not|never|no|don't|do not)\b.{0,35}\b(?:migrat\w*|mov(?:e|ing)|switch\w*)", sentence, re.I):
            continue
        if re.search(r'\b(?:to|onto)\s+(?:the\s+)?(?:vmware|vsphere|vcenter)\b', sentence, re.I):
            continue
        if re.search(r'\b(?:not|without)\s+(?:from\s+)?(?:vmware|vsphere|vcenter)\b', sentence, re.I):
            continue
        return True
    return False


def context(solution, text=None):
    saved = solution.get('migration', {})
    if saved.get('intent') == 'migration':
        return deepcopy(saved)
    if not vmware_request(text or '') and not vmware_request(solution.get('brief', '')):
        return None
    from .design_contract import dr_requested
    platform = solution.get('platform', 'openshift_virtualization')
    target = platform if platform in ('aws', 'azure', 'gcp') else ('ntt_dpc' if solution['mode'] == 'dedicated' else 'ntt_shared')
    return {**deepcopy(saved), 'version': 1, 'intent': 'migration', 'source_type': 'vmware',
            'settings': {'target': target, 'dr_scope': 'all' if dr_requested(solution) else 'none',
                         **saved.get('settings', {})}}


def apply(solution, text=None):
    journey = context(solution, text)
    if journey:
        solution['migration'] = journey
    return solution
