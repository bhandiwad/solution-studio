from copy import deepcopy

PRICEBOOK = 'INR-2026-10-02'
LEGACY_PRICEBOOK = 'INR-2026-10-01'
ROWS = [
 ('vm-s','Virtual machine · Small','Compute','shared',6000,4200,'VM / month','2 vCPU · 8 GB RAM',2,8),
 ('vm-m','Virtual machine · Medium','Compute','shared',10000,7200,'VM / month','4 vCPU · 16 GB RAM',4,16),
 ('vm-l','Virtual machine · Large','Compute','shared',18000,13000,'VM / month','8 vCPU · 32 GB RAM',8,32),
 ('vm-xl','Virtual machine · Extra large','Compute','shared',34000,25000,'VM / month','16 vCPU · 64 GB RAM',16,64),
 ('host','Dedicated host','Compute','dedicated',95000,74000,'host / month','32 physical cores · 256 GB RAM',32,256),
 ('host-xl','Dedicated host · Memory optimized','Compute','dedicated',165000,125000,'host / month','64 physical cores · 512 GB RAM',64,512),
 ('gpu','GPU compute node','GPU','dedicated',280000,220000,'node / month','1 × 80 GB GPU · 256 GB host RAM',32,256),
 ('gpu-cluster','GPU compute node · Multi GPU','GPU','dedicated',960000,790000,'node / month','4 × 80 GB GPU · 1 TB host RAM',64,1024),
 ('block','Performance block storage','Storage','both',8500,6000,'TB / month','1 TB usable · performance tier',0,0),
 ('file','Managed file storage','Storage','both',6500,4700,'TB / month','1 TB usable · NFS / SMB',0,0),
 ('object','Object storage','Storage','both',2200,1500,'TB / month','1 TB usable · S3-compatible',0,0),
 ('lb','Application load balancer','Network','both',8500,6000,'instance / month','Application traffic distribution',0,0),
 ('internet','Internet connectivity','Network','both',12000,9000,'100 Mbps / month','Committed bandwidth',0,0),
 ('private-link','Private connectivity','Network','both',22000,17000,'100 Mbps / month','Private site-to-cloud connection',0,0),
 ('ip','Public IP address','Network','both',450,300,'address / month','Static IPv4',0,0),
 ('firewall','Managed firewall','Security','both',18000,13000,'instance / month','Segmentation · traffic policy',0,0),
 ('waf','Web application firewall','Security','both',14000,10000,'application / month','HTTP application protection',0,0),
 ('endpoint','Endpoint protection','Security','both',650,420,'endpoint / month','Workload protection',0,0),
 ('soc','Managed security monitoring','Security','both',25000,19000,'service / month','Security monitoring and triage',0,0),
 ('backup','Managed backup','Protection','both',4500,3200,'protected TB / month','Daily backup · 30-day retention',0,0),
 ('immutable','Immutable backup copy','Protection','both',3000,2100,'TB / month','Isolated retention copy',0,0),
 ('dr','Disaster recovery replication','Protection','both',5500,4000,'protected VM / month','Replication and recovery orchestration',0,0),
 ('db','Managed PostgreSQL','Database','both',12000,8500,'instance / month','Database management; compute separate',0,0),
 ('sql','SQL Server subscription','Licenses','both',15000,12000,'2-core pack / month','Edition and entitlement review required',0,0),
 ('windows','Windows Server subscription','Licenses','both',8000,6200,'license pack / month','Core coverage subject to license review',0,0),
 ('linux','Enterprise Linux support','Licenses','both',3500,2500,'instance / month','OS subscription and support',0,0),
 ('hypervisor','Virtualization subscription','Licenses','dedicated',20000,16000,'host / month','Host entitlement review required',0,0),
 ('gpu-license','GPU software subscription','Licenses','dedicated',22000,17000,'GPU / month','Enterprise AI software support',0,0),
 ('managed','Managed infrastructure','Services','both',5000,3500,'instance / month','OS operations and monitoring',0,0),
 ('migration','Migration and commissioning','Services','both',75000,55000,'engagement','Implementation and handover',0,0),
]
LEGACY_ROWS = deepcopy(ROWS)
PRICES={'vm-s':(4500,3300),'vm-m':(8000,6000),'vm-l':(15000,11250),'vm-xl':(28000,21000),'gpu':(195000,156000),'gpu-cluster':(740000,592000),'block':(9500,7125),'object':(3500,2625),'managed':(3500,2625)}
ROWS=[(r[0],r[1],r[2],r[3],*PRICES.get(r[0],(r[4],r[5])),*r[6:]) for r in ROWS]
ROWS=[(r[0], 'GPU node · NVIDIA H100 80 GB' if r[0]=='gpu' else 'GPU node · 4 × NVIDIA H100 80 GB' if r[0]=='gpu-cluster' else 'Managed OS · Business hours' if r[0]=='managed' else r[1], *r[2:]) for r in ROWS]
ROWS += [
 ('managed-24','Managed OS · 24×7','Managed Services','both',6000,4500,'instance / month','24×7 monitoring, incident response and scheduled OS patching; applications excluded',0,0),
 ('managed-network','Managed network operations','Managed Services','both',4500,3375,'device / month','Routing, configuration and incident operations; managed firewall operations excluded',0,0),
 ('managed-platform','Managed platform operations','Managed Services','dedicated',45000,33750,'cluster / month','Virtualization or container platform operations; platform subscription excluded',0,0),
 ('dr-test','Recovery exercise','Managed Services','both',45000,33750,'exercise','Planned failover, failback and evidence report; one exercise',0,0),
 ('service-management','Service management & reporting','Managed Services','both',15000,11250,'service / month','Named service review, reporting and escalation coordination',0,0),
 ('backup-repo','Backup repository capacity','Protection','both',3000,2250,'usable TB / month','Repository capacity only; protection software / operations separate',0,0),
]
CATALOG = [dict(id=r[0],sku='NTT-'+r[0].upper(),name=r[1],category=r[2],tenancy=r[3],price=r[4],floor=r[5],unit=r[6],spec=r[7],cpu=r[8],memory=r[9],one_time=r[0] in ('migration','dr-test'),pricebook=PRICEBOOK,currency='INR',provenance='curated_reference',regions=['Mumbai','Chennai','Bengaluru']) for r in ROWS]
BY_ID = {r['id']:r for r in CATALOG}
LEGACY_BY_ID={r[0]:deepcopy(BY_ID[r[0]]) for r in LEGACY_ROWS}
for row in LEGACY_ROWS:
    LEGACY_BY_ID[row[0]].update(price=row[4],floor=row[5],name=row[1],pricebook=LEGACY_PRICEBOOK)
