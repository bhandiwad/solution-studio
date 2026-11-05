"""The target boundary is independent of source inventory and model output."""
import re

TARGETS=('openshift_virtualization','aws','azure','gcp')
_FORBIDDEN=re.compile(r'vmware|vcenter|vsphere|vsan|\bnsx\b|ntt-vmw|\bhypervisor\b',re.I)


def forbidden_product(item):
    if not item:return False
    return bool(_FORBIDDEN.search(' '.join(str(item.get(k,'')) for k in ('id','sku','template_sku','family','label','name'))))


def executable_rule(rule):
    """Exclude explicit VMware target policy, never a source mention in rule prose."""
    if rule.get('id') in {'VMW-001','VMW-002','VMW-003','VMW-004','STO-005'}:
        return False
    if rule.get('scope') == 'vmware' or str(rule.get('category','')).lower() in {'licensing_vmware','vmware licensing'}:
        return False
    return not forbidden_product({'sku':rule.get('sku','')})


def target(value):
    if value not in TARGETS:raise ValueError('Target must be OpenShift Virtualization, AWS, Azure or GCP. VMware target designs are out of scope.')
    return value


def reject_target_request(text):
    if re.search(r'(?:quote|target|deploy|stay|remain|run|host).{0,35}\b(?:VMware|vSphere|vCenter|NSX|vSAN)\b|\bVMware\b.{0,20}(?:quote|target)',text,re.I):
        if not re.search(r'\b(?:from|off|leave|migrat\w*)\b.{0,35}\bVMware\b|\bVMware\b.{0,30}\b(?:to|into)\s+(?:OpenShift|AWS|Azure|GCP)',text,re.I):
            raise ValueError('VMware quotes are out of scope. Import generic workload requirements and choose OpenShift Virtualization, AWS, Azure or GCP.')
