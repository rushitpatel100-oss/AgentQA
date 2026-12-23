"""Actual controlled Phase 19 verification with a simulated reviewer."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from agentqa.dashboard.jobs import Workspace
from agentqa.release.store import ReleaseStore,PrepareRequest,ApproveRequest,ExportRequest
from agentqa.deployment.store import RehearseRequest
from agentqa.security.store import SecurityStore
from agentqa.release.inventory import ROOT
from agentqa.qa.evidence import seal,write_json

def main():
    with TemporaryDirectory(prefix="agentqa-security-demo-") as tmp:
        w=Workspace(Path(tmp)/"workspace",ROOT/"reports")
        try:
            release=ReleaseStore(w);lab=SecurityStore(w,release)
            d=release.prepare(PrepareRequest(report_id="archive-ci-phase20"));cid=d["candidate"]["candidate_id"]
            a=release.approve(cid,ApproveRequest(reviewer="Simulated security verification reviewer",candidate_hash=d["candidate_hash"],candidate_zip_sha256=d["candidate_zip_sha256"]))
            e=release.export(cid,ExportRequest(approval_hash=a["approval_hash"]))
            r=lab.run(RehearseRequest(candidate_id=cid,approval_hash=a["approval_hash"],approved_zip_sha256=e["export"]["sha256"]))
            assert r==lab.detail(r["run_id"])
            r["demo"]=True;r["demo_reviewer"]="Simulated reviewer, not live approval"
            out=ROOT/"runs/security-demo";out.mkdir(parents=True,exist_ok=True)
            write_json(out/"summary.json",seal(r));print(json.dumps(r["result"],indent=2))
            return 0 if r["result"]["status"]=="PASS" else 2
        finally:w.close()
if __name__=="__main__":raise SystemExit(main())
