"""Typed rule inputs. Source inventory and target components are separate domains."""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Decision:
    value: bool | None
    reason: str
    entity_ids: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


def combine(operator, decisions):
    decisions = tuple(decisions)
    decisive = False if operator == 'all' else True
    selected = tuple(d for d in decisions if d.value is decisive)
    if selected:
        value = decisive
    else:
        selected = tuple(d for d in decisions if d.value is None)
        value = None if selected else not decisive
        if not selected:
            selected = decisions
    return Decision(value, '; '.join(dict.fromkeys(d.reason for d in selected)),
                    tuple(sorted({i for d in selected for i in d.entity_ids})),
                    tuple(sorted({i for d in selected for i in d.missing})))


def os_family(value):
    value = str(value or '').lower()
    if re.search(r'\bwindows\b', value):
        return 'windows'
    if re.search(r'\brhel\b|red\s*hat.*linux', value):
        return 'rhel'
    if re.search(r'ubuntu|debian|centos|suse|rocky|alma|oracle.*linux', value):
        return 'other_linux'
    return None


ENGINE_ALIASES = {'postgres': 'postgresql', 'postgresql': 'postgresql', 'mysql': 'mysql',
                  'mariadb': 'mariadb', 'mongo': 'mongodb', 'mongodb': 'mongodb',
                  'sqlserver': 'sqlserver', 'sql server': 'sqlserver', 'mssql': 'sqlserver',
                  'oracle': 'oracle', 'sap hana': 'sap_hana', 'sap_hana': 'sap_hana',
                  'sap': 'sap', 'sap_ecc': 'sap_ecc', 'kafka': 'kafka',
                  'rabbitmq': 'rabbitmq', 'redis': 'redis', 'valkey': 'valkey',
                  'elasticsearch': 'elasticsearch', 'opensearch': 'opensearch',
                  'analytics': 'analytics', 'lakehouse': 'lakehouse', 'warehouse': 'warehouse',
                  'ml': 'ml', 'llm': 'llm', 'bi': 'bi', 'other': 'other'}
DATABASE_ENGINES = frozenset({'postgresql', 'mysql', 'mariadb', 'mongodb', 'sqlserver',
                            'oracle', 'sap_hana', 'elasticsearch', 'opensearch'})


