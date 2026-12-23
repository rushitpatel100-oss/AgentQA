#!/usr/bin/env python3
"""Read-only defect triage for a completed CI or model benchmark report."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from agentqa.dashboard.jobs import Workspace
from agentqa.dashboard.triage import analyze

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list",action="store_true",help="List eligible report IDs")
    parser.add_argument("--report",default="archive-modelbench-phase12",help="Report ID from --list")
    parser.add_argument("--fail-on-p0",action="store_true",help="Exit 2 if P0 triage cluster is present")
    args=parser.parse_args()
    root=Path(__file__).resolve().parent
    (root/"runs").mkdir(exist_ok=True)
    # Private job workspace avoids touching the dashboard's in-flight jobs.
    with TemporaryDirectory(prefix=".triage-",dir=root/"runs") as tmp:
        store=Workspace(tmp,root/"reports")
        try:
            reports=[r for r in store.reports() if r.kind in ("modelbench","ci")]
            if args.list:
                print(json.dumps([{"id":r.id,"label":r.label,"kind":r.kind,"origin":r.origin} for r in reports],indent=2))
                return 0
            selected=next((r for r in reports if r.id==args.report),None)
            if selected is None:
                parser.error("Unknown report ID. Run --list.")
            result=analyze(selected)
            print(json.dumps(result,indent=2))
            return 2 if result["integrity"]=="UNVERIFIED" or (args.fail_on_p0 and result["priorities"].get("P0",0)) else 0
        finally:
            store.close()

if __name__=="__main__":
    raise SystemExit(main())
