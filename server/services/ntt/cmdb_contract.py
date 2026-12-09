"""Explicit ServiceNow field/unit mapping, never an inferred CPU or customer unit."""
import re
from decimal import Decimal
from .connector_records import number,text


def validate(raw):
    if not isinstance(raw,dict) or raw.get('kind')!='servicenow_inventory_v1' or not raw.get('confirmed_by'):
        raise ValueError('Confirm the ServiceNow inventory mapping first.')
    fields=raw.get('fields',{})
    if not isinstance(fields,dict) or set(fields)!={'vcpu','memory','disk','guest_os','customer'} or any(not isinstance(v,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,99}',v) for v in fields.values()):
        raise ValueError('Map vCPU, memory, disk, guest OS and customer fields explicitly.')
    if raw.get('cpu_unit')!='vCPU' or raw.get('memory_unit') not in ('MiB','GiB') or raw.get('disk_unit') not in ('MiB','GiB'):
        raise ValueError('Confirm vCPU and MiB/GiB inventory units.')
    return raw


def workload(row, contract):
    mapping=validate(contract);fields=mapping['fields']
    def value(key):
        result=row.get(fields[key])
        return result.get('value') if isinstance(result,dict) else result
    cpu=Decimal(number(value('vcpu'),'vCPU'))
    ram=Decimal(number(value('memory'),'memory'))/(1024 if mapping['memory_unit']=='MiB' else 1)
    disk=Decimal(number(value('disk'),'disk'))/(1024 if mapping['disk_unit']=='MiB' else 1)
    if cpu!=cpu.to_integral_value() or not 1<=cpu<=4096 or not 0<ram<=1048576 or not 0<=disk<=100000000:
        raise ValueError('CMDB workload capacity is outside the supported input bounds.')
    return {'id':'cmdb-'+text(row.get('sys_id'),'sys_id'),'name':text(row.get('name'),'name'),
            'vcpu':int(cpu),'ram_gib':float(ram),'disk_gib':float(disk),'guest_os':text(value('guest_os'),'guest OS'),
            'customer_external_id':text(value('customer'),'customer'),'source':'ServiceNow','networks':[],'storage':[]}
