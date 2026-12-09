"""Deployment-owned launch scope. HTTP bodies cannot change qualification scope."""
import os
from services.platform import workspaces as w

CAPABILITIES={
 'assessment':{'label':'Assessments and reviewed proposals','connectors':[]},
 'quoting':{'label':'CPQ quote issuance','connectors':['oracle_cpq']},
 'cmdb':{'label':'Existing-estate inventory','connectors':['servicenow']},
 'crm':{'label':'CRM account sync','connectors':['salesforce']},
 'catalog_sync':{'label':'Catalog synchronisation','connectors':['catalog']},
 'billing':{'label':'Billing true-up','connectors':['billing']},
 'capacity':{'label':'Capacity verification','connectors':['capacity']},
}
CONNECTOR_CAPABILITY={c:k for k,v in CAPABILITIES.items() for c in v['connectors']}


def configured():
    raw=os.getenv('NTT_LAUNCH_SCOPE','assessment')
    values=[v.strip() for v in raw.split(',')]
    if not values or any(v not in CAPABILITIES for v in values) or len(values)!=len(set(values)):
        raise ValueError('NTT_LAUNCH_SCOPE must contain distinct supported capabilities.')
    selected=set(values)|{'assessment'}
    return {'capabilities':[{'id':k,**v} for k,v in CAPABILITIES.items() if k in selected],
            'required_connectors':sorted({c for k in selected for c in CAPABILITIES[k]['connectors']})}


def require(capability):
    from .production import enabled
    if enabled() and capability not in {x['id'] for x in configured()['capabilities']}:
        raise w.Forbidden('This capability is outside the approved deployment scope: '+capability)
