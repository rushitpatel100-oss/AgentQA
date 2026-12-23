"""Explicit local rehearsal of only a verified, approved workspace export."""
from pathlib import Path
from threading import Lock
from uuid import uuid4
import re
from pydantic import BaseModel,ConfigDict,Field
from ..dashboard.jobs import atomic
from ..dashboard.reports import safe_path
from ..qa.evidence import seal,digest
from ..release.inventory import unseal,read_object
from .runner import run_rehearsal

class RehearseRequest(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    candidate_id:str=Field(pattern=r"^RC-[a-f0-9]{20}$")
    approval_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    approved_zip_sha256:str=Field(pattern=r"^[a-f0-9]{64}$")

class DeploymentStore:
    def __init__(self,workspace,releases):
        self.workspace=workspace;self.releases=releases
        self.root=safe_path(workspace.root,"deployments");self.root.mkdir(exist_ok=True)
        self.lock=Lock()
    def path(self,rid):
        if not re.fullmatch(r"DR-[a-f0-9]{32}",rid):raise KeyError("Unknown rehearsal")
        return safe_path(self.root,rid+".json")
    def detail(self,rid):
        d=unseal(read_object(self.path(rid)))
        if d["run_id"]!=rid:raise ValueError("Rehearsal identity mismatch")
        return d
    def list(self):
        out=[]
        for p in self.root.glob("DR-*.json"):
            try:out.append(self.detail(p.stem))
            except (ValueError,KeyError,OSError,TypeError):continue
        return sorted(out,key=lambda x:x["started_at"],reverse=True)
    def demo(self):
        path=safe_path(self.workspace.report_root,"phase17_deployment_demo","summary.json")
        if not path.exists():return None
        return unseal(read_object(path))
    def run(self,req):
        if not self.lock.acquire(blocking=False):raise ValueError("A rehearsal is already running")
        try:
            # No public archive path, shell input, arbitrary endpoint or model.
            # Keep the release record locked while validating and snapshotting.
            with self.releases.lock:
                d=self.releases.detail(req.candidate_id)
                if d["status"]!="EXPORTED_LOCAL" or req.approval_hash!=d["approval_hash"] or req.approved_zip_sha256!=d["export"]["sha256"]:
                    raise ValueError("Exact approved export required")
                self.releases._revalidate(req.candidate_id,d)
                path=self.releases.download(req.candidate_id,"approved")
                rid="DR-"+uuid4().hex
                result=run_rehearsal(path,d["candidate"],d["approval"],req.approved_zip_sha256,rid)
            result["approval_hash"]=req.approval_hash
            atomic(self.path(rid),seal(result))
            return result
        finally:self.lock.release()
