"""Physical host planning profiles; none is an approved NTT commercial build."""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP

GENERIC_HOST = {
    'id': 'dedicated-2x32-1024', 'manufacturer': None, 'model': None,
    'processor': None, 'sockets': 2, 'cores_per_socket': 32,
    'threads_per_core': 2, 'physical_cores': 64, 'threads': 128,
    'socket_pairs': 1, 'installed_memory_gib': 1024,
    'memory_reserve_percent': 10, 'allocatable_memory_gib': 922,
    'disk_gib': None, 'nic_profile': None, 'status': 'assumed',
    'source': 'NTT vendor-neutral host planning assumptions, 2026-10-15',
    'assumption': ('Planning assumption: generic dedicated host, two 32-core processors, '
                   '64 physical cores, 128 threads and 1,024 GiB memory. '
                   '922 GiB allocatable after a 10% OpenShift reserve. NTT must confirm '
                   'vendor, model, processor, RAM, disks, NICs and commercial build; threads are not licence cores.'),
}
R760 = GENERIC_HOST  # Compatibility for callers using the original profile symbol.


def host_profile(reserve_percent=10):
    """Keep reserve arithmetic explicit and independent of thread count."""
    if type(reserve_percent) not in (int, float) or not 0 <= reserve_percent < 100:
        raise ValueError('OpenShift memory reserve must be between 0 and 100 percent.')
    result = deepcopy(GENERIC_HOST)
    result['memory_reserve_percent'] = reserve_percent
    result['allocatable_memory_gib'] = int((Decimal(1024) * (100 - Decimal(str(reserve_percent))) / 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    result['assumption'] = (f"Assumed generic dedicated host: 2 × 32 physical cores, 128 threads, "
                            f"1,024 GiB installed; {result['allocatable_memory_gib']:,} GiB allocatable "
                            f"after {reserve_percent:g}% OpenShift reserve. NTT must confirm vendor, model, processor, RAM, "
                            "disk, NICs and the commercial build. Licensing uses physical cores and socket-pairs.")
    return result


r760_profile = host_profile


def dpc_host_profile():
    """NTT supplied planning capacity is net of overhead, not a CPU entitlement."""
    result = {'id': 'ntt-dpc-2x32-1024-230', 'manufacturer': None, 'model': None, 'processor': None,
              'sockets': 2, 'cores_per_socket': 32, 'threads_per_core': 2, 'physical_cores': 64,
              'threads': 128, 'socket_pairs': 1, 'installed_memory_gib': 1024,
              'memory_reserve_percent': 10, 'allocatable_memory_gib': 922,
              'disk_gib': None, 'nic_profile': None, 'status': 'assumed'}
    result.update(allocatable_vcpu=230,
                  cpu_capacity_basis='NTT planning input, inclusive of platform overhead',
                  source='NTT DPC planning assumptions, 2026-10-15')
    result['assumption'] = ('Generic dedicated host planning assumption: 2 sockets × 32 physical cores, '
                             '1,024 GiB installed and 922 GiB allocatable memory after a 10% platform reserve. '
                             'Hardware vendor, model, processor, disk and NIC build are unspecified. '
                             'DPC planning capacity is 230 allocatable vCPU per host, '
                             'inclusive of platform overhead; no second CPU reserve is applied. '
                             'This is not measured performance or a vendor entitlement.')
    return result
