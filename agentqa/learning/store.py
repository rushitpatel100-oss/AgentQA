"""Persist exact sealed proposal, human review, executions and retained pack."""
from datetime import datetime,timezone
from pathlib import Path
from threading import RLock
from collections import Counter
import uuid
from pydantic import BaseModel,ConfigDict,Field
from ..dashboard.reports import read_json,safe_path,checked_envelope,safe_id
from ..dashboard.jobs import validate_id,atomic
from ..qa.evidence import digest,seal
from ..continuous.pipeline import source_digest
from .engine import compile_report,record,score_candidate,MAX_PACK,SCOPE

class Strict(BaseModel):
    model_config=ConfigDict(strict=True,extra="forbid")
class GenerateRequest(Strict):
    report_id:str=Field(min_length=1,max_length=128)
    budget:int=Field(default=8,ge=1,le=12)
class ApprovalRequest(Strict):
    plan_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    reviewer:str=Field(min_length=1,max_length=120)
    candidate_ids:list[str]=Field(min_length=1,max_length=12)
class RunRequest(Strict):
    plan_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
class RetainRequest(Strict):
    run_id:str=Field(pattern=r"^[a-f0-9]{32}$")
    result_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    candidate_ids:list[str]=Field(min_length=1,max_length=12)
class PackRunRequest(Strict):
    pack_hash:str=Field(pattern=r"^[a-f0-9]{64}$")

def now():return datetime.now(timezone.utc).isoformat()
def new_id():return uuid.uuid4().hex
def load(path):return checked_envelope(read_json(path))["payload"]
def write(path,data):atomic(path,seal(data))
def select_exact(candidates,ids):
    keys={c["candidate_id"]:c for c in candidates}
    if not ids or len(ids)!=len(set(ids)) or not set(ids)<=keys.keys():raise ValueError("Select distinct approved candidate IDs")
    return [keys[id] for id in ids]

