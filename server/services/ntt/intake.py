"""Bounded RVTools intake: generic target workloads and a separate source baseline."""
from copy import deepcopy
from collections import Counter
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import re
import json
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

TARGETS = ("openshift_virtualization", "aws", "azure", "gcp")
MAX_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_BYTES = 80 * 1024 * 1024
MAX_ROWS = 10000
MAX_APPLY_WORKLOADS = 150
MAX_COLUMNS = 256
MAX_MEMBERS = 1000
# Numeric source units are explicit. RVTools Memory and Capacity MB are binary MiB.
COLUMNS = {
    "name": {"vm": 1, "name": 1, "vm name": 1},
    "vcpu": {"cpus": 1, "vcpu": 1, "vcpus": 1, "num cpu": 1},
    "ram_gib": {"memory": 1024, "memory mib": 1024, "memory mb": 1024,
                "ram gib": 1, "memory gib": 1},
    "disk_gib": {"disk gib": 1, "total disk capacity gib": 1,
                 "disk capacity mib": 1024, "total disk capacity mib": 1024},
    "guest_os": {"os according to the configuration file": 1, "guest os": 1,
                 "os according to the vmware tools": 1, "os": 1},
    "power_state": {"powerstate": 1, "power state": 1},
    "site": {"datacenter": 1, "site": 1},
    "cluster_label": {"cluster": 1, "cluster name": 1},
}
DISK_COLUMNS = {"name": COLUMNS["name"], "disk_gib": {
    "capacity mib": 1024, "capacity mb": 1024, "capacity gib": 1}}
METADATA_COLUMNS = {'environment_label': {'environment': 1, 'env': 1},
                    'source_folder': {'folder': 1}, 'annotation': {'annotation': 1}}
NETWORK_COLUMNS = {'name': COLUMNS['name'], 'site': COLUMNS['site'], 'cluster_label': COLUMNS['cluster_label'],
                   'network_name': {'network': 1, 'portgroup': 1, 'port group': 1},
                   'nic_label': {'nic label': 1, 'nic': 1}, 'connected': {'connected': 1},
                   'vlan_id': {'vlan id': 1, 'vlan': 1, 'vlan ids': 1}}
STORAGE_COLUMNS = {'name': {'name': 1, 'datastore': 1}, 'site': COLUMNS['site'],
                   'cluster_label': {'cluster name': 1, 'cluster': 1}, 'reported_vm_count': {'# vms': 1}}
for _field, _prefix in (('capacity_gib', 'capacity'), ('provisioned_gib', 'provisioned'),
                        ('used_gib', 'in use'), ('free_gib', 'free')):
    STORAGE_COLUMNS[_field] = {_prefix + ' mib': 1024, _prefix + ' mb': 1024, _prefix + ' gib': 1}
HOST_COLUMNS = {
    "name": {"host": 1, "name": 1}, "site": COLUMNS["site"],
    "cluster_label": COLUMNS["cluster_label"], "cpu_model": {"cpu model": 1},
    "sockets": {"# cpu": 1, "num cpu sockets": 1},
    "cores_per_socket": {"cores per cpu": 1, "cores per socket": 1},
    "physical_cores": {"# cores": 1, "num cores": 1},
    "threads": {"# threads": 1, "num threads": 1},
    "ram_gib": {"# memory": 1024, "memory mib": 1024, "memory gib": 1},
    "model": {"model": 1},
}
CLUSTER_COLUMNS = {
    "name": {"name": 1, "cluster": 1}, "site": COLUMNS["site"],
    "host_count": {"numhosts": 1, "num hosts": 1},
    "sockets": {"num cpu sockets": 1}, "physical_cores": {"num cores": 1},
    "threads": {"num threads": 1},
    "license_model": {"license model": 1},
}
NUMERIC_FIELDS = {"vcpu", "ram_gib", "disk_gib", "sockets", "cores_per_socket", "physical_cores", "threads", "host_count"}
NUMERIC_FIELDS.update({'capacity_gib', 'provisioned_gib', 'used_gib', 'free_gib', 'reported_vm_count'})
CAPACITY_FIELDS = {'ram_gib', 'disk_gib', 'capacity_gib', 'provisioned_gib', 'used_gib', 'free_gib'}


