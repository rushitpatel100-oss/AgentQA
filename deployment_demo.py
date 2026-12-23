"""Reproduce the deployment rehearsal using a simulated reviewer in a disposable workspace."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from agentqa.dashboard.jobs import Workspace
from agentqa.release.store import ReleaseStore,PrepareRequest,ApproveRequest,ExportRequest
from agentqa.deployment.store import DeploymentStore,RehearseRequest
from agentqa.release.inventory import ROOT
from agentqa.qa.evidence import seal,write_json

def main():
    with TemporaryDirectory(prefix="agentqa-deployment-demo-") as tmp:
        w=Workspace(Path(tmp)/"workspace",ROOT/"reports")
        try:
            releases=ReleaseStore(w);deployments=DeploymentStore(w,releases)
            d=releases.prepare(PrepareRequest(report_id="archive-ci-phase20"));cid=d["candidate"]["candidate_id"]
            def rejected(req):
                try:deployments.run(req)
                except (ValueError,KeyError,FileNotFoundError):return True
                raise RuntimeError("Expected deployment rejection")
            req=RehearseRequest(candidate_id=cid,approval_hash="0"*64,approved_zip_sha256="0"*64)
            assert rejected(req)
            reviewed=releases.approve(cid,ApproveRequest(reviewer="Simulated deployment verification reviewer",candidate_hash=d["candidate_hash"],candidate_zip_sha256=d["candidate_zip_sha256"]))
            assert rejected(RehearseRequest(candidate_id=cid,approval_hash=reviewed["approval_hash"],approved_zip_sha256="0"*64))
            exported=releases.export(cid,ExportRequest(approval_hash=reviewed["approval_hash"]))
            assert rejected(RehearseRequest(candidate_id=cid,approval_hash="0"*64,approved_zip_sha256=exported["export"]["sha256"]))
            result=deployments.run(RehearseRequest(candidate_id=cid,approval_hash=reviewed["approval_hash"],approved_zip_sha256=exported["export"]["sha256"]))
            assert result==deployments.detail(result["run_id"])
            result["demo"]=True
            result["demo_reviewer"]="Simulated reviewer; not a live release approval"
            result["precondition_rejections"]={"unapproved":True,"approved_but_not_exported":True,"wrong_approval":True}
            out=ROOT/"runs/deployment-demo";out.mkdir(parents=True,exist_ok=True)
            write_json(out/"summary.json",seal(result));print(json.dumps(result,indent=2))
            return 0 if result["gate"]=="PASS" else 2
        finally:w.close()
if __name__=="__main__":raise SystemExit(main())
