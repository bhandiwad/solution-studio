"""Conservative deterministic placement against a homogeneous physical host pool."""
import math
from .hosts import host_profile


def _number(value, label, minimum=0):
    if type(value) not in (int, float) or not math.isfinite(value) or value < minimum:
        raise ValueError(label + ' must be a finite nonnegative number.')
    return value


def assess(workloads, host_count, *, failed_hosts=1, cpu_ratio=1, memory_ratio=1,
           production=True, profile=None):
    """First-fit decreasing is conservative: a failure is not proof no packing exists."""
    profile = profile or host_profile()
    if type(host_count) is not int or not 1 <= host_count <= 10000:
        raise ValueError('Host count must be a positive whole number, at most 10000.')
    if type(failed_hosts) is not int or failed_hosts < 0:
        raise ValueError('Failed hosts must be a nonnegative whole number.')
    _number(cpu_ratio, 'CPU ratio', 1)
    _number(memory_ratio, 'Memory ratio', 1)
    if production and memory_ratio != 1:
        raise ValueError('Production memory overcommit is not permitted.')
    if not isinstance(workloads, list) or len(workloads) > 10000:
        raise ValueError('Provide at most 10000 workload records.')
    if 'allocatable_vcpu' in profile:
        if cpu_ratio != 1:
            raise ValueError('An explicit allocatable vCPU profile already includes overcommit and overhead.')
        capacity_cpu = _number(profile['allocatable_vcpu'], 'Allocatable vCPU', 1)
    else:
        capacity_cpu = _number(profile['physical_cores'], 'Physical cores', 1) * cpu_ratio
    capacity_ram = _number(profile['allocatable_memory_gib'], 'Allocatable RAM', 1) * memory_ratio
    units, unknown = [], []
    for index, item in enumerate(workloads):
        ident = str(item.get('id') or item.get('name') or f'workload-{index + 1}')
        count = item.get('quantity', 1)
        if type(count) is not int or not 1 <= count <= 10000 or len(units) + count > 10000:
            raise ValueError('Workload quantity must be a positive whole number; maximum 10000 instances.')
        cpu, ram = item.get('vcpu'), item.get('memory_gib', item.get('ram_gib'))
        if cpu is None or ram is None:
            unknown.append(ident)
            continue
        _number(cpu, 'Workload vCPU', 1)
        _number(ram, 'Workload memory', 0.001)
        units.extend({'id': ident, 'instance': n + 1, 'vcpu': cpu, 'memory_gib': ram}
                     for n in range(count))
    surviving = max(0, host_count - failed_hosts)
    bins = [{'host': index + 1, 'vcpu_used': 0, 'memory_gib_used': 0, 'workloads': []}
            for index in range(surviving)]
    rejected = []
    for item in sorted(units, key=lambda w: (-max(w['vcpu'] / capacity_cpu, w['memory_gib'] / capacity_ram), -w['memory_gib'], -w['vcpu'], w['id'], w['instance'])):
        target = next((host for host in bins if host['vcpu_used'] + item['vcpu'] <= capacity_cpu
                       and host['memory_gib_used'] + item['memory_gib'] <= capacity_ram), None)
        if target is None:
            rejected.append(item)
        else:
            target['vcpu_used'] += item['vcpu']
            target['memory_gib_used'] += item['memory_gib']
            target['workloads'].append({'id': item['id'], 'instance': item['instance']})
    status = 'unknown' if unknown else 'violated' if rejected or not surviving else 'satisfied'
    return {'status': status, 'algorithm': 'first_fit_decreasing_v1', 'host_profile': profile['id'],
            'host_count': host_count, 'failed_hosts': failed_hosts, 'surviving_hosts': surviving,
            'cpu_ratio': cpu_ratio, 'memory_ratio': memory_ratio, 'production': production,
            'cpu_capacity_basis': profile.get('cpu_capacity_basis', 'Physical cores multiplied by CPU ratio'),
            'physical_cores_per_host': profile['physical_cores'], 'vcpu_per_host': capacity_cpu,
            'allocatable_memory_gib_per_host': capacity_ram, 'placements': bins,
            'unplaced': rejected, 'missing_sizing': unknown, 'profile_status': profile.get('status', 'unknown'),
            'note': 'Capacity after host failure; a packing failure requires resizing or architect review. The host build remains an assumption.'}


def required_hosts(workloads, *, minimum=3, maximum=1000, **kwargs):
    """Small deterministic planner; unknown inputs remain unknown rather than zero."""
    if type(minimum) is not int or type(maximum) is not int or not 1 <= minimum <= maximum <= 1000:
        raise ValueError('Host planning limits must be whole numbers between 1 and 1000.')
    low, high = minimum, maximum
    first = assess(workloads, minimum, **kwargs)
    if first['status'] in ('satisfied', 'unknown'):
        return first
    limit = assess(workloads, maximum, **kwargs)
    if limit['status'] != 'satisfied':
        return limit
    # For identical hosts, first-fit decreasing succeeds monotonically as bins increase.
    while low < high:
        mid = (low + high) // 2
        if assess(workloads, mid, **kwargs)['status'] == 'satisfied':
            high = mid
        else:
            low = mid + 1
    return assess(workloads, low, **kwargs)
