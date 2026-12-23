"""Bounded, subprocess-based blue/green staging and rollback rehearsal."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,BadZipFile
from contextlib import ExitStack
import http.client,json,os,shutil,socket,subprocess,sys,time
from ..qa.evidence import write_json
from ..release.inventory import file_hash
from ..release.manager import verify_bundle
from ..dashboard.jobs import atomic,now
from .runtime import config_for

SCOPE="Read-only loopback staging, same approved version in two isolated slots; routing pointer and rollback are rehearsal-only. No external traffic, real deployment, migration, model inference or production certification."
MAX_RESPONSE=2_000_000
START_TIMEOUT=25
CHECK_ROSTER=("approved_archive_verified",)+tuple(name+"_"+suffix for name in ("blue","green")
   for suffix in ("liveness","readiness","config","report","fresh_workspace","dashboard","static","write_denied","nonlocal_host_denied"))+(
   "slot_isolation","post_promotion_readiness","green_fault_liveness","green_fault_detected","rollback_target_ready",
   "rollback_blue_liveness","rollback_blue_readiness","rollback_workspace_unchanged","active_pointer_restored","runtime_cleanup")

def verify_export(path,candidate,approval,expected_sha):
    if file_hash(path)!=expected_sha:raise ValueError("Approved export digest mismatch")
    v=verify_bundle(path)
    if (v["status"]!="APPROVED_LOCAL_EXPORT" or v["bundle_sha256"]!=expected_sha
        or v["candidate"]!=candidate or v["approval"]!=approval):
        raise ValueError("Approved export binding mismatch")
    return v

def request(port,path,method="GET",headers=None,body=None):
    tick=time.monotonic();conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
    try:
        conn.request(method,path,body=body,headers=headers or {})
        r=conn.getresponse();raw=r.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:raise ValueError("HTTP body limit")
        content_type=r.getheader("Content-Type","")
        data=json.loads(raw) if "application/json" in content_type else raw.decode("utf-8",errors="replace")
        return {"code":r.status,"body":data,"content_type":content_type,"ms":round((time.monotonic()-tick)*1000,2)}
    finally:conn.close()

class Slot:
    def __init__(self,root,slot,archive,candidate,run_id):
        self.slot=slot;self.root=Path(root)/slot;self.root.mkdir();self.source=self.root/"source";self.source.mkdir()
        self.workspace=self.root/"workspace";self.config=self.root/"config.json";self.log=self.root/"runtime.log"
        self.proc=None;self.port=None;self.expected=config_for(run_id,slot,candidate)
        # Archive has been verified and copied to a private temporary path.
        with ZipFile(archive) as z:z.extractall(self.source)
        atomic(self.config,self.expected)
    def start(self):
        env={k:v for k,v in os.environ.items() if k in ("PATH","HOME","LANG","LC_ALL","TMPDIR","SYSTEMROOT")}
        env.update(PYTHONDONTWRITEBYTECODE="1",PYTHONUNBUFFERED="1",OLLAMA_NO_CLOUD="1")
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s,self.log.open("wb") as log:
            s.bind(("127.0.0.1",0));s.listen(128);self.port=s.getsockname()[1]
            self.proc=subprocess.Popen([sys.executable,"-m","agentqa.deployment.runtime","--fd",str(s.fileno()),
                "--config",str(self.config),"--workspace",str(self.workspace),"--run-id",self.expected["run_id"],"--slot",self.slot],
                cwd=self.source,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,pass_fds=(s.fileno(),))
        deadline=time.monotonic()+START_TIMEOUT
        while time.monotonic()<deadline:
            if self.proc.poll() is not None:raise RuntimeError("Staging process exited during startup: "+self.slot)
            try:
                r=self.get("/health/live")
                if r["code"]==200:return
            except (OSError,http.client.HTTPException,ValueError):pass
            time.sleep(.15)
        raise RuntimeError("Staging process startup timed out: "+self.slot)
    def get(self,path,method="GET",headers=None,body=None):return request(self.port,path,method,headers,body)
    def set_ready(self,value):atomic(self.config,{**self.expected,"accept_traffic":value})
    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=5)
    def stopped(self):return self.proc is None or self.proc.poll() is not None

def run_rehearsal(path,candidate,approval,expected_sha,run_id):
    tick=time.monotonic();started=now();checks=[];events=[];slots=[];active=None;failure=None
    def check(name,passed,observed,expected,ms=None):
        row={"id":name,"status":"PASS" if passed else "FAIL","observed":observed,"expected":expected}
        if ms is not None:row["latency_ms"]=ms
        checks.append(row)
        if not passed:raise RuntimeError("Failed check: "+name)
    def event(action,slot=None):events.append({"action":action,"slot":slot,"at":now()})
    def health(slot,route,code,status,name):
        r=slot.get(route);d=r["body"]
        ident={"slot":slot.slot,"run_id":run_id,"candidate_id":candidate["candidate_id"],"version":candidate["version"],"source_hash":candidate["source_hash"]}
        good=r["code"]==code and isinstance(d,dict) and d.get("status")==status and all(d.get(k)==v for k,v in ident.items())
        check(name,good,{"http":r["code"],"body":d},{"http":code,"status":status,**ident},r["ms"])
        return d
    def contract(slot):
        r=slot.get("/api/config");d=r["body"]
        check(slot.slot+"_config",r["code"]==200 and isinstance(d,dict) and d.get("version")==candidate["version"] and len(d.get("cases",[]))==15,
              {"http":r["code"],"version":d.get("version"),"case_count":len(d.get("cases",[]))},{"http":200,"version":candidate["version"],"case_count":15},r["ms"])
        r=slot.get("/api/reports");ids=[x["id"] for x in r["body"]] if isinstance(r["body"],list) else []
        check(slot.slot+"_report",r["code"]==200 and "archive-ci-phase20" in ids,{"http":r["code"],"current_report": "archive-ci-phase20" in ids},{"http":200,"current_report":True},r["ms"])
        r=slot.get("/api/jobs");check(slot.slot+"_fresh_workspace",r["code"]==200 and r["body"]==[],{"http":r["code"],"jobs":r["body"]},{"http":200,"jobs":[]},r["ms"])
        r=slot.get("/");check(slot.slot+"_dashboard",r["code"]==200 and "AgentQA" in r["body"] and "text/html" in r["content_type"],{"http":r["code"],"content_type":r["content_type"]},{"http":200,"content_type":"text/html"},r["ms"])
        r=slot.get("/static/app.js");check(slot.slot+"_static",r["code"]==200 and "deploymentPage" in r["body"],{"http":r["code"],"asset_loaded":"deploymentPage" in r["body"]},{"http":200,"asset_loaded":True},r["ms"])
        r=slot.get("/api/jobs","POST",{"X-AgentQA-Local":"1","Content-Type":"application/json"},'{"kind":"qa"}')
        check(slot.slot+"_write_denied",r["code"]==403 and r["body"].get("detail")=="Staging read-only",{"http":r["code"],"detail":r["body"].get("detail")},{"http":403,"detail":"Staging read-only"},r["ms"])
        r=slot.get("/api/config",headers={"Host":"example.invalid"})
        check(slot.slot+"_nonlocal_host_denied",r["code"]==403,{"http":r["code"]},{"http":403},r["ms"])
    with TemporaryDirectory(prefix="agentqa-staging-") as tmp:
        try:
            # Copy to an isolated file, then verify the exact bytes that will execute.
            archive=Path(tmp)/"approved.zip";shutil.copyfile(path,archive)
            v=verify_export(archive,candidate,approval,expected_sha)
            check("approved_archive_verified",True,{"sha256":v["bundle_sha256"],"status":v["status"],"members":v["members"]},{"sha256":expected_sha,"status":"APPROVED_LOCAL_EXPORT"})
            for name in ("blue","green"):
                slot=Slot(tmp,name,archive,candidate,run_id);slots.append(slot);slot.start()
                health(slot,"/health/live",200,"LIVE",name+"_liveness")
                health(slot,"/health/ready",200,"READY",name+"_readiness")
                contract(slot);event("SLOT_READY",name)
                if name=="blue":active="blue";event("BASELINE_ACTIVE",active)
            blue,green=slots
            check("slot_isolation",blue.port!=green.port and blue.workspace!=green.workspace and blue.proc.pid!=green.proc.pid,
                  {"distinct_ports":blue.port!=green.port,"distinct_workspaces":blue.workspace!=green.workspace,"distinct_processes":blue.proc.pid!=green.proc.pid},
                  {"distinct_ports":True,"distinct_workspaces":True,"distinct_processes":True})
            active="green";event("REHEARSAL_PROMOTION",active)
            health(green,"/health/ready",200,"READY","post_promotion_readiness")
            green.set_ready(False);event("INJECTED_READINESS_FAULT","green")
            health(green,"/health/live",200,"LIVE","green_fault_liveness")
            health(green,"/health/ready",503,"NOT_READY","green_fault_detected")
            health(blue,"/health/ready",200,"READY","rollback_target_ready")
            active="blue";event("REHEARSAL_ROLLBACK",active)
            health(blue,"/health/live",200,"LIVE","rollback_blue_liveness")
            health(blue,"/health/ready",200,"READY","rollback_blue_readiness")
            r=blue.get("/api/jobs");check("rollback_workspace_unchanged",r["code"]==200 and r["body"]==[],{"http":r["code"],"jobs":r["body"]},{"http":200,"jobs":[]},r["ms"])
            check("active_pointer_restored",active=="blue",active,"blue")
        except (OSError,ValueError,KeyError,TypeError,AttributeError,RuntimeError,http.client.HTTPException,BadZipFile) as exc:
            failure=type(exc).__name__+": "+str(exc)[:200];event("REHEARSAL_BLOCKED",active)
        finally:
            for slot in reversed(slots):
                try:slot.stop()
                except (OSError,subprocess.TimeoutExpired):failure="Runtime cleanup failed"
            remaining=sum(not slot.stopped() for slot in slots)
            checks.append({"id":"runtime_cleanup","status":"PASS" if remaining==0 else "FAIL","observed":{"running":remaining},"expected":{"running":0}})
            event("RUNTIMES_STOPPED" if remaining==0 else "CLEANUP_FAILED")
    # A partial/missing sequence cannot pass, even if every executed check passed.
    passed=failure is None and tuple(x["id"] for x in checks)==CHECK_ROSTER and all(x["status"]=="PASS" for x in checks)
    return {"format":"agentqa-deployment-rehearsal-v1","run_id":run_id,"candidate_id":candidate["candidate_id"],"version":candidate["version"],
            "approved_zip_sha256":expected_sha,"scope":SCOPE,"gate":"PASS" if passed else "BLOCKED","error":failure,
            "started_at":started,"finished_at":now(),"duration_seconds":round(time.monotonic()-tick,3),
            "checks":checks,"events":events,"final_rehearsal_slot":active,"runtimes_remaining":remaining,
            "passed_checks":sum(x["status"]=="PASS" for x in checks),"scheduled_checks":len(CHECK_ROSTER)}
