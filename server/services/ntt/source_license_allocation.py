"""Reconcile reported mixed bundle allocations without certifying physical cores."""
from collections import Counter, defaultdict
from decimal import Decimal
import re


def _identity(value):
    return value.strip().casefold() if isinstance(value, str) else ''


def _whole(value, minimum=0):
    if type(value) not in (int, float):
        return None
    number = Decimal(str(value))
    if not number.is_finite() or number < minimum or number != number.to_integral_value():
        return None
    return int(number)


def reconcile(source):
    """Require structured cluster, host and entitlement evidence; notes are not proof."""
    from .source_licensing import product_for

    rows, issues = [], []
    caveat = ('This reconciles source-reported allocations only. It does not confirm CPU-model or physical-core '
              'accuracy, purchased contract coverage, or source licence compliance.')

    def result(status):
        evidence = ('Structured cluster allocations reconcile to disjoint reported host membership and imported '
                    'bundle totals. ' if status == 'reported_disjoint' else
                    'Reported mixed-bundle allocation remains unresolved. ' if status == 'unresolved' else
                    'Mixed VVF/VCF allocation reconciliation is not applicable. ')
        return {'status': status, 'rows': rows, 'issues': list(dict.fromkeys(issues)), 'evidence': evidence + caveat}

    if not isinstance(source, dict):
        issues.append('A structured source estate is required.')
        return result('unresolved')
    inventory = source.get('license_inventory')
    licenses = inventory.get('licenses', []) if isinstance(inventory, dict) else []
    if not isinstance(licenses, list) or any(not isinstance(row, dict) for row in licenses):
        issues.append('A structured source licence inventory is required.')
        return result('unresolved')
    products = [product_for(row.get('name')) for row in licenses]
    bundles = set(products) & {'vvf', 'vcf'}
    if not bundles:
        return result('not_applicable')
    unsupported = set(products) - {'vvf', 'vcf', 'vcenter_standard', 'vsan'}
    if unsupported:
        issues.append('Every source licence must be a supported VVF/VCF bundle or its vCenter/vSAN component before allocation can resolve.')
        return result('unresolved')
    if len(bundles) < 2:
        return result('not_applicable')

    quantities = defaultdict(int)
    counts = Counter(products)
    if any(counts[product] > 1 for product in bundles):
        issues.append('Duplicate bundle product records require separate maintained-quantity evidence.')
    for license_row, product in zip(licenses, products):
        if product not in bundles:
            continue
        metric = re.sub(r'[^a-z]', '', str(license_row.get('metric') or '').lower())
        total, used = _whole(license_row.get('total'), 1), _whole(license_row.get('used'))
        if metric not in ('cpucore', 'core', 'cores', 'physicalcore'):
            issues.append(product.upper() + ' entitlement must use a physical-core metric.')
        if total is None or used is None or used > total:
            issues.append(product.upper() + ' needs positive whole total cores and whole used cores not exceeding total.')
        if total is not None:
            quantities[product] += total

    clusters, hosts, workloads = (source.get(key) for key in ('clusters', 'hosts', 'workloads'))
    if any(not isinstance(items, list) or not items or any(not isinstance(row, dict) for row in items)
           for items in (clusters, hosts, workloads)):
        issues.append('Complete cluster, host and workload inventories are required.')
        return result('unresolved')

    cluster_map, allocated = {}, defaultdict(int)
    cluster_ids = set()
    for cluster in clusters:
        name, site = cluster.get('name'), cluster.get('site')
        site_basis = 'vCluster'
        if not _identity(site) and _identity(name):
            members = [item for item in hosts + workloads if _identity(item.get('cluster_label')) == _identity(name)]
            sites = {_identity(item.get('site')) for item in members}
            # Some RVTools versions omit Datacenter in vCluster. Join only when
            # all reported members agree on one non-empty site; never guess.
            if len(sites) == 1 and '' not in sites:
                site = members[0]['site']
                site_basis = 'Joined from vHost and vInfo cluster membership'
        key = (_identity(site), _identity(name))
        ident = cluster.get('id')
        if not all(key):
            issues.append('Every cluster requires a site and a name.')
            continue
        if key in cluster_map or ident and ident in cluster_ids:
            issues.append('Cluster identities must be unique within their sites: ' + str(name) + '.')
            continue
        if ident:
            cluster_ids.add(ident)
        product, cores = cluster.get('license_product'), _whole(cluster.get('physical_cores'), 1)
        if product not in bundles:
            issues.append('Cluster ' + str(name) + ' needs an explicit normalized VVF/VCF product present in vLicense.')
        if cores is None:
            issues.append('Cluster ' + str(name) + ' needs a positive whole reported physical-core count.')
        if product in bundles and cores is not None:
            allocated[product] += cores
        cluster_map[key] = cluster
        rows.append({'cluster': name, 'site': site, 'site_basis': site_basis, 'product': product, 'physical_cores': cores,
                     'host_count': 0, 'source_row': cluster.get('source_row')})

    host_map, host_ids, cluster_hosts = {}, set(), defaultdict(list)
    for host in hosts:
        name, site = host.get('name'), host.get('site')
        key = (_identity(site), _identity(name))
        ident = host.get('id')
        if not all(key):
            issues.append('Every host requires a site and a name.')
            continue
        if key in host_map or ident and ident in host_ids:
            issues.append('Host identities must be disjoint across cluster memberships: ' + str(name) + '.')
            continue
        if ident:
            host_ids.add(ident)
        cluster_key = (key[0], _identity(host.get('cluster_label')))
        host_map[key] = cluster_key
        if cluster_key not in cluster_map:
            issues.append('Host ' + str(name) + ' has no unique matching source cluster in its site.')
            continue
        cores = _whole(host.get('physical_cores'), 1)
        if cores is None:
            issues.append('Host ' + str(name) + ' needs a positive whole reported physical-core count.')
        cluster_hosts[cluster_key].append(cores)

    for row in rows:
        key = (_identity(row['site']), _identity(row['cluster']))
        members = cluster_hosts.get(key, [])
        cluster = cluster_map[key]
        row['host_count'] = len(members)
        if not members or any(cores is None for cores in members) or sum(cores or 0 for cores in members) != row['physical_cores']:
            issues.append('Reported host-core sum does not reconcile to cluster ' + str(row['cluster']) + '.')
        if cluster.get('host_count') is not None and _whole(cluster['host_count'], 1) != len(members):
            issues.append('Reported host count does not reconcile to cluster ' + str(row['cluster']) + '.')

    for workload in workloads:
        cluster_key = (_identity(workload.get('site')), _identity(workload.get('cluster_label')))
        if cluster_key not in cluster_map:
            issues.append('Every workload must map to one known cluster in its site: ' + str(workload.get('name') or workload.get('id')) + '.')
        if workload.get('source_host_label'):
            host_key = (cluster_key[0], _identity(workload['source_host_label']))
            if host_key not in host_map or host_map[host_key] != cluster_key:
                issues.append('Workload host membership conflicts with its reported cluster: ' + str(workload.get('name') or workload.get('id')) + '.')

    for product in sorted(bundles):
        if allocated[product] != quantities[product]:
            issues.append(product.upper() + ' cluster allocation must exactly match reported total entitlement cores; unallocated spare capacity is not inferred.')
    return result('unresolved' if issues else 'reported_disjoint')
