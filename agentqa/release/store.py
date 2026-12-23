"""Workspace-local candidate lifecycle with exact review and export binding."""
from pathlib import Path
from threading import RLock
from datetime import datetime,timezone
import re,shutil
from pydantic import BaseModel,ConfigDict,Field
from ..dashboard.reports import safe_path
from ..dashboard.jobs import atomic
from ..qa.evidence import seal,digest
from .inventory import read_object,unseal,file_hash
from ..security.scan import require_clean
from .manager import verified_report,candidate_for,build_bundle,verify_bundle,SCOPE

class Strict(BaseModel):model_config=ConfigDict(extra="forbid",strict=True)
class PrepareRequest(Strict):report_id:str=Field(min_length=1,max_length=128)
class ApproveRequest(Strict):
    candidate_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    candidate_zip_sha256:str=Field(pattern=r"^[a-f0-9]{64}$")
    reviewer:str=Field(min_length=1,max_length=120)
class ExportRequest(Strict):
    approval_hash:str=Field(pattern=r"^[a-f0-9]{64}$")

def now():return datetime.now(timezone.utc).isoformat()

class ReleaseStore:
    def __init__(self,workspace):
        self.workspace=workspace;self.root=safe_path(workspace.root,"releases");self.root.mkdir(exist_ok=True)
        self.lock=RLock()
    def path(self,cid,*parts):
        if not re.fullmatch(r"RC-[a-f0-9]{20}",cid):raise KeyError("Unknown release candidate")
        return safe_path(self.root,cid,*parts)
    def write(self,path,obj):atomic(path,seal(obj))
    def read(self,path):return unseal(read_object(path))
    def assess(self,rid):
        r=self.workspace.report(rid)
        if r.kind!="ci":raise ValueError("Choose a CI report")
        try:
            v=verified_report(r.path);c=candidate_for(v)
            return {"status":"ELIGIBLE","report_id":rid,"candidate":c,"candidate_hash":digest(c)}
        except OSError:
            return {"status":"BLOCKED","report_id":rid,"reason":"Required artifact unavailable"}
        except (ValueError,KeyError,TypeError,AttributeError) as exc:
            return {"status":"BLOCKED","report_id":rid,"reason":str(exc)}
    def _binding(self,cid):
        b=self.read(self.path(cid,"candidate.json"));c=b["candidate"]
        if c["candidate_id"]!=cid or b["candidate_hash"]!=digest(c):raise ValueError("Candidate binding mismatch")
        return b
    def _approval(self,cid,b):
        p=self.path(cid,"approval.json")
        if not p.exists():return None
        a=self.read(p)
        if a["candidate_id"]!=cid or a["candidate_hash"]!=b["candidate_hash"] or a["candidate_zip_sha256"]!=b["candidate_zip_sha256"] or a["scope"]!=SCOPE or not a["reviewer"].strip():raise ValueError("Approval binding mismatch")
        return a
    def _export(self,cid,a):
        path=self.path(cid,"export.json")
        if not path.exists():return None
        x=self.read(path)
        if not a or x["candidate_id"]!=cid or x["approval_hash"]!=digest(a):raise ValueError("Export binding mismatch")
        return x
    def detail(self,cid):
        b=self._binding(cid);a=self._approval(cid,b);x=self._export(cid,a)
        return {**b,"status":"EXPORTED_LOCAL" if x else "APPROVED" if a else "CANDIDATE_READY",
                "approval":a,"approval_hash":digest(a) if a else None,"export":x}
    def list(self):
        out=[]
        for p in self.root.glob("*/candidate.json"):
            try:out.append(self.detail(p.parent.name))
            except (OSError,ValueError,TypeError,KeyError):continue
        return sorted(out,key=lambda r:r["created_at"],reverse=True)
    def _revalidate(self,cid,b):
        r=self.workspace.report(b["report_id"]);v=verified_report(r.path)
        if candidate_for(v)!=b["candidate"] or file_hash(self.path(cid,"candidate.zip"))!=b["candidate_zip_sha256"]:raise ValueError("Source, evidence or package changed")
        return r,v
    def prepare(self,req):
        with self.lock:
            r=self.workspace.report(req.report_id)
            if r.kind!="ci":raise ValueError("Choose a CI report")
            v=verified_report(r.path);c=candidate_for(v);cid=c["candidate_id"]
            if self.path(cid,"candidate.json").is_file():
                b=self._binding(cid);self._revalidate(cid,b);return self.detail(cid)
            self.path(cid).mkdir(exist_ok=False)
            try:
                out=self.path(cid,"candidate.zip");h=build_bundle(out,r.path,v,c)
                verified=verify_bundle(out)
                if verified["bundle_sha256"]!=h or verified["status"]!="UNAPPROVED_CANDIDATE":raise ValueError("Built candidate verification failed")
                self.write(self.path(cid,"candidate.json"),{"candidate":c,"candidate_hash":digest(c),"candidate_zip_sha256":h,"report_id":req.report_id,"created_at":now()})
            except Exception:
                shutil.rmtree(self.path(cid))
                raise
            return self.detail(cid)
    def approve(self,cid,req):
        with self.lock:
            b=self._binding(cid)
            if self._approval(cid,b) or not req.reviewer.strip() or req.candidate_hash!=b["candidate_hash"] or req.candidate_zip_sha256!=b["candidate_zip_sha256"]:raise ValueError("Exact unreviewed candidate and checksum required")
            self._revalidate(cid,b)
            require_clean("reviewer-label.txt",req.reviewer.encode("utf-8"))
            a={"candidate_id":cid,"candidate_hash":b["candidate_hash"],"candidate_zip_sha256":b["candidate_zip_sha256"],"reviewer":req.reviewer.strip(),"approved_at":now(),"scope":SCOPE}
            self.write(self.path(cid,"approval.json"),a)
            return self.detail(cid)
    def export(self,cid,req):
        with self.lock:
            b=self._binding(cid);a=self._approval(cid,b)
            if not a or digest(a)!=req.approval_hash:raise ValueError("Exact approval required")
            r,v=self._revalidate(cid,b);x=self._export(cid,a)
            if x:
                if file_hash(self.path(cid,"approved.zip"))!=x["sha256"]:raise ValueError("Export artifact changed")
                return self.detail(cid)
            out=self.path(cid,"approved.zip")
            if out.exists():raise ValueError("Unrecorded export exists; use a clean workspace")
            try:
                h=build_bundle(out,r.path,v,b["candidate"],a)
                check=verify_bundle(out)
                if check["bundle_sha256"]!=h or check["approval"]!=a:raise ValueError("Approved bundle verification failed")
                self.write(self.path(cid,"export.json"),{"candidate_id":cid,"approval_hash":digest(a),"sha256":h,"exported_at":now(),"scope":SCOPE})
            except Exception:
                out.unlink(missing_ok=True)
                raise
            return self.detail(cid)
    def download(self,cid,kind):
        b=self._binding(cid)
        if kind=="candidate":h=b["candidate_zip_sha256"];path=self.path(cid,"candidate.zip")
        elif kind=="approved":
            a=self._approval(cid,b);x=self._export(cid,a)
            if not x:raise KeyError("No approved export")
            h=x["sha256"];path=self.path(cid,"approved.zip")
        else:raise KeyError("Unknown artifact type")
        if file_hash(path)!=h:raise ValueError("Saved archive checksum changed")
        return path
