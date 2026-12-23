"""Simulated-review demonstration of the actual Phase 18 local HTTP workload."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from agentqa.dashboard.jobs import Workspace
from agentqa.release.store import ReleaseStore,PrepareRequest,ApproveRequest,ExportRequest
from agentqa.deployment.store import RehearseRequest
from agentqa.performance.store import PerformanceStore
from agentqa.release.inventory import ROOT
from agentqa.qa.evidence import seal,write_json

def main():
    with TemporaryDirectory(prefix="agentqa-performance-demo-") as tmp:
        w=Workspace(Path(tmp)/"workspace",ROOT/"reports")
        try:
            release=ReleaseStore(w);lab=PerformanceStore(w,release)
            d=release.prepare(PrepareRequest(report_id="archive-ci-phase20"));cid=d["candidate"]["candidate_id"]
            def reject(req):
                try:lab.run(req)
                except (ValueError,KeyError,FileNotFoundError):return True
                raise RuntimeError("Expected rejected precondition")
            assert reject(RehearseRequest(candidate_id=cid,approval_hash="0"*64,approved_zip_sha256="0"*64))
            a=release.approve(cid,ApproveRequest(reviewer="Simulated performance verification reviewer",candidate_hash=d["candidate_hash"],candidate_zip_sha256=d["candidate_zip_sha256"]))
            assert reject(RehearseRequest(candidate_id=cid,approval_hash=a["approval_hash"],approved_zip_sha256="0"*64))
            e=release.export(cid,ExportRequest(approval_hash=a["approval_hash"]))
            req=RehearseRequest(candidate_id=cid,approval_hash=a["approval_hash"],approved_zip_sha256=e["export"]["sha256"])
            result=lab.run(req)
            assert result==lab.detail(result["run_id"])
            result["demo"]=True
            result["demo_reviewer"]="Simulated reviewer, not live approval"
            result["precondition_rejections"]={"unapproved":True,"not_exported":True}
            out=ROOT/"runs/performance-demo";out.mkdir(parents=True,exist_ok=True)
            write_json(out/"summary.json",seal(result))
            print(json.dumps(result["result"],indent=2))
            return 0 if result["result"]["status"]=="PASS" else 2
        finally:w.close()
if __name__=="__main__":raise SystemExit(main())
