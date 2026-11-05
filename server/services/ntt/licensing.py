"""Physical-unit planning calculations; approved contract evidence remains mandatory."""
import math
from .hosts import host_profile


def _count(value, name, minimum=1):
    if type(value) is not int or value < minimum or value > 1000000:
        raise ValueError(name + ' must be a bounded whole number.')
    return value


def openshift(host_count, *, profile=None, edition=None, contract_confirmed=False):
    profile = profile or host_profile()
    _count(host_count, 'Host count')
    _count(profile['sockets'], 'Sockets')
    _count(profile['physical_cores'], 'Physical cores')
    if profile['sockets'] > 2 or profile['physical_cores'] > 64:
        return {'status': 'unknown', 'quantity': None, 'unit': 'socket-pair',
                'finding': 'This host exceeds the planning socket-pair profile. Product must confirm the entitlement metric.'}
    return {'status': 'satisfied' if edition and contract_confirmed else 'unknown',
            'quantity': host_count, 'unit': 'socket-pair', 'physical_cores': host_count * profile['physical_cores'],
            'sku': 'NTT-OCP-SUB-BM-SOCKETPAIR', 'edition': edition,
            'finding': 'One default dedicated worker is one socket-pair and 64 physical cores. NTT must confirm OpenShift edition and contract; threads do not multiply subscriptions.'}


def windows(host_count, *, profile=None, edition='datacenter', guest_count=None, contract_confirmed=False):
    profile = profile or host_profile()
    _count(host_count, 'Host count')
    if edition not in ('standard', 'datacenter'):
        raise ValueError('Choose Windows Standard or Datacenter.')
    if guest_count is not None:
        _count(guest_count, 'Windows guests', minimum=0)
    cores = max(16, profile['sockets'] * max(8, profile['cores_per_socket']))
    # Standard rights must cover every guest that could move to each surviving host.
    stacks = math.ceil(guest_count / 2) if edition == 'standard' and guest_count is not None else 1
    quantity = cores * host_count * max(1, stacks)
    confirmed = contract_confirmed and (edition != 'standard' or guest_count is not None)
    return {'status': 'satisfied' if confirmed else 'unknown', 'quantity': quantity, 'unit': 'physical core',
            'cores_per_host': cores, 'stacks_per_host': max(1, stacks),
            'sku': 'NTT-LIC-WIN-DC-CORE' if edition == 'datacenter' else 'NTT-LIC-WIN-STD-CORE',
            'finding': 'Planning coverage across the full eligible host pool. Confirm current edition, virtualization rights and commercial agreement.'}


def rhel(guest_count, *, contract_confirmed=False):
    _count(guest_count, 'RHEL guests', minimum=0)
    return {'status': 'satisfied' if contract_confirmed else 'unknown', 'quantity': guest_count,
            'unit': 'VM', 'sku': 'NTT-LIC-RHEL-VM',
            'finding': 'Per-VM planning metric; confirm guest support, entitlements and approved NTT offering.'}


def oracle(host_count, *, profile=None, core_factor=None, migration_domain_confirmed=False, contract_confirmed=False):
    profile = profile or host_profile()
    _count(host_count, 'Eligible migration-domain hosts')
    physical_cores = host_count * profile['physical_cores']
    if core_factor is not None and (type(core_factor) not in (int, float) or not math.isfinite(core_factor) or not 0 < core_factor <= 1):
        raise ValueError('Oracle core factor must be confirmed and between zero and one.')
    known = core_factor is not None and migration_domain_confirmed and contract_confirmed
    return {'status': 'satisfied' if known else 'unknown', 'eligible_physical_cores': physical_cores,
            'quantity': math.ceil(physical_cores * core_factor) if core_factor is not None else None,
            'unit': 'processor licence', 'core_factor': core_factor,
            'finding': 'OpenShift Virtualization: include every physical core in the permitted migration domain. Confirm Oracle edition, core factor, contract and domain ownership before pricing.'}


def dpc(worker_hosts, management_hosts, guest_vms, *, profile=None, contract_confirmed=False):
    """Commercial planning policy supplied by NTT; not a universal vendor rule."""
    from .hosts import dpc_host_profile
    profile = profile or dpc_host_profile()
    _count(worker_hosts, 'Worker hosts')
    _count(management_hosts, 'Management hosts')
    _count(guest_vms, 'Guest VMs', minimum=0)
    total = worker_hosts + management_hosts
    plans = {}
    for key, sku, quantity, annual, unit in (
        ('openshift', 'dpc-ove', total, 2500, 'physical node'),
        ('acm', 'dpc-acm', total, 1800, 'physical node'),
        ('portworx', 'dpc-portworx', total, 1700, 'physical node'),
        ('aap', 'dpc-aap', guest_vms, 200, 'guest VM'),
    ):
        plans[key] = {'status': 'satisfied' if contract_confirmed else 'unknown',
                      'sku': sku, 'quantity': quantity, 'unit': unit,
                      'annual_unit_price': annual, 'annual_total': annual * quantity,
                      'currency': 'USD', 'price_source': 'user_supplied_planning',
                      'physical_cores': total * profile['physical_cores'],
                      'edition': 'OpenShift Virtualization Engine' if key == 'openshift' else key.upper(),
                      'finding': ('NTT planning policy covers all worker and physical management hosts at each site. '
                                  'AAP covers guest VMs only, excluding physical hosts and logical control-plane/infra nodes. '
                                  'Product must confirm SKU units, hosted-service rights and contract before release.')}
    return plans