def normalize_target(value):
    target = str(value or "").strip().lower().replace(" ", "_")
    if target == "openshift":
        target = "openshift_virtualization"
    if target not in TARGETS:
        raise ValueError("Choose OpenShift Virtualization, AWS, Azure or GCP. Other target platforms are out of scope.")
    return target


def _header(value):
    return re.sub(r"[\s_]+", " ", str(value or "").strip().lower())


def _columns(row, allowed):
    selected, ignored, priorities = {}, [], {}
    for index, cell in enumerate(row):
        title = _header(cell.value)
        match = next(((field, units[title]) for field, units in allowed.items() if title in units), None)
        if match:
            field, divisor = match
            priority = list(allowed[field]).index(title)
            if field in selected:
                if field != "guest_os":
                    raise ValueError("The workbook has ambiguous columns for " + field + ". Keep one source column per field.")
                if priority >= priorities[field]:
                    continue
            selected[field] = (index, divisor)
            priorities[field] = priority
        elif title:
            ignored.append(str(cell.value)[:120])
    return selected, ignored


def _text(value):
    if value is None:
        return None
    text = str(value).strip()
    if len(text) > 250 or any(ord(c) < 32 for c in text):
        raise ValueError("Text must have at most 250 characters and no control characters.")
    return text or None


def _value(row, field, mapping, issues, row_num, sheet):
    entry = mapping.get(field)
    if entry is None:
        return None
    index, divisor = entry
    cell = row[index]
    if cell.data_type == "f":
        issues.append({"sheet": sheet, "row": row_num, "field": field,
                       "message": "Formula not evaluated. Replace with a literal value."})
        return None
    try:
        if field not in NUMERIC_FIELDS:
            return _text(cell.value)
        if cell.value is None or cell.value == "":
            return None
        if isinstance(cell.value, bool):
            raise ValueError("A numeric capacity is required.")
        number = Decimal(str(cell.value)) / divisor
        if not number.is_finite() or number < 0 or number > 10 ** 8:
            raise ValueError("Capacity must be finite, non-negative and within the supported range.")
        if field == "vcpu" and (number < 1 or number != number.to_integral_value()):
            raise ValueError("vCPU must be a positive whole number.")
        if field in NUMERIC_FIELDS - CAPACITY_FIELDS - {"vcpu", "reported_vm_count"} and (number < 1 or number != number.to_integral_value()):
            raise ValueError("Physical inventory counts must be positive whole numbers.")
        if field == 'reported_vm_count' and number != number.to_integral_value():
            raise ValueError('VM count must be whole.')
        if field == "ram_gib" and number <= 0:
            raise ValueError("RAM must be positive.")
        return int(number) if number == number.to_integral_value() else float(number)
    except (ValueError, InvalidOperation):
        issues.append({"sheet": sheet, "row": row_num, "field": field,
                       "message": "Invalid value; confirm the original workload data."})
        return None


