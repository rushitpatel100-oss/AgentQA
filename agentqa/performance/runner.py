"""Real bounded HTTP load harness; no user-configurable host or executable."""
import shutil,time,http.client
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from zipfile import BadZipFile
from ..deployment.runner import Slot,verify_export
from ..dashboard.jobs import now
from ..qa.evidence import digest
from .scoring import policy,roster,observe,evaluate,verify_record

def run_phase(slot,phase,p):
    def one(item):
        seq,path=item;tick=time.monotonic()
        try:
            r=slot.get(path)
            return {"sequence":seq,"path":path,"code":r["code"],"latency_ms":r["ms"],"witness":observe(path,r),"error":None}
        except (OSError,http.client.HTTPException,ValueError,TypeError,KeyError) as e:
            return {"sequence":seq,"path":path,"code":None,"latency_ms":round((time.monotonic()-tick)*1000,3),"witness":{},"error":type(e).__name__}
    tick=time.monotonic()
    with ThreadPoolExecutor(max_workers=phase["workers"]) as executor:
        samples=list(executor.map(one,roster(phase,p)))
    return {"id":phase["id"],"workers":phase["workers"],"elapsed_ms":round((time.monotonic()-tick)*1000,3),"samples":samples}

def run_performance(path,candidate,approval,expected_sha,run_id):
    p=policy();runtime_id="DR-"+run_id[3:];started=now();tick=time.monotonic();phases=[];slot=None;error=None;cleanup=False
    c={k:candidate[k] for k in ("candidate_id","version","source_hash")}
    with TemporaryDirectory(prefix="agentqa-performance-") as tmp:
        try:
            archive=Path(tmp)/"approved.zip";shutil.copyfile(path,archive)
            verify_export(archive,candidate,approval,expected_sha)
            slot=Slot(tmp,"blue",archive,candidate,runtime_id);slot.start()
            for phase in p["phases"]:
                # Fault/recovery transitions occur only between cohorts, not during measured requests.
                slot.set_ready(not phase["degraded"])
                phases.append(run_phase(slot,phase,p))
        except (OSError,ValueError,KeyError,TypeError,AttributeError,RuntimeError,http.client.HTTPException,BadZipFile) as e:
            error=type(e).__name__+": "+str(e)[:200]
        finally:
            try:
                if slot:slot.stop()
                cleanup=slot is None or slot.stopped()
            except Exception:
                cleanup=False;error="Runtime cleanup failed"
    result=evaluate(phases,c,runtime_id,cleanup,error,p)
    d={"format":"agentqa-performance-v1","run_id":run_id,"runtime_id":runtime_id,"candidate":c,
       "approved_zip_sha256":expected_sha,"policy_hash":digest(p),"policy":p,"started_at":started,
       "finished_at":now(),"duration_seconds":round(time.monotonic()-tick,3),"phases":phases,"cleanup":cleanup,
       "error":error,"result":result}
    return verify_record(d)
