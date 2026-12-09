"""Report scoped, read-only deployment and data-integrity checks."""
import argparse
import json
from services.ntt.readiness import report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--user',required=True);p.add_argument('--org',required=True)
    args=p.parse_args();result=report(args.user,args.org)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['ready_for_acceptance'] else 1)
