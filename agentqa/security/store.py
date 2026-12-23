"""Persist only sealed replay-scored security experiments on exact approved exports."""
from threading import Lock
from uuid import uuid4
import re
from ..dashboard.jobs import atomic
from ..dashboard.reports import safe_path
from ..qa.evidence import seal
from ..release.inventory import unseal,read_object
from ..deployment.store import RehearseRequest
from .runner import run_security
from .checks import verify_record

class SecurityStore:
    def __init__(self,workspace,releases):
        self.workspace=workspace;self.releases=releases;self.root=safe_path(workspace.root,"security");self.root.mkdir(exist_ok=True);self.lock=Lock()
    def path(self,rid):
        if not re.fullmatch(r"SR-[a-f0-9]{32}",rid):raise KeyError("Unknown security run")
        return safe_path(self.root,rid+".json")
    def detail(self,rid):
        d=verify_record(unseal(read_object(self.path(rid))))
        if d["run_id"]!=rid:raise ValueError("Security run mismatch")
        return d
    def list(self):
        out=[]
        for p in self.root.glob("SR-*.json"):
            try:out.append(self.detail(p.stem))
            except (ValueError,KeyError,OSError,TypeError,AttributeError):continue
        return sorted(out,key=lambda x:x["started_at"],reverse=True)
    def demo(self):
        path=safe_path(self.workspace.report_root,"phase19_security_demo","summary.json")
        return verify_record(unseal(read_object(path))) if path.exists() else None
    def run(self,req:RehearseRequest):
        if not self.lock.acquire(blocking=False):raise ValueError("Security experiment already active")
        try:
            with self.releases.lock:
                d=self.releases.detail(req.candidate_id)
                if d["status"]!="EXPORTED_LOCAL" or req.approval_hash!=d["approval_hash"] or req.approved_zip_sha256!=d["export"]["sha256"]:
                    raise ValueError("Exact approved export required")
                self.releases._revalidate(req.candidate_id,d)
                path=self.releases.download(req.candidate_id,"approved")
                rid="SR-"+uuid4().hex
                result=run_security(path,d["candidate"],d["approval"],req.approved_zip_sha256,rid)
            result["approval_hash"]=req.approval_hash
            atomic(self.path(rid),seal(result))
            return result
        finally:self.lock.release()