for item in CATALOG:
    if item['id']=='backup':item['spec']='Protection operations per source TB; repository capacity is separate'
    if item['id']=='managed':item.update(category='Managed Services',spec='Business-hours OS monitoring and scheduled patching; database/application operations excluded')
    item['price_basis']='Budgetary INR rate · taxes excluded · service scope must be confirmed'

def items_for(pricebook=None):
    if pricebook not in (None,LEGACY_PRICEBOOK,PRICEBOOK):raise ValueError('Unknown pricebook version.')
    return BY_ID if pricebook==PRICEBOOK else LEGACY_BY_ID

CUSTOMERS = [
 {'id':'acme','name':'Acme Manufacturing','industry':'Manufacturing','location':'Mumbai','owner':'Account team','contract':'Enterprise services · 36 months','discount':5,'installed':['Private WAN · Mumbai','Managed endpoint protection'], 'brief':'Consolidate business applications with an independent recovery site.'},
 {'id':'northstar','name':'Northstar Analytics','industry':'Technology','location':'Bengaluru','owner':'Enterprise accounts','contract':'New agreement','discount':0,'installed':[], 'brief':'Private AI inference with dedicated application and database infrastructure.'},
 {'id':'meridian','name':'Meridian Retail','industry':'Retail','location':'Chennai','owner':'Account team','contract':'Enterprise services · 12 months','discount':3,'installed':['Internet connectivity · Chennai'], 'brief':'Scale digital commerce and protect customer-facing services.'},
]

def catalog(commercial=True,pricebook=PRICEBOOK):
    data=deepcopy(list(items_for(pricebook).values()))
    if not commercial:
        for row in data:row.pop('floor')
    return data

def template(mode):
    ids=['internet','firewall','lb','vm-m','db','block','backup','dr'] if mode in ('shared','hybrid') else ['private-link','firewall','host','gpu','db','block','backup','hypervisor']
    positions=[(40,150),(290,150),(540,150),(790,65),(790,310),(1040,180),(1290,65),(1290,310)]
    nodes=[{'id':'n'+str(i),'sku':sku,'label':BY_ID[sku]['name'],'quantity':2 if sku in ('vm-m','host') else 1,'zone':'Primary' if i<6 else 'Recovery','position':{'x':positions[i][0],'y':positions[i][1]},'note':''} for i,sku in enumerate(ids)]
    edges=[{'id':'e'+str(i),'source':'n'+str(a),'target':'n'+str(b),'label':label} for i,(a,b,label) in enumerate([(0,1,'Ingress'),(1,2,'Protected'),(2,3,'Application'),(3,4,'Data'),(4,5,'Storage'),(5,6,'Backup'),(3,7,'Recovery')])]
    return {'nodes':nodes,'edges':edges}

RESERVABLE={'vm-s','vm-m','vm-l','vm-xl','host','host-xl','gpu','gpu-cluster'}
for pricebook in (BY_ID,LEGACY_BY_ID):
    for ident,item in pricebook.items():
        item['reservation_rates']={'12':round(item['price']*0.90,2),'36':round(item['price']*0.80,2)} if ident in RESERVABLE else {}
        item['reservation_basis']='Reference committed-capacity rates; monthly billing; subject to NTT agreement and capacity confirmation'
