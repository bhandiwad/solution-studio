"""Render private deployment environment files from generated secret files."""
import argparse
from pathlib import Path
from urllib.parse import quote

parser = argparse.ArgumentParser()
parser.add_argument('secrets', type=Path)
parser.add_argument('--frontend-url', required=True)
args = parser.parse_args()
root = args.secrets
root.mkdir(mode=0o700, parents=True, exist_ok=True)
def secret(name):
    return (root / name).read_text().strip()
def write(name, values):
    if any('\n' in str(v) or '\r' in str(v) for v in values.values()):
        raise ValueError('Unexpected multiline environment value.')
    path = root / name
    path.write_text(''.join(f'{k}={v}\n' for k, v in values.items()))
    path.chmod(0o600)
common = {'POSTGRES_HOST': 'ntt-postgres', 'POSTGRES_PORT': '5432', 'POSTGRES_DB': 'ntt_studio',
          'REDIS_URL': 'redis://:' + quote(secret('redis-password')) + '@redis:6379/0',
          'DB_POOL_MIN': '1', 'DB_POOL_MAX': '12'}
backend = {**common, 'POSTGRES_USER': 'agentfabric_runtime', 'POSTGRES_PASSWORD': secret('database-runtime-password'),
           'AURORA_ENV': 'production', 'DB_SCHEMA_MODE': 'verify', 'INTERNAL_API_SECRET': secret('internal-api-secret'),
           'FLASK_SECRET_KEY': secret('flask-secret'), 'FRONTEND_URL': args.frontend_url,
           'NTT_AGENT_DATABASE_URL': 'postgresql+psycopg2://ntt_agent_runtime:' + quote(secret('agent-runtime-password')) + '@ntt-postgres:5432/ntt_studio',
           'SECRETS_BACKEND': 'vault', 'VAULT_ADDR': 'http://vault:8200', 'VAULT_KV_MOUNT': 'aurora', 'VAULT_KV_BASE_PATH': 'users',
           'VAULT_TOKEN': secret('vault-app-token') if (root / 'vault-app-token').exists() else '',
           'TEMPORAL_ADDRESS': 'temporal:7233', 'TEMPORAL_TASK_QUEUE': 'ntt-solution-review',
           'SEARXNG_URL': 'http://search:8080', 'LLM_PROVIDER_MODE': 'openrouter',
           'STORAGE_BUCKET': 'ntt-studio', 'STORAGE_ACCESS_KEY': '', 'STORAGE_SECRET_KEY': '',
           'STORAGE_ENDPOINT_URL': 'http://unconfigured-object-storage:8333',
           'WEAVIATE_HOST': 'unconfigured-vector-store', 'WEAVIATE_PORT': '8080', 'WEAVIATE_GRPC_PORT': '50051'}
write('backend.env', backend)
write('maintenance.env', {**common, 'POSTGRES_USER': 'ntt_owner', 'POSTGRES_PASSWORD': secret('database-admin-password'),
                          'AURORA_ENV': 'dev', 'DB_SCHEMA_MODE': 'auto', 'INTERNAL_API_SECRET': secret('internal-api-secret')})
write('postgres.env', {'POSTGRES_USER': 'ntt_owner', 'POSTGRES_PASSWORD': secret('database-admin-password'), 'POSTGRES_DB': 'ntt_studio'})
write('temporal-db.env', {'POSTGRES_USER': 'temporal', 'POSTGRES_PASSWORD': secret('temporal-password')})
write('temporal.env', {'DB': 'postgres12', 'DB_PORT': '5432', 'POSTGRES_USER': 'temporal', 'POSTGRES_PWD': secret('temporal-password'),
                       'POSTGRES_SEEDS': 'temporal-db'})
write('frontend.env', {'BACKEND_URL': 'http://ntt-api:5080', 'AUTH_SECRET': secret('auth-secret'), 'AUTH_URL': args.frontend_url,
                       'AUTH_TRUST_HOST': 'true', 'INTERNAL_API_SECRET': secret('internal-api-secret'), 'AURORA_ENV': 'production',
                       'PORT': '3000', 'HOSTNAME': '0.0.0.0', 'NEXT_PUBLIC_BRAND_NAME': 'NTT DATA Solution Studio'})
redis = root / 'redis.conf'
redis.write_text('bind 0.0.0.0\nprotected-mode yes\nrequirepass ' + secret('redis-password') + '\nappendonly yes\nmaxmemory 128mb\nmaxmemory-policy allkeys-lru\n')
redis.chmod(0o644)
search = root / 'searxng.yml'
search.write_text('use_default_settings: true\nserver:\n  secret_key: "' + secret('flask-secret') + '"\n  limiter: false\nsearch:\n  formats: [html, json]\n')
search.chmod(0o644)
print('Private deployment environment files prepared.')
