"""Explicit, code-reviewed rule packs. No dynamic plugins or executable prose."""
from functools import lru_cache
from importlib import import_module


@lru_cache(maxsize=1)
def declarations():
    result = {key: {} for key in ('REGISTRY', 'FACT_SCHEMA', 'PARAMETER_SCHEMAS', 'REQUIRED_FACTS', 'PARTIAL')}
    workload_fields = set()
    for name in ('rule_commercial', 'rule_infrastructure', 'rule_workloads', 'rule_controls'):
        module = import_module('.' + name, __package__)
        workload_fields.update(getattr(module, 'WORKLOAD_FIELDS', ()))
        for key, entries in result.items():
            for ident, value in getattr(module, key, {}).items():
                if ident in entries and entries[ident] != value:
                    raise RuntimeError('Conflicting rule declaration: ' + key + ':' + ident)
                entries[ident] = value
    result['WORKLOAD_FIELDS'] = frozenset(workload_fields)
    return result
