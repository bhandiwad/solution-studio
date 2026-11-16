"""Unseal the single-VM Vault after restart and renew its application token."""
import json
from pathlib import Path
import time
import hvac

root = Path('/secrets')
while True:
    try:
        client = hvac.Client(url='http://vault:8200')
        if client.sys.is_sealed():
            keys = json.loads((root / 'vault-recovery.json').read_text())
            client.sys.submit_unseal_key(keys['keys_base64'][0])
        client.token = (root / 'vault-app-token').read_text().strip()
        client.auth.token.renew_self()
    except Exception as exc:
        print('Vault maintenance retry: ' + type(exc).__name__, flush=True)
    time.sleep(300)
