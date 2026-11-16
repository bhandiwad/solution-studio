"""Provision the initial owner using existing registration and workspace APIs."""
import argparse
import json
import logging
import os
from pathlib import Path
import requests
logging.disable(logging.CRITICAL)
root=Path('/secrets')
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--email',required=True);parser.add_argument('--name',required=True)
parser.add_argument('--org-name',default='NTT Solution Studio');args=parser.parse_args()
credentials={'email':args.email,'password':(root/'owner-password').read_text().strip()}
base='http://ntt-api:5080'
login=requests.post(base+'/api/auth/login',json=credentials,timeout=20)
if login.status_code==401:
    registered=requests.post(base+'/api/auth/register',json={**credentials,'name':args.name,'org_name':args.org_name},timeout=30)
    registered.raise_for_status()
    login=requests.post(base+'/api/auth/login',json=credentials,timeout=20)
login.raise_for_status()
identity=login.json()
user,org=identity['id'],identity['orgId']
headers={'X-User-ID':user,'X-Org-ID':org,'X-Internal-Secret':os.environ['INTERNAL_API_SECRET']}
response=requests.post(base+'/api/platform/ntt/setup',headers=headers,timeout=30)
response.raise_for_status()
path=root/'owner-identity.json'
path.write_text(json.dumps({'id':user,'orgId':org,'email':credentials['email']}));path.chmod(0o600)
print('Owner and NTT workspace provisioned.')
