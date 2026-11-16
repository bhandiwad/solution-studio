"""Initialize the isolated Vault and retain recovery material in a private mount."""
import json
import os
from pathlib import Path
import time
import hvac

client = hvac.Client(url='http://vault:8200')
root = Path('/secrets')
for attempt in range(60):
    try:
        initialized = client.sys.is_initialized()
        break
    except Exception:
        time.sleep(1)
else:
    raise RuntimeError('Vault is not reachable.')
keys_file = root / 'vault-recovery.json'
if not initialized:
    keys = client.sys.initialize(secret_shares=1, secret_threshold=1)
    descriptor = os.open(keys_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        json.dump(keys, output)
keys = json.loads(keys_file.read_text())
if client.sys.is_sealed():
    client.sys.submit_unseal_key(keys['keys_base64'][0])
client.token = keys['root_token']
if 'aurora/' not in client.sys.list_mounted_secrets_engines()['data']:
    client.sys.enable_secrets_engine('kv', path='aurora', options={'version': '2'})
client.sys.create_or_update_policy('ntt-runtime', '''path "aurora/*" { capabilities = ["create", "read", "update", "delete", "list"] }
path "sys/mounts" { capabilities = ["read"] }
path "sys/mounts/aurora" { capabilities = ["read"] }
path "auth/token/lookup-self" { capabilities = ["read"] }''')
token_file = root / 'vault-app-token'
if not token_file.exists():
    token = client.auth.token.create(policies=['ntt-runtime'], no_parent=True, renewable=True, period='768h')['auth']['client_token']
    descriptor = os.open(token_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        output.write(token)
print('Vault initialized; private recovery material retained; restricted application token created.')
