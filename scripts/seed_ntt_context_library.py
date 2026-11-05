"""Publish the reviewed planning reference pack through normal scoped domain APIs."""
import argparse
import json
from pathlib import Path
from services.ntt import context

PACK = [
    ('ntt-dpc-baseline.txt', 'organisation', None, 'NTT DPC architecture baseline'),
    ('ntt-managed-migration.txt', 'organisation', None, 'Managed migration & operations'),
    ('ntt-bid-commercial-guide.txt', 'organisation', None, 'Bid & commercial review guide'),
    ('acme-operating-profile.txt', 'customer', 'acme', 'Acme · operating profile'),
    ('meridian-commerce-profile.txt', 'customer', 'meridian', 'Meridian · commerce resilience'),
    ('northstar-ai-profile.txt', 'customer', 'northstar', 'Northstar · private AI profile'),
]


def seed(user, org):
    root = Path(context.__file__).parent / 'data' / 'context-library'
    result = []
    for filename, scope, customer, title in PACK:
        role = 'architect' if scope == 'organisation' else 'sales'
        row = context.upload(user, org, (root / filename).read_bytes(), filename,
                             {'role': role, 'scope': scope, 'customer_id': customer, 'title': title}, background=False)
        if row['status'] == 'draft':
            row = context.mutate(user, org, row['id'], {'role': role, 'revision': row['revision'], 'action': 'publish'})
        if row['status'] != 'published': raise RuntimeError(f"Context preparation incomplete: {title}")
        result.append({k: row[k] for k in ('id', 'title', 'scope', 'customer_id', 'revision', 'status')})
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user', required=True); parser.add_argument('--org', required=True)
    args = parser.parse_args()
    print(json.dumps(seed(args.user, args.org), indent=2))
