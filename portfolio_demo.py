"""Reproduce the final integration on one exact locally approved export.

All approval and staging state is disposable. This never approves a user's live workspace.
"""
import argparse,json
from pathlib import Path
from tempfile import TemporaryDirectory
from agentqa.dashboard.jobs import Workspace
from agentqa.release.inventory import ROOT,unseal,read_object
from agentqa.release.store import ReleaseStore,PrepareRequest,ApproveRequest,ExportRequest
from agentqa.deployment.store import DeploymentStore,RehearseRequest
from agentqa.performance.store import PerformanceStore
from agentqa.security.store import SecurityStore
from agentqa.portfolio.evidence import REPORT_ID,build,verify_record
from agentqa.qa.evidence import seal,write_json

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",default="runs/portfolio-demo/summary.json")
    args=parser.parse_args()
    out=Path(args.output)
    if out.exists():parser.error("Choose a fresh output path")
    with TemporaryDirectory(prefix="agentqa-portfolio-") as temp:
        w=Workspace(Path(temp)/"workspace",ROOT/"reports")
        try:
            releases=ReleaseStore(w)
            d=releases.prepare(PrepareRequest(report_id=REPORT_ID))
            cid=d["candidate"]["candidate_id"]
            a=releases.approve(cid,ApproveRequest(reviewer="Simulated portfolio verification reviewer",candidate_hash=d["candidate_hash"],candidate_zip_sha256=d["candidate_zip_sha256"]))
            e=releases.export(cid,ExportRequest(approval_hash=a["approval_hash"]))
            req=RehearseRequest(candidate_id=cid,approval_hash=a["approval_hash"],approved_zip_sha256=e["export"]["sha256"])
            labs={}
            for name,lab in (("deployment",DeploymentStore(w,releases)),("performance",PerformanceStore(w,releases)),("security",SecurityStore(w,releases))):
                print("Running "+name+" against "+cid,flush=True)
                r=lab.run(req)
                if r!=lab.detail(r["run_id"]):raise ValueError("Persisted lab evidence mismatch")
                labs[name]=r
            result=build(d["candidate"],a["approval"],e["export"]["sha256"],labs)
            out.parent.mkdir(parents=True,exist_ok=True)
            write_json(out,seal(result))
            assert verify_record(unseal(read_object(out)))==result
            print(json.dumps(result["result"],indent=2))
            return 0 if result["result"]["status"]=="PASS" else 2
        finally:w.close()

if __name__=="__main__":raise SystemExit(main())