def _archive(data):
    if not isinstance(data, bytes) or not data or len(data) > MAX_BYTES:
        raise ValueError("Upload a non-empty .xlsx workbook up to 10 MB.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > MAX_MEMBERS or sum(m.file_size for m in members) > MAX_EXPANDED_BYTES:
                raise ValueError("The expanded workbook exceeds the supported size.")
            for member in members:
                path = PurePosixPath(member.filename)
                if path.is_absolute() or ".." in path.parts or member.flag_bits & 1:
                    raise ValueError("Encrypted or malformed workbooks are not supported.")
                if "vbaproject" in member.filename.lower():
                    raise ValueError("Macro-enabled workbooks are not supported.")
                if member.filename.endswith((".xml", ".rels")):
                    with archive.open(member) as stream:
                        # The full archive is bounded; reject entity declarations before XML parsing.
                        content = stream.read()
                    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
                        raise ValueError("Workbook XML must not contain entity declarations.")
    except BadZipFile as exc:
        raise ValueError("This file is not a valid .xlsx workbook.") from exc


def _rows(sheet):
    if (sheet.max_row or 0) > MAX_ROWS + 1 or (sheet.max_column or 0) > MAX_COLUMNS:
        raise ValueError("Each inventory sheet supports at most 10,000 rows and 256 columns.")
    column_count = min(sheet.max_column or MAX_COLUMNS, MAX_COLUMNS)
    sheet.reset_dimensions()
    for number, row in enumerate(sheet.iter_rows(max_col=column_count), 1):
        if number > MAX_ROWS + 1:
            raise ValueError("Each inventory sheet supports at most 10,000 rows.")
        yield row


def estate_fingerprint(payload):
    """Fingerprint the complete baseline, excluding its own fingerprint."""
    source = {key: value for key, value in payload.items() if key != 'fingerprint'}
    return sha256(json.dumps(source, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def workload_summary(workloads):
    def group(items):
        result = {'workloads': len(items)}
        for field in ('vcpu', 'ram_gib', 'disk_gib'):
            known = [w[field] for w in items if w.get(field) is not None]
            result[field] = sum(known) if len(known) == len(items) else None
            result[field + '_known_subtotal'] = sum(known)
            result[field + '_missing'] = len(items) - len(known)
        return result
    return {**group(workloads), 'powered_on': group([w for w in workloads if str(w.get('power_state')).lower() == 'poweredon']),
            'powered_off': group([w for w in workloads if str(w.get('power_state')).lower() == 'poweredoff']),
            'power_state_unknown': sum(str(w.get('power_state')).lower() not in ('poweredon', 'poweredoff') for w in workloads),
            'sites': dict(sorted(Counter(w.get('site') or 'Unknown' for w in workloads).items())),
            'clusters': dict(sorted(Counter(w.get('cluster_label') or 'Unknown' for w in workloads).items())),
            'environments': dict(sorted(Counter(w.get('environment') or 'unknown' for w in workloads).items())),
            'networks': dict(sorted(Counter(n['name'] for w in workloads for n in w.get('networks', []) if n.get('name')).items()))}


def _environment(values):
    annotation = values.get('annotation') or ''
    token = re.search(r'(?:^|[|;,\s])env(?:ironment)?\s*[:=]\s*([^|;,]+)', annotation, re.I)
    candidates = [(values.get('environment_label'), 'explicit'),
                  (token.group(1).strip() if token else None, 'annotation'),
                  (values.get('source_folder'), 'folder'), (values.get('cluster_label'), 'cluster_label'),
                  (values.get('name'), 'name')]
    for label, source in candidates:
        if not label:
            continue
        normal = re.sub(r'[^a-z0-9]+', ' ', label.lower()).strip()
        words = normal.split()
        environment = ('template' if any(w in ('template', 'templates', 'tpl') for w in words) else
                       'nonproduction' if any(w in ('nonprod', 'nonproduction', 'dev', 'development', 'test', 'testing', 'uat', 'qa', 'staging') for w in words) or 'non prod' in normal else
                       'production' if any(w in ('prod', 'production', 'prd') for w in words) else None)
        if environment:
            return {'environment': environment, 'environment_label': label, 'environment_source': source,
                    'environment_status': 'reported' if source in ('explicit', 'annotation') else 'inferred',
                    'source_folder': values.get('source_folder')}
        if source == 'explicit':
            break
    return {'environment': 'unknown', 'environment_label': values.get('environment_label'),
            'environment_source': None, 'environment_status': 'unknown', 'source_folder': values.get('source_folder')}


def generic_metadata(row):
    """Validate source labels when an existing generic inventory becomes a manual baseline."""
    result = {key: _text(row.get(key)) for key in ('environment', 'environment_label', 'environment_source',
                                                'environment_status', 'source_folder') if key in row}
    if result.get('environment') not in (None, 'production', 'nonproduction', 'template', 'unknown'):
        raise ValueError('Unknown workload environment classification.')
    for field, keys in (('networks', ('name', 'nic_label', 'vlan_id', 'vlan_hint', 'vlan_source', 'vlan_status', 'source')),
                        ('storage', ('datastore_id', 'datastore_name', 'disk_label', 'source'))):
        values = row.get(field, [])
        if not isinstance(values, list) or len(values) > MAX_ROWS:
            raise ValueError('Source attachments must be a bounded list.')
        result[field] = []
        for value in values:
            if not isinstance(value, dict):
                raise ValueError('Source attachment must be an object.')
            item = {key: _text(value.get(key)) for key in keys}
            if field == 'networks':
                if value.get('connected') is not None and type(value['connected']) is not bool:
                    raise ValueError('Network connected state must be true, false or unknown.')
                item['connected'] = value.get('connected')
            elif value.get('allocated_gib') is not None:
                try:
                    capacity = Decimal(str(value['allocated_gib']))
                except InvalidOperation:
                    raise ValueError('Disk allocation must be numeric.') from None
                if isinstance(value['allocated_gib'], bool) or not capacity.is_finite() or not 0 <= capacity <= 10 ** 8:
                    raise ValueError('Disk allocation must be finite and non-negative.')
                item['allocated_gib'] = float(capacity)
            else:
                item['allocated_gib'] = None
            if value.get('source_row') is not None:
                if type(value['source_row']) is not int or not 1 <= value['source_row'] <= MAX_ROWS + 1:
                    raise ValueError('Invalid source row.')
                item['source_row'] = value['source_row']
            result[field].append(item)
    return result


def _match_workload(values, workloads):
    matches = workloads.get(values.get('name'), [])
    for field in ('site', 'cluster_label'):
        if values.get(field):
            matches = [w for w in matches if w.get(field) == values[field]]
    return matches[0] if len(matches) == 1 else None


def _network(values, source, row_number, issues):
    name, vlan = values.get('network_name'), values.get('vlan_id')
    hint = re.search(r'(?:^|\b)vlan[-_ ]?(\d{1,4})(?:\b|[-_])', name or '', re.I)
    hint = hint.group(1) if hint and int(hint.group(1)) <= 4095 else None
    if vlan and not re.fullmatch(r'\d{1,4}(?:\s*[-,]\s*\d{1,4})*', vlan):
        issues.append({'sheet': source, 'row': row_number, 'field': 'vlan_id', 'message': 'Unrecognized VLAN identifier; verify source configuration.'})
        vlan = None
    if vlan and any(int(n) > 4095 for n in re.findall(r'\d+', vlan)):
        vlan = None
        issues.append({'sheet': source, 'row': row_number, 'field': 'vlan_id', 'message': 'VLAN identifier is outside the supported range.'})
    if vlan and any(int(start) > int(end) for start, end in re.findall(r'(\d+)\s*-\s*(\d+)', vlan)):
        vlan = None
        issues.append({'sheet': source, 'row': row_number, 'field': 'vlan_id', 'message': 'VLAN range must be in ascending order.'})
    connected = values.get('connected')
    connected = {'true': True, 'false': False, 'yes': True, 'no': False, '1': True, '0': False}.get(str(connected).lower())
    return {'name': name, 'nic_label': values.get('nic_label'), 'connected': connected,
            'vlan_id': vlan or hint, 'vlan_hint': hint,
            'vlan_source': 'explicit_column' if vlan else 'network_name' if hint else None,
            'vlan_status': 'reported' if vlan else 'assumed' if hint else 'unknown',
            'source': source, 'source_row': row_number}


def _network_inventory(workbook, sheets, workloads, issues):
    if 'vnetwork' not in sheets:
        return
    rows = iter(_rows(workbook[sheets['vnetwork']]))
    mapping, _ = _columns(next(rows, ()), NETWORK_COLUMNS)
    indexed = {}
    for workload in workloads:
        indexed.setdefault(workload['name'], []).append(workload)
    attached = set()
    for number, row in enumerate(rows, 2):
        if all(cell.value is None for cell in row):
            continue
        values = {k: _value(row, k, mapping, issues, number, 'vNetwork') for k in NETWORK_COLUMNS}
        workload = _match_workload(values, indexed)
        if not workload:
            issues.append({'sheet': 'vNetwork', 'row': number, 'field': 'name', 'message': 'Network row cannot be matched to one workload by name, site and cluster.'})
            continue
        if workload['id'] not in attached:
            workload['networks'] = []
            attached.add(workload['id'])
        workload['networks'].append(_network(values, 'vNetwork', number, issues))


def _storage_inventory(workbook, sheets, source_hash, workloads, issues):
    datastores = []
    if 'vdatastore' in sheets:
        rows = iter(_rows(workbook[sheets['vdatastore']]))
        mapping, _ = _columns(next(rows, ()), STORAGE_COLUMNS)
        seen = set()
        for number, row in enumerate(rows, 2):
            if all(cell.value is None for cell in row):
                continue
            values = {k: _value(row, k, mapping, issues, number, 'vDatastore') for k in STORAGE_COLUMNS}
            key = (values['name'], values['site'])
            if not values['name'] or key in seen:
                issues.append({'sheet': 'vDatastore', 'row': number, 'field': 'name', 'message': 'Missing or duplicate datastore identity; not counted again.'})
                continue
            seen.add(key)
            values.update(id='datastore-' + sha256((source_hash + ':' + str(number)).encode()).hexdigest()[:16],
                          source_sheet='vDatastore', source_row=number)
            datastores.append(values)
    if 'vdisk' in sheets:
        indexed = {}
        for workload in workloads:
            indexed.setdefault(workload['name'], []).append(workload)
        rows = iter(_rows(workbook[sheets['vdisk']]))
        allowed = {**DISK_COLUMNS, 'site': COLUMNS['site'], 'cluster_label': COLUMNS['cluster_label'],
                   'disk_label': {'disk': 1}, 'path': {'path': 1}, 'datastore_name': {'datastore': 1, 'datastore name': 1}}
        mapping, _ = _columns(next(rows, ()), allowed)
        for number, row in enumerate(rows, 2):
            if all(cell.value is None for cell in row):
                continue
            values = {k: _value(row, k, mapping, issues, number, 'vDisk') for k in allowed}
            workload = _match_workload(values, indexed)
            if not workload:
                issues.append({'sheet': 'vDisk', 'row': number, 'field': 'name', 'message': 'Disk row cannot be matched to one workload by name, site and cluster.'})
                continue
            path_label = re.match(r'^\[([^\]]+)\]', values.get('path') or '')
            name = values['datastore_name'] or (path_label.group(1) if path_label else None)
            stores = [d for d in datastores if d['name'] == name and (not values['site'] or values['site'] == d['site'])]
            workload['storage'].append({'datastore_id': stores[0]['id'] if len(stores) == 1 else None,
                                        'datastore_name': name, 'disk_label': values['disk_label'],
                                        'allocated_gib': values['disk_gib'], 'source': 'vDisk', 'source_row': number})
    summary = {'datastores': len(datastores)}
    for field in ('capacity_gib', 'provisioned_gib', 'used_gib', 'free_gib'):
        known = [d[field] for d in datastores if d[field] is not None]
        summary[field] = sum(known) if datastores and len(known) == len(datastores) else None
        summary[field + '_known_subtotal'] = sum(known)
    return {'datastores': datastores, 'summary': summary,
            'basis': 'Source datastore inventory counted once; capacity, provisioned, used and workload disk allocations are distinct measures.'}


def _license_inventory(workbook, sheets, issues):
    # An exact allow-list deliberately excludes keys, features and infrastructure IDs.
    allowed = {'name': {'name': 1, 'product': 1}, 'metric': {'cost unit': 1, 'unit': 1},
               'total': {'total': 1}, 'used': {'used': 1}, 'expiry': {'expiration date': 1, 'expiry': 1},
               'notes': {'notes': 1}}
    entries = []
    if 'vlicense' in sheets:
        rows = iter(_rows(workbook[sheets['vlicense']]))
        mapping, _ = _columns(next(rows, ()), allowed)
        for number, row in enumerate(rows, 2):
            if all(cell.value is None for cell in row):
                continue
            values = {k: _value(row, k, mapping, issues, number, 'vLicense') for k in allowed}
            if not values['name']:
                continue
            # A copied key in an otherwise permitted text cell must not enter the baseline.
            values = {k: re.sub(r'\b(?:[A-Z0-9]{5}-){4}[A-Z0-9]{5}\b', '[licence key omitted]', v, flags=re.I)
                      if isinstance(v, str) else v for k, v in values.items()}
            values['capacity_status'] = {}
            for field in ('total', 'used'):
                raw = values[field]
                values[field + '_text'] = raw
                status = 'numeric'
                try:
                    if raw is None or raw.lower() in ('n/a', 'na', 'not applicable', 'unknown', '-'):
                        value, status = None, 'missing'
                    elif (values['metric'] or '').lower() == 'capacity' and re.fullmatch(
                            r'(?:\d+(?:\.\d+)?\s*(?:tib|gib|tb|gb)(?:\s*(?:per|/)\s*(?:core|cpu|socket))?|unlimited)', raw, re.I):
                        value, status = None, 'textual'
                    else:
                        value = Decimal(raw)
                    if value is not None and (not value.is_finite() or not 0 <= value <= 10 ** 8):
                        raise ValueError()
                    values[field] = float(value) if value is not None else None
                except (ValueError, InvalidOperation):
                    values[field] = None
                    status = 'invalid'
                    issues.append({'sheet': 'vLicense', 'row': number, 'field': field, 'message': 'Invalid licence capacity; confirm the source inventory.'})
                values['capacity_status'][field] = status
            values.update(source_sheet='vLicense', source_row=number)
            entries.append(values)
    products = set()
    for entry in entries:
        name = entry['name'].lower()
        if 'vsphere foundation' in name or re.search(r'\bvvf\b', name):
            products.add('vvf')
        if 'cloud foundation' in name or re.search(r'\bvcf\b', name):
            products.add('vcf')
    return {'licenses': entries, 'source_product': next(iter(products)) if len(products) == 1 else 'unknown',
            'detected_products': sorted(products),
            'composition': 'mixed' if len(products) > 1 else 'single' if products else 'unclassified',
            'summary': {'records': len(entries), 'product_names': [e['name'] for e in entries]},
            'notes': ['Source product labels and capacity do not establish current subscription rights, renewal prices or transferable entitlements.',
                      'Licence keys are excluded. Legacy vSphere/vCenter editions do not establish a VVF or VCF subscription.',
                      'Workbook notes and textual capacities are reported evidence, not verified contract terms. Bundled products may overlap and must not be added as unique physical coverage.']}


def _source_inventory(workbook, sheets, source_hash, workloads, host_labels, storage_inventory, license_inventory):
    inventories, issues = {}, []
    for key, allowed in (('vhost', HOST_COLUMNS), ('vcluster', CLUSTER_COLUMNS)):
        entries = []
        if key in sheets:
            sheet = workbook[sheets[key]]
            rows = iter(_rows(sheet))
            mapping, _ = _columns(next(rows, ()), allowed)
            for row_number, row in enumerate(rows, 2):
                if all(cell.value is None for cell in row):
                    continue
                values = {field: _value(row, field, mapping, issues, row_number, sheets[key]) for field in allowed}
                if not values['name']:
                    issues.append({'sheet': sheets[key], 'row': row_number, 'field': 'name', 'message': 'Source inventory row has no valid name.'})
                    continue
                if key == 'vcluster':
                    label = values['license_model']
                    if label:
                        label = re.sub(r'\b(?:[A-Z0-9]{5}-){4}[A-Z0-9]{5}\b', '[licence key omitted]', label, flags=re.I)
                    values['license_model'] = label
                    values['license_product'] = {
                        'vvf': 'vvf', 'vsphere foundation': 'vvf', 'vmware vsphere foundation': 'vvf',
                        'vcf': 'vcf', 'cloud foundation': 'vcf', 'vmware cloud foundation': 'vcf',
                    }.get((label or '').strip().lower(), 'unknown')
                values.update(id=key + '-' + sha256((source_hash + ':' + str(row_number)).encode()).hexdigest()[:16],
                              source_row=row_number, source_sheet=sheets[key])
                entries.append(values)
        inventories[key] = entries
    generic = [{k: deepcopy(v) for k, v in w.items() if k != 'target'} for w in workloads]
    for workload in generic:
        workload['source_host_label'] = host_labels.get(workload['id'])
    payload = {'schema_version': 'source-estate-v1', 'source_type': 'vmware', 'input_format': 'rvtools',
               'source_sha256': source_hash, 'workloads': generic, 'hosts': inventories['vhost'],
               'clusters': inventories['vcluster'], 'summary': workload_summary(generic), 'issues': issues,
               'storage_inventory': deepcopy(storage_inventory), 'license_inventory': deepcopy(license_inventory)}
    payload['fingerprint'] = estate_fingerprint(payload)
    return payload


def parse_rvtools(data, target, filename="inventory.xlsx"):
    target = normalize_target(target)
    if not str(filename).lower().endswith(".xlsx"):
        raise ValueError("Only .xlsx RVTools workbooks are supported.")
    _archive(data)
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    except Exception as exc:
        raise ValueError("The workbook could not be read. Export a fresh RVTools .xlsx file.") from exc
    try:
        sheets = {name.lower(): name for name in workbook.sheetnames}
        if "vinfo" not in sheets:
            raise ValueError("The RVTools workbook must contain a vInfo sheet.")
        sheet = workbook[sheets["vinfo"]]
        rows = iter(_rows(sheet))
        mapping, dropped = _columns(next(rows, ()), COLUMNS)
        if "name" not in mapping:
            raise ValueError("vInfo needs a VM or Name column.")
        issues, workloads, host_labels = [], [], {}
        # Host membership belongs to the immutable baseline, never the target graph.
        header = next(workbook[sheets['vinfo']].iter_rows(max_row=1), ())
        source_mapping, _ = _columns(header, {'source_host_label': {'host': 1}})
        metadata_mapping, _ = _columns(header, METADATA_COLUMNS)
        network_mapping = {f'network_{m.group(1)}': (index, 1) for index, cell in enumerate(header)
                           if (m := re.fullmatch(r'network\s*#?\s*(\d+)', _header(cell.value)))}
        retained_metadata = {index for index, _ in metadata_mapping.values()} | {index for index, _ in network_mapping.values()}
        dropped = [title for title in dropped if title not in {str(header[index].value)[:120] for index in retained_metadata}]
        source_hash = sha256(data).hexdigest()
        for row_num, row in enumerate(rows, 2):
            if all(cell.value is None for cell in row):
                continue
            values = {field: _value(row, field, mapping, issues, row_num, "vInfo") for field in COLUMNS}
            if not values["name"]:
                issues.append({"sheet": "vInfo", "row": row_num, "field": "name", "message": "Row skipped: workload name is missing or invalid."})
                continue
            values.update(id="workload-" + sha256((source_hash + ":" + str(row_num)).encode()).hexdigest()[:16],
                          target=target, source_row=row_num)
            metadata = {k: _value(row, k, metadata_mapping, issues, row_num, 'vInfo') for k in METADATA_COLUMNS}
            values.update(_environment({**values, **metadata}), networks=[], storage=[])
            for field in network_mapping:
                network = _value(row, field, network_mapping, issues, row_num, 'vInfo')
                if network:
                    values['networks'].append(_network({'network_name': network, 'nic_label': 'Network adapter ' + field.split('_')[1]}, 'vInfo', row_num, issues))
            host_labels[values['id']] = _value(row, 'source_host_label', source_mapping, issues, row_num, 'vInfo')
            workloads.append(values)
        counts = Counter(w["name"] for w in workloads)
        disks = {}
        if "vdisk" in sheets and "disk_gib" not in mapping:
            disk_rows = iter(_rows(workbook[sheets["vdisk"]]))
            disk_map, ignored = _columns(next(disk_rows, ()), DISK_COLUMNS)
            dropped.extend(ignored)
            if "name" in disk_map and "disk_gib" in disk_map:
                for row_num, row in enumerate(disk_rows, 2):
                    if all(cell.value is None for cell in row):
                        continue
                    name = _value(row, "name", disk_map, issues, row_num, "vDisk")
                    capacity = _value(row, "disk_gib", disk_map, issues, row_num, "vDisk")
                    if name:
                        # One invalid disk makes the entire workload disk total unknown.
                        disks.setdefault(name, []).append(capacity)
        for workload in workloads:
            name = workload["name"]
            if counts[name] > 1:
                issues.append({"sheet": "vInfo", "row": workload["source_row"], "field": "name",
                               "message": "Duplicate workload name; review sites and resolve before applying intake."})
            elif name in disks and all(v is not None for v in disks[name]):
                workload["disk_gib"] = sum(disks[name])
            for field in ("vcpu", "ram_gib", "disk_gib", "guest_os", "power_state", "site"):
                if workload[field] is None:
                    issues.append({"sheet": "vInfo", "row": workload["source_row"], "field": field,
                                   "message": "Missing " + field.replace("_", " ") + "; confirm before sizing and pricing."})
        if not workloads:
            raise ValueError("The vInfo sheet contains no valid workload rows.")
        _network_inventory(workbook, sheets, workloads, issues)
        storage_inventory = _storage_inventory(workbook, sheets, source_hash, workloads, issues)
        license_inventory = _license_inventory(workbook, sheets, issues)
        return {
            "source": "RVTools", "source_sha256": source_hash, "target": target,
            "source_estate": _source_inventory(workbook, sheets, source_hash, workloads, host_labels, storage_inventory, license_inventory),
            "storage_inventory": storage_inventory,
            "license_inventory": license_inventory,
            "workloads": workloads, "issues": issues, "dropped_columns": sorted(set(dropped)),
            "summary": {"workloads": len(workloads), "vcpu": sum(w["vcpu"] or 0 for w in workloads),
                        "ram_gib": sum(w["ram_gib"] or 0 for w in workloads),
                        "disk_gib": sum(w["disk_gib"] or 0 for w in workloads),
                        "environments": workload_summary(workloads)['environments'],
                        "networks": workload_summary(workloads)['networks'],
                        "incomplete": bool(issues)},
            "notes": ["CPU, memory and disk are inventory allocations, not measured demand.",
                      "Physical inventory is retained separately for migration assessment; source platform objects and licences never enter the target graph.",
                      "Sizing, guest support and commercial mappings require confirmation before release."],
        }
    finally:
        workbook.close()