class Context:
    def __init__(self, solution):
        from .catalog import items_for, is_vm
        self.solution = solution
        self.facts = solution.get('facts', {})
        self.nodes = solution.get('nodes', [])
        self.management = solution.get('management', {})
        self.catalog = items_for(solution.get('pricebook'))
        self.templates = {item.get('sku'): item for item in self.catalog.values() if item.get('sku')}
        from .guest_inventory import records
        self.workloads = list(records(solution).values())
        self.vm_nodes = [n for n in self.nodes if is_vm(n.get('sku'))]
        self.target = solution.get('platform') or self.management.get('target')
        self.source = solution.get('migration', {}).get('source_estate', {})

    @staticmethod
    def known(value, reason, entities=()):
        return Decision(bool(value), reason, tuple(sorted(set(entities))))

    @staticmethod
    def unknown(path, reason=None):
        return Decision(None, reason or 'Confirm ' + path.replace('_', ' ') + '.', missing=(path,))

    def fact(self, key, expected=True):
        if key not in self.facts:
            return self.unknown('facts.' + key)
        value = self.facts[key]
        if isinstance(expected, (tuple, set, frozenset)):
            matches = value in expected if not isinstance(value, list) else bool(set(value) & set(expected))
        else:
            if type(value) is not type(expected):
                return self.unknown('facts.' + key, 'Provide a typed value for ' + key + '.')
            matches = type(value) is type(expected) and value == expected
        return self.known(matches, f'{key} is {value!r}.', ('solution',))

    def products(self, *, ids=(), families=(), roles=(), prefixes=()):
        matches = []
        for n in self.nodes:
            sku = n.get('template_sku') or n.get('sku', '')
            item = self.templates.get(n.get('template_sku')) or self.catalog.get(n.get('sku'), {})
            role = self.management.get('nodes', {}).get(n.get('id'), {}).get('role') or n.get('architecture_role')
            if (n.get('sku') in ids or sku in ids or item.get('family') in families or role in roles or
                    any(sku.startswith(prefix) for prefix in prefixes)):
                matches.append(n['id'])
        return self.known(bool(matches), 'Matching target components selected.' if matches else 'No matching target component selected.', matches)

    def platform(self, values):
        if not self.target:
            return self.unknown('platform', 'Choose the target platform.')
        return self.known(self.target in values, 'Target platform: ' + self.target, ('solution',))

    def mode(self, value):
        mode = self.solution.get('mode')
        if mode == value:
            return self.known(True, 'Target deployment: ' + value, ('solution',))
        if mode == 'hybrid':
            matches = [n['id'] for n in self.nodes if n.get('placement') == value]
            return self.known(bool(matches), 'Hybrid target ' + value + ' components.', matches)
        if mode in ('shared', 'dedicated'):
            return self.known(False, 'Target deployment: ' + mode)
        return self.unknown('mode')

    def os(self, family):
        if self.workloads:
            matches = [w['id'] for w in self.workloads if os_family(w.get('guest_os')) == family]
            if matches:
                return self.known(True, 'Matching guest OS inventory.', matches)
            unknown = [w['id'] for w in self.workloads if os_family(w.get('guest_os')) is None]
            requested = self.facts.get('vm_count', len(self.workloads))
            if unknown or requested > sum(w.get('quantity',1) for w in self.workloads):
                return Decision(None, 'Guest OS inventory is incomplete.', tuple(unknown), ('workloads.guest_os',))
            return self.known(False, 'Complete guest OS inventory contains no ' + family + ' guests.')
        # An OS subscription alone does not prove every VM uses that OS.
        if not self.vm_nodes and self.facts.get('vm_count', 0) == 0:
            return self.known(False, 'No guest VMs are in scope.')
        return self.unknown('workloads.guest_os', 'Confirm the guest operating systems.')

    def engines(self, wanted):
        wanted = set(wanted)
        matches = []
        declared = self.facts.get('application_engines', [])
        if isinstance(declared, list) and wanted & {ENGINE_ALIASES.get(str(e).lower(), str(e).lower()) for e in declared}:
            matches.append('solution')
        for w in self.workloads:
            engine = ENGINE_ALIASES.get(str(w.get('engine') or w.get('software') or '').lower())
            if engine in wanted:
                matches.append(w['id'])
        aliases = {'db': 'postgresql', 'sql': 'sqlserver'}
        for n in self.nodes:
            mapped=self.solution.get('workload_inputs',{}).get(n['id'],{}).get('application_engine')
            engine = aliases.get(n.get('sku')) or ENGINE_ALIASES.get(str(mapped or n.get('software') or '').lower())
            code = n.get('template_sku') or n.get('sku', '')
            for prefix, name in (('NTT-DB-PG', 'postgresql'), ('NTT-DB-MYSQL', 'mysql'),
                                 ('NTT-DB-MONGO', 'mongodb'), ('NTT-DB-SQL', 'sqlserver'),
                                 ('NTT-DB-MSSQL', 'sqlserver'), ('NTT-DB-ORA', 'oracle'),
                                 ('NTT-MSG-KAFKA', 'kafka'), ('NTT-MSG-RABBIT', 'rabbitmq'),
                                 ('NTT-MSG-RMQ', 'rabbitmq'),
                                 ('NTT-CACHE-REDIS', 'redis')):
                if code.startswith(prefix):
                    engine = name
            if engine in wanted:
                matches.append(n['id'])
        if matches:
            return self.known(True, 'Confirmed application engines: ' + ', '.join(sorted(wanted)), matches)
        if self.facts.get('application_scope')=='listed_services' and self.facts.get('application_inventory_complete') is not False:
            text=' '.join([self.solution.get('brief',''),*(self.solution.get('answers',{}).get(k,'') for k in ('workload','catalog_requests'))])
            mentioned=[alias for alias,engine in ENGINE_ALIASES.items() if engine in wanted and re.search(r'\b'+re.escape(alias).replace('_',r'[ _]')+r'\b',text,re.I)]
            if mentioned:return self.known(True,'Application named in requirements: '+', '.join(mentioned),('solution',))
            text=re.sub(r'\b(?:no|without|exclude)\s+(?:databases?|data services)\b','',text,flags=re.I)
            if not re.search(r'\b(?:databases?|data services|unknown applications)\b',text,re.I):
                return self.known(False,'Planning scope covers listed services only; '+', '.join(sorted(wanted))+' is not requested. Add it to change scope.')
        if self.facts.get('application_inventory_complete') is True and isinstance(self.facts.get('application_engines'), list):
            return self.known(False, 'Confirmed complete application inventory contains none of: ' + ', '.join(sorted(wanted)))
        if self.facts.get('application_inventory_complete') is True:
            return self.unknown('facts.application_engines', 'Record the complete engine list, including an explicit empty list when none apply.')
        return self.unknown('facts.application_inventory_complete',
                            'Confirm application engines; RVTools guest OS data does not identify installed applications.')

    def os_placement(self, family, placement):
        guest = self.os(family)
        if self.solution.get('mode') != 'hybrid' or guest.value is False:
            return combine('all', (guest, self.mode(placement)))
        nodes = {n['id']: n for n in self.nodes}
        matches, missing = [], []
        for index, workload in enumerate(self.workloads):
            if os_family(workload.get('guest_os')) is None:
                missing.append('workloads.' + workload['id'] + '.guest_os')
                continue
            if os_family(workload.get('guest_os')) != family:
                continue
            # Intake allocation IDs are assigned by the existing intake compiler.
            node = nodes.get(workload['id']) or nodes.get(f'intake-{index + 1}', {})
            location = workload.get('placement') or node.get('placement')
            if location == placement:
                matches.append(workload['id'])
            elif location not in ('shared', 'dedicated'):
                missing.append('workloads.' + workload['id'] + '.placement')
        if self.facts.get('vm_count', len(self.workloads)) > len(self.workloads):
            missing.append('workloads.guest_os')
        if matches:
            return self.known(True, family + ' workloads are assigned to ' + placement + ' infrastructure.', matches)
        if missing or guest.value is None:
            return Decision(None, 'Confirm the matching workload placements in this hybrid design.',
                            missing=tuple(sorted(set(missing) | set(guest.missing))))
        return self.known(False, 'No ' + family + ' workloads are assigned to ' + placement + ' infrastructure.')

    def production(self):
        matching = [w['id'] for w in self.workloads if w.get('environment') == 'production']
        if matching:
            return self.known(True, 'Production workloads are in scope.', matching)
        if self.management.get('production') is True:
            return self.known(True, 'Target platform is production.', ('solution',))
        if self.workloads and all(w.get('environment') in ('nonproduction', 'non-production', 'development', 'test', 'uat') for w in self.workloads):
            return self.known(False, 'All inventoried workloads are non-production.')
        if self.management.get('production') is False:
            return self.known(False, 'Target platform is non-production.')
        return self.unknown('workloads.environment')

    def dr(self):
        scope = self.solution.get('migration', {}).get('settings', {}).get('dr_scope')
        recovery = self.products(ids={'dr'}, roles={'replication'})
        def backup_only(node):
            role = self.management.get('nodes', {}).get(node['id'], {}).get('role') or node.get('architecture_role')
            if role in {'app', 'db', 'database', 'worker', 'management_host', 'control_plane',
                        'kubernetes_guest', 'guest_allocation', 'replication'}:
                return False
            if role in {'backup', 'backup_allocation', 'backup_repository', 'archive'}:
                return True
            item = self.templates.get(node.get('template_sku')) or self.catalog.get(node.get('sku'), {})
            code = node.get('template_sku') or item.get('sku') or node.get('sku', '')
            return (node.get('sku') in {'backup', 'dpc-rubrik', 'immutable', 'backup-repo', 'NTT-OBJ-ARCH'}
                    or item.get('family') == 'backup' or code.startswith('NTT-BKP-') or code == 'NTT-OBJ-ARCH')
        nodes = [n['id'] for n in self.nodes if n.get('zone') == 'Recovery' and not backup_only(n)]
        if nodes or recovery.value:
            return self.known(True, 'Recovery environment is selected.', nodes or recovery.entity_ids)
        if scope == 'none' or self.facts.get('dr_required') is False:
            return self.known(False, 'No DR is requested.')
        if scope in ('all', 'selected') or self.facts.get('dr_required') is True:
            return self.known(True, 'DR is requested.', ('solution',))
        return self.unknown('facts.dr_required', 'Confirm whether application DR is required.')

    def source_vmware(self):
        value = self.source.get('source_type') or self.solution.get('migration', {}).get('source_type')
        if value:
            return self.known(value == 'vmware', 'Source estate: ' + value, ('source_estate',))
        if self.solution.get('intake', {}).get('source') == 'rvtools':
            return self.known(True, 'Source inventory is RVTools.', ('source_estate',))
        return self.unknown('migration.source_estate.source_type')

    def predicate(self, key):
        if key == 'always':
            return self.known(True, 'Applies to every solution.', ('solution',))
        if key == 'never':
            return self.known(False, 'VMware target infrastructure is outside the supported target path.')
        if key == 'vm':
            entities = [w['id'] for w in self.workloads] or [n['id'] for n in self.vm_nodes]
            return self.known(bool(entities) or self.facts.get('vm_count', 0) > 0, 'Guest VM scope.', entities)
        if key in ('shared', 'dedicated'):
            return self.mode(key)
        if key in ('windows', 'rhel'):
            return self.os(key)
        if key in ('windows_shared', 'windows_dedicated'):
            return self.os_placement('windows', key.split('_', 1)[1])
        if key == 'ove':
            return self.platform({'openshift_virtualization'})
        if key == 'openshift':
            return self.platform({'openshift', 'openshift_virtualization'})
        if key == 'production':
            return self.production()
        if key == 'dr':
            return self.dr()
        if key == 'source_vmware':
            return self.source_vmware()
        if key == 'migration':
            present = bool(self.source or self.solution.get('migration', {}).get('intent') or self.solution.get('intake'))
            return self.known(present, 'Source migration inventory is present.' if present else 'No migration intake is in scope.', ('source_estate',) if present else ())
        if key == 'database':
            return self.engines(DATABASE_ENGINES)
        if key.startswith('engine:'):
            return self.engines(key.split(':', 1)[1].split(','))
        if key.startswith('fact:'):
            return self.fact(key.split(':', 1)[1])
        if key == 'managed':
            return self.fact('management_model', 'managed')
        if key == 'critical':
            return self.fact('criticality_tier', ('T1', 'T2'))
        if key == 'tier1':
            return self.fact('criticality_tier', 'T1')
        if key == 'residency':
            value = self.facts.get('data_residency') or self.solution.get('migration', {}).get('settings', {}).get('residency')
            return self.known(True, 'Residency is specified.', ('solution',)) if value else self.unknown('facts.data_residency')
        if key == 'compliance':
            values = self.facts.get('compliance_frameworks')
            return self.known(bool(values), 'Confirmed compliance frameworks.', ('solution',)) if isinstance(values, list) else self.unknown('facts.compliance_frameworks')
        if key == 'licensed':
            matched = self.products(families={'licence', 'openshift_licence', 'automation_licence', 'os_licence'}, prefixes=('NTT-LIC-',))
            legacy = [n['id'] for n in self.nodes if self.catalog.get(n.get('sku'), {}).get('category') == 'Licenses']
            return combine('any', (matched, self.known(bool(legacy), 'Selected catalogue licence lines.', legacy)))
        if key == 'storage':
            return self.products(ids={'block', 'object', 'file', 'dpc-pure'}, families={'storage_block', 'storage_object', 'storage_file', 'storage_array'})
        if key == 'object':
            return self.products(ids={'object'}, families={'storage_object'})
        if key == 'file':
            return self.products(ids={'file'}, families={'storage_file'})
        if key == 'backup':
            return self.products(ids={'backup', 'dpc-rubrik'}, families={'backup'}, roles={'backup'})
        if key == 'commvault':
            return self.products(ids={'backup'}, prefixes=('NTT-BKP-CV-', 'NTT-BKP-MA'))
        if key == 'firewall':
            return self.products(ids={'firewall', 'dpc-palo'}, prefixes=('NTT-SEC-FW-',), roles={'firewall'})
        if key == 'internet':
            return self.products(ids={'internet', 'dpc-internet'}, prefixes=('NTT-NET-INET-',), roles={'internet'})
        if key == 'gpu':
            return combine('any', (self.products(ids={'gpu', 'gpu-cluster'}, families={'compute_gpu'}), self.fact('gpu_required')))
        if key == 'cluster':
            return self.products(ids={'host', 'host-xl', 'dpc-host'}, roles={'worker', 'management_host'})
        if key == 'pvc':
            guests = combine('all', (self.predicate('ove'), self.predicate('vm')))
            if guests.value:
                return Decision(True, 'OpenShift VM disks require persistent storage.', guests.entity_ids)
            return self.fact('pvc_required')
        if key == 'ha_components':
            entries = self.management.get('nodes', {})
            matches = [n['id'] for n in self.nodes if self.management.get('profile') == 'ntt_dpc'
                       and entries.get(n['id'], {}).get('role') in {'firewall', 'ingress_load_balancer', 'api_load_balancer'}
                       and n.get('quantity', 1) >= 2]
            return self.known(True, 'The selected reference design includes redundant appliances.', matches) if matches else self.fact('ha_required')
        if key == 'low_rpo':
            value = self.facts.get('rpo_minutes')
            return self.known(value <= 15, 'Declared RPO is ' + str(value) + ' minutes.', ('solution',)) if type(value) in (int, float) else self.unknown('facts.rpo_minutes')
        if key == 'containers':
            if (self.facts.get('container_sizing_mode') == 'existing_vms' and self.solution.get('workloads')
                    and not self.solution.get('guest_clusters')):
                return self.known(False, 'Existing guest VMs are rehosted at allocated capacity; no new pod design is in scope.', ('workloads',))
            clusters = self.solution.get('guest_clusters', {})
            if clusters:
                return self.known(True, 'Guest Kubernetes clusters are selected.', ('guest_clusters',))
            return self.fact('container_workloads')
        if key == 'replication':
            matches = [e['id'] for e in self.solution.get('edges', []) if e.get('kind') == 'replication']
            return self.known(True, 'Replication edges are selected.', matches) if matches else self.fact('replication_required')
        if key == 'long_retention':
            days = self.facts.get('retention_days')
            return self.unknown('facts.retention_days') if days is None else self.known(True, 'Retention policy is specified; evaluate against the rule parameter.', ('solution',))
        if key == 'cost_baseline':
            return self.known(bool(self.source) or self.facts.get('annual_current_cost_inr') is not None, 'Source cost comparison scope.', ('source_estate',))
        if key == 'discount':
            return self.known(self.solution.get('discount', 0) > 0, 'Requested discount.', ('solution',))
        if key == 'tls':
            match = self.products(ids={'lb', 'dpc-f5', 'dpc-certs', 'waf'}, roles={'certificates', 'api_load_balancer', 'ingress_load_balancer'})
            return match if match.value else self.fact('tls_required')
        return self.unknown(key, 'This typed applicability predicate is not configured: ' + key)
