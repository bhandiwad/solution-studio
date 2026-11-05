"""Typed execution settings. Imported prose parameters remain reference metadata."""
from copy import deepcopy
import math


def _number(key, label, unit, default, minimum, maximum, *, integer=False, nullable=False):
    return {'key': key, 'label': label, 'unit': unit, 'type': 'integer' if integer else 'number',
            'default': default, 'minimum': minimum, 'maximum': maximum, 'nullable': nullable}


_FAILURES = _number('prod_host_failures_tolerated', 'Simultaneous unavailable workers per pool', 'hosts', 1, 0, 16, integer=True)
_SCHEMAS = {
    'CMP-005': [_FAILURES],
    'CMP-006': [_FAILURES],
    'CMP-010': [_FAILURES,
                _number('max_cpu_util_after_failure', 'Maximum surviving CPU utilization', '%', 80, 1, 100),
                _number('max_ram_util_after_failure', 'Maximum surviving memory utilization', '%', 90, 1, 100)],
    'BKP-004': [_number('daily_change_pct', 'Unmeasured daily change assumption', '%', 5, 0, 100),
                _number('reduction_ratio_default', 'Unmeasured reduction ratio', 'ratio', 1, 1, 1)],
    'DR-006': [_number('usable_link_fraction', 'Usable replication link fraction', 'fraction', .7, .01, 1)],
    'BKP-010': [_number('restore_throughput_tb_per_hour', 'Unmeasured restore throughput assumption', 'TB/hour', 1, .001, 100000)],
}


def schema(rule_id):
    """Only supported calculation inputs are editable; this is not an eval language."""
    from .rule_extensions import declarations
    return deepcopy(declarations()['PARAMETER_SCHEMAS'].get(rule_id, _SCHEMAS.get(rule_id, [])))


def validate(rule_id, values):
    fields = {item['key']: item for item in schema(rule_id)}
    if not isinstance(values, dict) or set(values) - fields.keys():
        raise ValueError('Unsupported execution parameter for ' + str(rule_id) + '.')
    result = {}
    for key, value in values.items():
        spec = fields[key]
        if value is None and spec['nullable']:
            result[key] = None
            continue
        if (type(value) not in (int, float) or not math.isfinite(value)
                or spec['type'] == 'integer' and type(value) is not int
                or not spec['minimum'] <= value <= spec['maximum']):
            raise ValueError(f"{key} must be a finite {spec['type']} between {spec['minimum']} and {spec['maximum']} {spec['unit']}.")
        result[key] = value
    return result


def defaults(rule_id):
    return {item['key']: item['default'] for item in schema(rule_id)}


def resolve(rule):
    return {**defaults(rule['id']), **validate(rule['id'], rule.get('execution_parameters', {}))}