class LearningStore:
    def __init__(self,workspace):
        self.workspace=workspace;self.root=safe_path(workspace.root,"learning")
        self.root.mkdir(exist_ok=True);self.cycles=safe_path(self.root,"cycles");self.cycles.mkdir(exist_ok=True)
        self.packruns=safe_path(self.root,"packruns");self.packruns.mkdir(exist_ok=True)
        self.lock=RLock()
    def cycle_path(self,id,*parts):return safe_path(self.cycles,validate_id(id),*parts)
    def run_path(self,id,run,*parts):return self.cycle_path(id,"runs",validate_id(run),*parts)
    def _plan(self,id):return load(self.cycle_path(id,"plan.json"))
    def _review(self,id,plan):
        path=self.cycle_path(id,"review.json")
        if not path.is_file():return None
        r=load(path)
        if r["cycle_id"]!=id or r["plan_hash"]!=digest(plan) or not r["reviewer"].strip():
            raise ValueError("Approval binding invalid")
        selected=select_exact(plan["candidates"],r["candidate_ids"])
        if r["candidate_hashes"]!={c["candidate_id"]:digest(c) for c in selected}:
            raise ValueError("Approved contents changed")
        return r
    def _revalidate(self,id,plan):
        report=self.workspace.report(plan["report_id"])
        fresh=compile_report(report,plan["budget"],plan["excluded_retained"])
        if fresh!=plan:raise ValueError("Source, report, or proposal changed. Generate and review a fresh cycle.")
        return self._review(id,plan)
    def generate(self,req):
        with self.lock:
            plan=compile_report(self.workspace.report(req.report_id),req.budget,[e["candidate_id"] for e in self._pack()["entries"]])
            id=new_id();self.cycle_path(id).mkdir();self.cycle_path(id,"runs").mkdir()
            write(self.cycle_path(id,"plan.json"),plan)
            return self.detail(id)
    def approve(self,id,req):
        with self.lock:
            plan=self._plan(id)
            if self._revalidate(id,plan) is not None or req.plan_hash!=digest(plan) or not req.reviewer.strip():raise ValueError("Approval invalid or already recorded")
            selected=select_exact(plan["candidates"],req.candidate_ids)
            r={"cycle_id":id,"plan_hash":digest(plan),"reviewer":req.reviewer.strip(),"candidate_ids":req.candidate_ids,
               "candidate_hashes":{c["candidate_id"]:digest(c) for c in selected},"approved_at":now()}
            write(self.cycle_path(id,"review.json"),r)
            return self.detail(id)
    def _runs(self,folder):
        rows=[]
        for p in folder.glob("*/summary.json"):
            try:
                id=validate_id(p.parent.name);s=load(safe_path(folder,id,"summary.json"))
                if s["run_id"]!=id:raise ValueError("Wrong result run")
                rows.append({"run_id":id,"finished_at":s["finished_at"],"counts":s["counts"],"gate":s["gate"],"result_hash":digest(s)})
            except (OSError,ValueError,TypeError,KeyError):continue
        return sorted(rows,key=lambda s:(s["finished_at"],s["run_id"]),reverse=True)
    def detail(self,id):
        p=self._plan(id);r=self._review(id,p)
        runs=self._runs(self.cycle_path(id,"runs"))
        latest=load(self.run_path(id,runs[0]["run_id"],"summary.json")) if runs else None
        return {"id":id,"plan":p,"plan_hash":digest(p),"review":r,"stale_source":p["source_hash"]!=source_digest()[0],
                "runs":runs,"latest":latest,"latest_hash":digest(latest) if latest else None}
    def list(self):
        rows=[]
        for path in self.cycles.glob("*/plan.json"):
            try:
                id=validate_id(path.parent.name);p=self._plan(id);r=self._review(id,p)
                rows.append({"id":id,"report_id":p["report_id"],"count":len(p["candidates"]),"approved":len(r["candidate_ids"]) if r else 0,"created":path.stat().st_mtime})
            except (OSError,ValueError,KeyError,TypeError):continue
        return sorted(rows,key=lambda r:r["created"],reverse=True)
    def _execute(self,folder,id,binding,candidates,source_hash):
        if not candidates or source_hash!=source_digest()[0]:raise ValueError("Execution requires approved current source")
        folder.mkdir(exist_ok=False);rows=[]
        for c in candidates:
            cid=safe_id(c["candidate_id"]);dest=safe_path(folder,cid);dest.mkdir()
            try:
                payload=record(c);result=score_candidate(c,payload)
                write(dest/"evidence.json",payload)
            except Exception as exc:
                result={"candidate_id":cid,"kind":c["definition"]["kind"],"target":c["definition"]["target"],"verdict":"INCONCLUSIVE",
                        "checks":{},"outcome":{"error_type":type(exc).__name__}}
            write(dest/"verdict.json",result);rows.append(result)
        unchanged=source_hash==source_digest()[0]
        counts=dict(Counter(r["verdict"] for r in rows))
        result={"run_id":id,"binding":binding,"source_hash":source_hash,"source_unchanged":unchanged,
                "scheduled":len(candidates),"candidate_ids":[c["candidate_id"] for c in candidates],"results":rows,"counts":counts,
                "gate":"PASS" if unchanged and counts.get("PASS",0)==len(candidates) else "BLOCKED","scope":SCOPE,"finished_at":now()}
        write(folder/"summary.json",result)
        return {"summary":result,"result_hash":digest(result)}
    def run(self,id,req):
        with self.lock:
            p=self._plan(id);r=self._revalidate(id,p)
            if not r or req.plan_hash!=digest(p):raise ValueError("Exact review required")
            candidates=select_exact(p["candidates"],r["candidate_ids"]);run=new_id()
            return self._execute(self.run_path(id,run),run,{"cycle_id":id,"plan_hash":digest(p),"review_hash":digest(r)},candidates,p["source_hash"])
    def _verify_run(self,id,run,plan,review):
        path=self.run_path(id,run);s=load(path/"summary.json")
        if (s["run_id"]!=run or s["binding"]!={"cycle_id":id,"plan_hash":digest(plan),"review_hash":digest(review)}
            or not s["source_unchanged"] or s["source_hash"]!=plan["source_hash"]):raise ValueError("Run not bound to review/source")
        expected=select_exact(plan["candidates"],review["candidate_ids"])
        if s["candidate_ids"]!=review["candidate_ids"] or s["scheduled"]!=len(expected):raise ValueError("Result roster mismatch")
        rows=[]
        for c in expected:
            folder=safe_path(path,safe_id(c["candidate_id"]))
            result=score_candidate(c,load(folder/"evidence.json"))
            if result!=load(folder/"verdict.json"):raise ValueError("Saved verdict mismatch")
            rows.append(result)
        counts=dict(Counter(r["verdict"] for r in rows));gate="PASS" if counts.get("PASS",0)==len(rows) else "BLOCKED"
        if rows!=s["results"] or counts!=s["counts"] or gate!=s["gate"]:raise ValueError("Saved aggregate mismatch")
        return s
    def _pack(self):
        path=safe_path(self.root,"pack.json")
        return load(path) if path.is_file() else {"entries":[]}
    def pack(self):
        p=self._pack();runs=self._runs(self.packruns)
        latest=load(safe_path(self.packruns,validate_id(runs[0]["run_id"]),"summary.json")) if runs else None
        return {"pack":p,"pack_hash":digest(p),"runs":runs,"latest":latest}
    def retain(self,id,req):
        with self.lock:
            p=self._plan(id);r=self._revalidate(id,p)
            if not r:raise ValueError("Approval required")
            s=self._verify_run(id,req.run_id,p,r)
            if digest(s)!=req.result_hash:raise ValueError("Result changed; reload")
            passed={x["candidate_id"] for x in s["results"] if x["verdict"]=="PASS"}
            chosen=select_exact(select_exact(p["candidates"],r["candidate_ids"]),req.candidate_ids)
            if not set(req.candidate_ids)<=passed:raise ValueError("Only verified passing regression tests may be retained")
            pack=self._pack();seen={e["candidate_id"] for e in pack["entries"]}
            for c in chosen:
                if c["candidate_id"] not in seen:
                    pack["entries"].append({"candidate_id":c["candidate_id"],"candidate":c,"cycle_id":id,"run_id":req.run_id,"result_hash":req.result_hash,"retained_at":now()});seen.add(c["candidate_id"])
            if len(pack["entries"])>MAX_PACK:raise ValueError("Pack capacity is 30 tests")
            write(safe_path(self.root,"pack.json"),pack)
            return self.pack()
    def run_pack(self,req):
        with self.lock:
            pack=self._pack()
            if digest(pack)!=req.pack_hash or not 0<len(pack["entries"])<=MAX_PACK:raise ValueError("Pack empty, changed or outside limit")
            candidates=[];seen=set();cache={};expected_source=None
            for e in pack["entries"]:
                id=e["cycle_id"];key=(id,e["run_id"])
                if key not in cache:
                    p=self._plan(id);r=self._revalidate(id,p)
                    if not r:raise ValueError("Retained approval unavailable")
                    s=self._verify_run(id,e["run_id"],p,r)
                    cache[key]=(p,r,s)
                p,r,s=cache[key]
                if expected_source is None:expected_source=p["source_hash"]
                if expected_source!=p["source_hash"]:raise ValueError("Mixed retained source versions")
                cid=e["candidate_id"];c=select_exact(select_exact(p["candidates"],r["candidate_ids"]),[cid])[0]
                if cid in seen or c!=e["candidate"] or digest(s)!=e["result_hash"] or not any(v["candidate_id"]==cid and v["verdict"]=="PASS" for v in s["results"]):
                    raise ValueError("Retained test provenance mismatch")
                seen.add(cid);candidates.append(c)
            run=new_id()
            return self._execute(safe_path(self.packruns,run),run,{"pack_hash":digest(pack)},candidates,expected_source)
    def evidence(self,id,run,cid):
        p=self._plan(id);r=self._review(id,p)
        if not r:raise ValueError("Not reviewed")
        c=select_exact(select_exact(p["candidates"],r["candidate_ids"]),[cid])[0]
        folder=self.run_path(id,run,safe_id(cid))
        data=load(folder/"evidence.json");v=score_candidate(c,data)
        if v!=load(folder/"verdict.json"):raise ValueError("Evidence replay mismatch")
        return {"verdict":v,"evidence":seal(data)}
