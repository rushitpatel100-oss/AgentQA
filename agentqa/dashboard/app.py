"""Loopback-only FastAPI dashboard; no external targets or credential entry."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import FileResponse,JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from .. import __version__
from ..qa.cases import load_cases
from ..chaos.faults import load_plans
from .jobs import Workspace,JobRequest,PlanRequest,ReviewRequest
from .reports import report_view,report_detail
from .monitoring import snapshot
from .triage import analyze
from ..learning.store import LearningStore,GenerateRequest,ApprovalRequest,RunRequest,RetainRequest,PackRunRequest
from ..release.store import ReleaseStore,PrepareRequest,ApproveRequest,ExportRequest
from ..deployment.store import DeploymentStore,RehearseRequest
from ..performance.store import PerformanceStore
from ..security.boundary import boundary,harden
from ..security.store import SecurityStore
from ..portfolio.evidence import read_demo,REPORT_ID

STATIC=Path(__file__).resolve().parent/"static"

def create_dashboard(workspace="runs/dashboard",report_root="reports"):
    store=Workspace(workspace,report_root)
    learning=LearningStore(store)
    release=ReleaseStore(store)
    deployment=DeploymentStore(store,release)
    performance=PerformanceStore(store,release)
    security=SecurityStore(store,release)
    @asynccontextmanager
    async def lifespan(app):
        yield
        store.close()
    app=FastAPI(title="AgentQA local workbench",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.state.workspace=store
    @app.middleware("http")
    async def local_boundary(request:Request,call_next):
        denied=boundary(request)
        if denied is not None:return denied
        return harden(await call_next(request))
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):
        # Never echo arbitrary submitted values or detailed validator inputs.
        return harden(JSONResponse({"detail":"Request schema validation failed"},status_code=422))
    def guarded(fn,*args):
        try:return fn(*args)
        except (KeyError,FileNotFoundError):raise HTTPException(404,"Requested artifact or ID not found")
        except (ValueError,TypeError,OSError,AttributeError):raise HTTPException(422,"Invalid, unavailable or inconsistent local artifact/input")
    @app.get("/")
    def index():return FileResponse(STATIC/"index.html")
    @app.get("/api/config")
    def config():
        return {"version":__version__,"cases":[{"id":c.case_id,"title":c.title,"severity":c.severity,"rules":c.rules} for c in load_cases()],"faults":[p.model_dump() for p in load_plans()]}
    @app.get("/api/reports")
    def list_reports():
        return [{"id":r.id,"kind":r.kind,"label":r.label,"origin":r.origin} for r in store.reports()]
    @app.get("/api/reports/{rid}")
    def report(rid):return guarded(lambda:report_view(store.report(rid)))
    @app.get("/api/reports/{rid}/items/{item}")
    def detail(rid,item):return guarded(lambda:report_detail(store.report(rid),item))
    @app.get("/api/monitoring")
    def monitoring():return guarded(lambda:snapshot(store.reports()))
    @app.get("/api/triage/{rid}")
    def triage(rid):return guarded(lambda:analyze(store.report(rid)))
    @app.get("/api/learning/cycles")
    def learning_list():return guarded(learning.list)
    @app.post("/api/learning/cycles",status_code=201)
    def learning_generate(req:GenerateRequest):return guarded(learning.generate,req)
    @app.get("/api/learning/cycles/{cid}")
    def learning_detail(cid):return guarded(learning.detail,cid)
    @app.post("/api/learning/cycles/{cid}/approve")
    def learning_approve(cid,req:ApprovalRequest):return guarded(learning.approve,cid,req)
    @app.post("/api/learning/cycles/{cid}/run")
    def learning_run(cid,req:RunRequest):return guarded(learning.run,cid,req)
    @app.post("/api/learning/cycles/{cid}/retain")
    def learning_retain(cid,req:RetainRequest):return guarded(learning.retain,cid,req)
    @app.get("/api/learning/cycles/{cid}/runs/{rid}/items/{item}")
    def learning_evidence(cid,rid,item):return guarded(learning.evidence,cid,rid,item)
    @app.get("/api/learning/pack")
    def learning_pack():return guarded(learning.pack)
    @app.post("/api/learning/pack/run")
    def learning_pack_run(req:PackRunRequest):return guarded(learning.run_pack,req)
    @app.get("/api/releases")
    def release_list():return guarded(release.list)
    @app.get("/api/releases/assess/{rid}")
    def release_assess(rid):return guarded(release.assess,rid)
    @app.post("/api/releases",status_code=201)
    def release_prepare(req:PrepareRequest):return guarded(release.prepare,req)
    @app.get("/api/releases/{cid}")
    def release_detail(cid):return guarded(release.detail,cid)
    @app.post("/api/releases/{cid}/approve")
    def release_approve(cid,req:ApproveRequest):return guarded(release.approve,cid,req)
    @app.post("/api/releases/{cid}/export")
    def release_export(cid,req:ExportRequest):return guarded(release.export,cid,req)
    @app.get("/api/releases/{cid}/download/{kind}")
    def release_download(cid,kind):
        path=guarded(release.download,cid,kind)
        return FileResponse(path,media_type="application/zip",filename=cid+"-"+kind+".zip")
    @app.get("/api/portfolio")
    def portfolio():
        # The current source/CI eligibility is assessed separately from the bundled demo.
        # A stale or missing report cannot be shown as a current integrated pass.
        record=guarded(read_demo,store.report_root)
        report_present=any(r.id==REPORT_ID for r in store.reports())
        assessment=guarded(release.assess,REPORT_ID) if report_present else {"status":"UNAVAILABLE","reason":"Run current full strict CI"}
        status="UNAVAILABLE"
        if assessment["status"]=="ELIGIBLE" and record:
            status=record["result"]["status"] if record["candidate"]==assessment["candidate"] else "STALE"
        elif assessment["status"]=="BLOCKED":status="BLOCKED"
        return {"version":__version__,"report_id":REPORT_ID,"assessment":assessment,"integration_status":status,"demo":record}
    def lab_demo(kind,fallback):
        d=read_demo(store.report_root)
        if d:return {**d["labs"][kind],"demo":True,"demo_reviewer":d["review_scope"]}
        return fallback()
    @app.get("/api/deployments")
    def deployment_list():return guarded(deployment.list)
    @app.get("/api/deployments/demo")
    def deployment_demo():return guarded(lab_demo,"deployment",deployment.demo)
    @app.post("/api/deployments",status_code=201)
    def deployment_run(req:RehearseRequest):return guarded(deployment.run,req)
    @app.get("/api/deployments/{rid}")
    def deployment_detail(rid):return guarded(deployment.detail,rid)
    @app.get("/api/performance")
    def performance_list():return guarded(performance.list)
    @app.get("/api/performance/demo")
    def performance_demo():return guarded(lab_demo,"performance",performance.demo)
    @app.post("/api/performance",status_code=201)
    def performance_run(req:RehearseRequest):return guarded(performance.run,req)
    @app.get("/api/performance/{rid}")
    def performance_detail(rid):return guarded(performance.detail,rid)
    @app.get("/api/security")
    def security_list():return guarded(security.list)
    @app.get("/api/security/demo")
    def security_demo():return guarded(lab_demo,"security",security.demo)
    @app.post("/api/security",status_code=201)
    def security_run(req:RehearseRequest):return guarded(security.run,req)
    @app.get("/api/security/{rid}")
    def security_detail(rid):return guarded(security.detail,rid)
    @app.get("/api/jobs")
    def jobs():return store.list_jobs()
    @app.get("/api/jobs/{jid}")
    def job(jid):return guarded(store.job,jid)
    @app.post("/api/jobs",status_code=202)
    def start(req:JobRequest):return guarded(store.start,req)
    @app.get("/api/plans")
    def plans():return store.plans()
    @app.post("/api/plans",status_code=201)
    def plan(req:PlanRequest):return guarded(store.create_plan,req)
    @app.get("/api/plans/{pid}")
    def plan_detail(pid):return guarded(store.plan_detail,pid)
    @app.post("/api/plans/{pid}/review")
    def review(pid,req:ReviewRequest):return guarded(store.review,pid,req)
    app.mount("/static",StaticFiles(directory=STATIC),name="static")
    return app
