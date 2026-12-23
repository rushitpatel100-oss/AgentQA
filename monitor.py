#!/usr/bin/env python3
"""Export a monitoring snapshot, or stream one JSON record per poll."""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from agentqa.dashboard.jobs import Workspace
from agentqa.dashboard.monitoring import snapshot

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch",action="store_true",help="Poll completed reports until Ctrl-C")
    parser.add_argument("--interval",type=int,default=30,help="Seconds between polls (5–3600)")
    parser.add_argument("--fail-on-critical",action="store_true",help="Exit 2 if a critical alert appears")
    args=parser.parse_args()
    if not 5<=args.interval<=3600:
        parser.error("Interval must be 5–3600 seconds")
    root=Path(__file__).resolve().parent
    # Use a private empty job workspace: constructing a second dashboard
    # Workspace on the active dashboard directory would mark running jobs interrupted.
    (root/"runs").mkdir(exist_ok=True)
    temporary=TemporaryDirectory(prefix=".monitor-",dir=root/"runs")
    store=Workspace(temporary.name,root/"reports")
    try:
        while True:
            data=snapshot(store.reports())
            print(json.dumps(data,indent=None if args.watch else 2),flush=True)
            if args.fail_on_critical and any(x["severity"]=="CRITICAL" for x in data["alerts"]):
                return 2
            if not args.watch:
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0
    finally:
        store.close()
        temporary.cleanup()

if __name__=="__main__":
    raise SystemExit(main())
