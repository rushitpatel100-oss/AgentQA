"""Isolated release lifecycle demonstration. The reviewer is simulated."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from agentqa.dashboard.jobs import Workspace
from agentqa.release.store import ReleaseStore,PrepareRequest,ApproveRequest,ExportRequest
from agentqa.release.manager import verified_report,build_bundle,verify_bundle
from agentqa.release.inventory import ROOT,file_hash
from agentqa.qa.evidence import write_json

def main():
    rid="archive-ci-phase20";report=ROOT/"reports/phase20_ci_full"
    with TemporaryDirectory(prefix="agentqa-release-demo-") as tmp:
        w=Workspace(Path(tmp)/"workspace",ROOT/"reports")
        try:
            store=ReleaseStore(w)
            assert store.assess("archive-ci-phase15")["status"]=="BLOCKED"
            assert store.assess(rid)["status"]=="ELIGIBLE"
            d=store.prepare(PrepareRequest(report_id=rid));c=d["candidate"];cid=c["candidate_id"]
            assert d["status"]=="CANDIDATE_READY"
            def reject(fn):
                try:fn()
                except (ValueError,KeyError,FileNotFoundError):return True
                raise AssertionError("Required rejection did not occur")
            early=reject(lambda:store.export(cid,ExportRequest(approval_hash="0"*64)))
            wrong=reject(lambda:store.approve(cid,ApproveRequest(reviewer="Simulated reviewer",candidate_hash="0"*64,candidate_zip_sha256=d["candidate_zip_sha256"])))
            path=store.download(cid,"candidate");v=verify_bundle(path)
            assert v["status"]=="UNAPPROVED_CANDIDATE"
            second=Path(tmp)/"second.zip"
            build_bundle(second,report,verified_report(report),c)
            assert file_hash(second)==file_hash(path)==d["candidate_zip_sha256"]
            reviewed=store.approve(cid,ApproveRequest(reviewer="Simulated reviewer (verification fixture)",candidate_hash=d["candidate_hash"],candidate_zip_sha256=d["candidate_zip_sha256"]))
            assert reviewed["status"]=="APPROVED"
            rejected=reject(lambda:store.export(cid,ExportRequest(approval_hash="0"*64)))
            exported=store.export(cid,ExportRequest(approval_hash=reviewed["approval_hash"]))
            approved=store.download(cid,"approved");av=verify_bundle(approved)
            assert av["status"]=="APPROVED_LOCAL_EXPORT" and av["approval"]==reviewed["approval"]
            with approved.open("ab") as f:f.write(b"changed")
            tamper=reject(lambda:store.download(cid,"approved"))
            result={"scope":"Simulated local review and packaging, not deployment or a signed authorization.",
                    "old_report_blocked":True,"export_before_approval_blocked":early,"wrong_candidate_hash_blocked":wrong,
                    "wrong_approval_hash_blocked":rejected,"tampered_download_blocked":tamper,"deterministic_rebuild":True,
                    "candidate_verification":v,"approved_verification":av,"approval_hash":reviewed["approval_hash"],"export":exported["export"]}
            out=ROOT/"runs/release-demo";out.mkdir(parents=True,exist_ok=True)
            write_json(out/"demo_summary.json",result);print(json.dumps(result,indent=2))
        finally:w.close()
if __name__=="__main__":main()
