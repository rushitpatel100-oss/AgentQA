"""Local serialized, persisted background QA jobs and reviewed plan records."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from threading import RLock
from typing import Literal
import json,uuid,re

from pydantic import BaseModel,ConfigDict,Field,model_validator
from ..qa.cases import load_cases
from ..chaos.faults import load_plans
from ..qa.evidence import digest,write_json
from ..planner.planning import propose, Plan, Review, make_review, approved_candidates, DEFAULT_SOURCE
from .reports import Report,archives,safe_path,read_json,gate_value

class Strict(BaseModel):model_config=ConfigDict(extra="forbid",strict=True)
class JobRequest(Strict):
    kind:Literal["qa","chaos","mutation","planner","workflows","adversarial"]
    family:Literal["tool_output","selector","identity","memory"]|None=None
    selector:Literal["basic","resilient"]|None=None
    case_id:str|None=None
    faults:list[str]|None=Field(default=None,max_length=30)
    plan_id:str|None=None
    @model_validator(mode="after")
    def check_scope(self):
        if self.kind!="adversarial" and self.family is not None:raise ValueError("Family only applies to adversarial lab")
        if self.kind!="qa" and self.selector is not None:raise ValueError("Selector only applies to QA suite")
        if self.kind not in ("qa","chaos") and self.case_id is not None:raise ValueError("Case only applies to QA/chaos")
        if self.kind!="chaos" and self.faults is not None:raise ValueError("Fault selection requires chaos")
        if self.kind=="chaos" and self.faults is not None and (not self.faults or len(set(self.faults))!=len(self.faults)):raise ValueError("Select distinct nonempty fault set")
        if (self.kind=="workflows")!=(self.plan_id is not None):raise ValueError("Reviewed plan ID required only for workflow runs")
        return self
class PlanRequest(Strict):
    budget:int=Field(default=12,ge=1,le=30)
    feedback:Literal["baseline","next"]="next"
class ReviewRequest(Strict):
    reviewer:str=Field(min_length=1,max_length=120)
    plan_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    candidate_ids:list[str]=Field(min_length=1,max_length=30)

def now():return datetime.now(timezone.utc).isoformat()
def atomic(path,data):
    p=Path(path);tmp=p.with_suffix(".tmp");write_json(tmp,data);tmp.replace(p)
def validate_id(i):
    if not isinstance(i,str) or not re.fullmatch(r"[a-f0-9]{32}",i):raise KeyError("Unknown ID")
    return i

class Workspace:
    def __init__(self,root,report_root):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.report_root=Path(report_root).resolve()
        self.jobs_dir=safe_path(self.root,"jobs");self.jobs_dir.mkdir(exist_ok=True)
        self.plans_dir=safe_path(self.root,"plans");self.plans_dir.mkdir(exist_ok=True)
        self.lock=RLock();self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="agentqa-dashboard")
        self.jobs={}
        for p in self.jobs_dir.glob("*/job.json"):
            try:
                i=validate_id(p.parent.name);d=read_json(safe_path(self.jobs_dir,i,"job.json"))
                if d["id"]!=i:continue
                if d["state"] in ("QUEUED","RUNNING"):
                    d.update(state="INTERRUPTED",finished_at=now(),error="Previous dashboard process stopped before job completed.")
                    atomic(p,d)
                self.jobs[i]=d
            except (ValueError,KeyError,OSError,TypeError):continue
    def close(self):
        self.pool.shutdown(wait=True,cancel_futures=False)
    def _planpath(self,i,*parts):return safe_path(self.plans_dir,validate_id(i),*parts)
    def _jobpath(self,i,*parts):return safe_path(self.jobs_dir,validate_id(i),*parts)
    def plan_detail(self,i):
        p=Plan.model_validate_json(self._planpath(i,"proposal.json").read_text())
        review_path=self._planpath(i,"review.json")
        r=Review.model_validate_json(review_path.read_text()) if review_path.exists() else None
        if r:approved_candidates(p,r)
        from ..planner.workflow import compile_workflow
        from dataclasses import asdict
        return {"id":i,"plan_hash":digest(p.model_dump()),"plan":p.model_dump(),"review":r.model_dump() if r else None,"steps":{c.candidate_id:[asdict(s) for s in compile_workflow(c)] for c in p.candidates}}
    def plans(self):
        result=[]
        for path in self.plans_dir.glob("*/proposal.json"):
            try:
                d=self.plan_detail(path.parent.name);p=d["plan"]
                result.append({"id":d["id"],"created_at":path.stat().st_mtime,"count":len(p["candidates"]),"reviewed":len(d["review"]["approved"]) if d["review"] else 0})
            except (ValueError,KeyError,OSError):continue
        return sorted(result,key=lambda r:r["created_at"],reverse=True)
    def create_plan(self,req):
        feedback=DEFAULT_SOURCE
        if req.feedback=="next":
            # Most recent successfully completed planner run with next feedback; otherwise archived Phase 6.
            with self.lock:
                candidates=[j for j in self.jobs.values() if j["kind"]=="planner" and j["state"]=="COMPLETED"]
                for job in sorted(candidates,key=lambda j:j.get("finished_at") or "",reverse=True):
                    p=self._jobpath(job["id"],"report","next_feedback.json")
                    if p.is_file():feedback=p;break
                else:feedback=safe_path(self.report_root,"phase6_planner","next_feedback.json")
            if not Path(feedback).is_file():raise ValueError("No completed planner feedback available; choose baseline")
        p=propose(feedback,budget=req.budget)
        i=uuid.uuid4().hex
        self._planpath(i).mkdir()
        write_json(self._planpath(i,"proposal.json"),p.model_dump())
        return self.plan_detail(i)
    def review(self,i,req):
        with self.lock:
            detail=self.plan_detail(i)
            if detail["review"] is not None:raise ValueError("Plan was already reviewed; generate a new plan")
            if detail["plan_hash"]!=req.plan_hash:raise ValueError("Proposal changed; reload before reviewing")
            plan=Plan.model_validate(detail["plan"])
            r=make_review(plan,req.candidate_ids,req.reviewer)
            atomic(self._planpath(i,"review.json"),r.model_dump())
            return self.plan_detail(i)
    def _update(self,i,**fields):
        with self.lock:
            self.jobs[i].update(fields)
            atomic(self._jobpath(i,"job.json"),self.jobs[i])
    def _inputs(self,req):
        cases=load_cases();by_case={c.case_id:c for c in cases}
        if req.case_id is not None and req.case_id not in by_case:raise ValueError("Unknown reviewed case")
        if req.kind=="qa":
            return [by_case[req.case_id]] if req.case_id else cases
        if req.kind=="chaos":
            all_plans=load_plans();by_plan={p.fault_id:p for p in all_plans}
            if req.faults is not None and not set(req.faults)<=by_plan.keys():raise ValueError("Unknown predefined fault")
            plans=[by_plan[x] for x in req.faults] if req.faults else all_plans
            return (by_case[req.case_id or "QA-RF-001"],plans)
        if req.kind=="adversarial":
            from ..adversarial.catalog import generate
            return generate(req.family)
        if req.kind=="workflows":
            d=self.plan_detail(req.plan_id)
            if not d["review"]:raise ValueError("Plan must be explicitly reviewed")
            p=Plan.model_validate(d["plan"]);r=Review.model_validate(d["review"])
            approved_candidates(p,r);return (p,r)
        return None
    def start(self,req):
        data=self._inputs(req)
        total={"mutation":68,"planner":29}.get(req.kind)
        if req.kind in ("qa","adversarial"):total=len(data)
        elif req.kind=="chaos":total=2*(len(data[1])+1)
        elif req.kind=="workflows":total=len(data[1].approved)
        with self.lock:
            if sum(j["state"] in ("QUEUED","RUNNING") for j in self.jobs.values())>=3:raise ValueError("Job queue full")
            i=uuid.uuid4().hex;self._jobpath(i).mkdir()
            d={"id":i,"kind":req.kind,"params":req.model_dump(),"state":"QUEUED","created_at":now(),"started_at":None,"finished_at":None,"units":total,"gate":None,"error":None}
            self.jobs[i]=d;atomic(self._jobpath(i,"job.json"),d)
            self.pool.submit(self._run,i,req,data)
        return self.job(i)
    def _run(self,i,req,data):
        self._update(i,state="RUNNING",started_at=now())
        out=self._jobpath(i,"report")
        try:
            if req.kind=="qa":
                from ..qa.runner import batch
                report=batch(data,out,req.selector or "resilient");gate=gate_value(report["gate"])
            elif req.kind=="chaos":
                from ..chaos.experiment import experiment
                report=experiment(data[0],data[1],out)
                gate={"status":"PASS" if all(x["gate"]=="PASS" for x in report["selectors"].values()) else "BLOCKED","scope":report["scope"]}
            elif req.kind=="mutation":
                from ..mutation.benchmark import run_benchmark
                report=run_benchmark(out);gate=gate_value(report["gate"])
            elif req.kind=="adversarial":
                from ..adversarial.runner import run_lab
                report=run_lab(out,req.family);gate=gate_value(report["gate"])
            elif req.kind=="planner":
                from ..planner.benchmark import demo
                report=demo(out);gate=gate_value(report["gate"])
            else:
                from ..planner.benchmark import run_workflows
                report=run_workflows(*data,out);gate=gate_value(report["gate"])
            self._update(i,state="COMPLETED",gate=gate,finished_at=now())
        except Exception as exc:
            self._update(i,state="ERROR",error=type(exc).__name__,finished_at=now())
    def job(self,i):
        with self.lock:
            if validate_id(i) not in self.jobs:raise KeyError("Unknown job")
            d=dict(self.jobs[i])
        p=self._jobpath(i,"report");kind=d["kind"]
        if kind in ("qa","workflows","adversarial"):count=len(list(p.glob("*/verdict.json")))
        elif kind=="chaos":count=len(list(p.glob("*/*/chaos_verdict.json")))
        elif kind=="mutation":count=len(list((p/"oracle").glob("*_current_verdict.json")))+len([x for x in (p/"source").glob("M-*.json") if re.fullmatch(r"M-[0-9]{2}",x.stem)])
        else:count=len(list((p/"workflows").glob("*/verdict.json")))+len([x for x in (p/"mutation_matrix").glob("M-*.json") if re.fullmatch(r"M-[0-9]{2}",x.stem)])
        d.update(completed_units=min(count,d["units"]),report_id="run-"+i if d["state"]=="COMPLETED" and (p/"summary.json").is_file() else None)
        return d
    def list_jobs(self):
        with self.lock:ids=sorted(self.jobs,key=lambda i:self.jobs[i]["created_at"],reverse=True)
        return [self.job(i) for i in ids]
    def reports(self):
        out=archives(self.report_root)
        for j in self.list_jobs():
            if not j["report_id"]:continue
            i=j["id"];p=self._jobpath(i,"report")
            out.append(Report(j["report_id"],j["kind"],f"Live {j['kind'].title()} · {i[:8]}",p,"live"))
            if j["kind"]=="planner" and (p/"mutation_matrix"/"summary.json").is_file():
                out.append(Report(j["report_id"]+"-expanded","expanded",f"Live combined mutation · {i[:8]}",safe_path(p,"mutation_matrix"),"live"))
        # Completed CLI continuous-QA reports, discovered only under the sibling runs/ci directory.
        # No dashboard endpoint starts a CI unit command, preventing recursive dashboard/unit runs.
        ci_root=self.root.parent/"ci"
        if ci_root.is_dir() and not ci_root.is_symlink():
            for path in sorted(ci_root.glob("ci-*"),key=lambda p:p.name,reverse=True):
                if not re.fullmatch(r"ci-[a-f0-9]{32}",path.name) or path.is_symlink():continue
                try:
                    summary=read_json(safe_path(ci_root,path.name,"summary.json"))
                    if summary.get("suite")!="AgentQA Continuous QA" or summary.get("profile") not in ("quick","full"):continue
                    # Show only completed runs with the expected companion artifacts.
                    if not all(safe_path(ci_root,path.name,x).is_file() for x in ("manifest.json","defects.json","report.md","junit.xml")):continue
                    out.append(Report("local-"+path.name,"ci",f"Local CI {summary['profile']} · {path.name[3:11]}",path,"live"))
                except (OSError,ValueError,KeyError,TypeError):continue
        # Explicitly completed CLI model benchmarks only; never launch a real provider from the web UI.
        model_root=self.root.parent/"modelbench"
        if model_root.is_dir() and not model_root.is_symlink():
            for path in sorted(model_root.glob("modelbench-*"),key=lambda p:p.name,reverse=True):
                if not re.fullmatch(r"modelbench-[a-f0-9]{32}",path.name) or path.is_symlink():continue
                try:
                    summary=read_json(safe_path(model_root,path.name,"summary.json"))
                    if summary.get("suite")!="AgentQA repeated local selector benchmark" or summary.get("source") not in ("mock","ollama"):continue
                    if not all(safe_path(model_root,path.name,x).is_file() for x in ("manifest.json","trials.csv","report.md","junit.xml")):continue
                    out.append(Report("local-"+path.name,"modelbench",f"Local {summary['source']} benchmark · {path.name[11:19]}",path,"live"))
                except (OSError,ValueError,KeyError,TypeError):continue
        return out
    def report(self,i):
        report=next((r for r in self.reports() if r.id==i),None)
        if report is None:raise KeyError("Unknown report")
        return report
