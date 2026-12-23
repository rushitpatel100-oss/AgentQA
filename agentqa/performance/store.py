"""Persist independently replayed performance evidence from approved workspace exports."""
from threading import Lock
from uuid import uuid4
import re
from ..dashboard.jobs import atomic
from ..dashboard.reports import safe_path
from ..qa.evidence import seal
from ..release.inventory import unseal,read_object
from ..deployment.store import RehearseRequest
from .runner import run_performance
from .scoring import verify_record

class PerformanceStore:
    def __init__(self,workspace,releases):
        self.workspace=workspace;self.releases=releases
        self.root=safe_path(workspace.root,"performance");self.root.mkdir(exist_ok=True)
        self.lock=Lock()
    def path(self,rid):
        if not re.fullmatch(r"PF-[a-f0-9]{32}",rid):raise KeyError("Unknown performance run")
        return safe_path(self.root,rid+".json")
    def detail(self,rid):
        d=verify_record(unseal(read_object(self.path(rid))))
        if d["run_id"]!=rid:raise ValueError("Run identity mismatch")
        return d
    def list(self):
        # Summary-only index; detailed samples are retrieved on demand.
        out=[]
        for p in self.root.glob("PF-*.json"):
            try:
                d=self.detail(p.stem)
                out.append({k:d[k] for k in ("run_id","candidate","started_at","finished_at","result","duration_seconds")})
            except (OSError,KeyError,ValueError,TypeError,AttributeError):continue
        return sorted(out,key=lambda d:d["started_at"],reverse=True)
    def demo(self):
        p=safe_path(self.workspace.report_root,"phase18_performance_demo","summary.json")
        return verify_record(unseal(read_object(p)),expected_version="0.19.0") if p.exists() else None
    def run(self,req:RehearseRequest):
        if not self.lock.acquire(blocking=False):raise ValueError("A performance run is already active")
        try:
            with self.releases.lock:
                d=self.releases.detail(req.candidate_id)
                if d["status"]!="EXPORTED_LOCAL" or req.approval_hash!=d["approval_hash"] or req.approved_zip_sha256!=d["export"]["sha256"]:
                    raise ValueError("Exact approved export required")
                self.releases._revalidate(req.candidate_id,d)
                path=self.releases.download(req.candidate_id,"approved")
                rid="PF-"+uuid4().hex
                result=run_performance(path,d["candidate"],d["approval"],req.approved_zip_sha256,rid)
            result["approval_hash"]=req.approval_hash
            atomic(self.path(rid),seal(result))
            return result
        finally:self.lock.release()
