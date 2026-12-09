"""Run the durable application worker using a provisioned, scoped identity."""
import argparse
import logging
import signal
from threading import Event
from services.ntt.worker import run_once

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user',required=True)
    parser.add_argument('--org',required=True)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--recover-pending',action='store_true',help='Adopt unfinished pre-queue requests under their original actors before starting.')
    args=parser.parse_args();stop=Event()
    if args.recover_pending:
        import json
        from services.ntt.recovery import recover
        print(json.dumps(recover(args.user,args.org)))
    for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:stop.set())
    while not stop.is_set():
        try:worked=run_once(args.user,args.org)
        except Exception:
            logging.exception('NTT worker iteration failed; committed work remains recoverable')
            if args.once:raise
            worked=False
        if args.once:break
        if not worked:stop.wait(5)

if __name__=='__main__':main()
