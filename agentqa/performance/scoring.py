"""Finite reviewed workload and replayable metric/decision arithmetic."""
from pathlib import Path
from math import ceil,isfinite
from ..qa.evidence import digest
from ..release.inventory import read_object
from .. import __version__

POLICY_PATH=Path(__file__).resolve().parents[1]/"data/performance_policy.json"
CURRENT_REPORT="archive-ci-phase20"
SCOPE="Bounded closed-loop local HTTP dashboard experiment on one read-only staging process. No external load, real model inference, open-loop arrival rate, production capacity or production SLO claim."
ROUTES=("/health/ready","/health/live","/api/config","/api/reports","/api/jobs","/static/app.js")
PHASES=(("warmup",12,1,False),("baseline",36,1,False),("load",144,8,False),("degraded",36,4,True),("recovery",36,4,False))

def policy():
    p=read_object(POLICY_PATH)
    required={"format","routes","phases","availability_bps","p95_ms_max","throughput_rps_min","semantic_correctness_bps"}
    if set(p)!=required or p["format"]!="agentqa-local-http-slo-v1" or tuple(p["routes"])!=ROUTES:
        raise ValueError("Invalid performance policy")
    if [(x["id"],x["requests"],x["workers"],x["degraded"]) for x in p["phases"]]!=list(PHASES):
        raise ValueError("Unreviewed workload")
    if (p["availability_bps"],p["p95_ms_max"],p["throughput_rps_min"],p["semantic_correctness_bps"])!=(9900,1000,5,10000):
        raise ValueError("Unreviewed SLO targets")
    return p

def roster(phase,p):
    return [(i,p["routes"][i%len(p["routes"])]) for i in range(phase["requests"])]

def percentile(values,q):
    if not values:return None
    if not 0<q<=100:raise ValueError("Invalid percentile")
    return sorted(values)[ceil(q*len(values)/100)-1]

def observe(path,r):
    """Project bounded live HTTP observations, never retain large payloads."""
    d=r["body"];w={}
    if path.startswith("/health/") and isinstance(d,dict):
        for k in ("status","slot","run_id","candidate_id","version","source_hash"):w[k]=d.get(k)
    elif path=="/api/config" and isinstance(d,dict):
        w={"version":d.get("version"),"case_count":len(d["cases"]) if isinstance(d.get("cases"),list) else None}
    elif path=="/api/reports" and isinstance(d,list):
        w={"current_report":any(isinstance(x,dict) and x.get("id")==CURRENT_REPORT for x in d)}
    elif path=="/api/jobs" and isinstance(d,list):
        w={"job_count":len(d)}
    elif path=="/static/app.js" and isinstance(d,str):
        w={"asset_loaded":"performancePage" in d,"javascript":"javascript" in r["content_type"].lower()}
    return w

def matches(row,candidate,runtime_id,degraded):
    path=row["path"];w=row["witness"];code=row["code"]
    if row["error"] is not None:return False
    expected=503 if degraded and path=="/health/ready" else 200
    if code!=expected:return False
    if path.startswith("/health/"):
        status="LIVE" if path.endswith("/live") else "NOT_READY" if expected==503 else "READY"
        return w=={"status":status,"slot":"blue","run_id":runtime_id,"candidate_id":candidate["candidate_id"],
                   "version":candidate["version"],"source_hash":candidate["source_hash"]}
    if path=="/api/config":return w=={"version":candidate["version"],"case_count":15}
    if path=="/api/reports":return w=={"current_report":True}
    if path=="/api/jobs":return w=={"job_count":0}
    if path=="/static/app.js":return w=={"asset_loaded":True,"javascript":True}
    return False

def score_phase(raw,phase,candidate,runtime_id,p):
    if set(raw)!={"id","workers","elapsed_ms","samples"} or raw["id"]!=phase["id"] or raw["workers"]!=phase["workers"]:
        raise ValueError("Phase identity mismatch")
    elapsed=raw["elapsed_ms"];samples=raw["samples"];n=phase["requests"]
    if not isinstance(elapsed,(int,float)) or isinstance(elapsed,bool) or not isfinite(elapsed) or elapsed<=0:
        raise ValueError("Invalid elapsed time")
    if not isinstance(samples,list) or len(samples)!=n:raise ValueError("Incomplete request roster")
    if [(r["sequence"],r["path"]) for r in samples]!=roster(phase,p):raise ValueError("Request roster mismatch")
    for r in samples:
        if set(r)!={"sequence","path","code","latency_ms","witness","error"} or type(r["sequence"]) is not int:
            raise ValueError("Invalid request record")
        latency=r["latency_ms"]
        if not isinstance(latency,(int,float)) or isinstance(latency,bool) or not isfinite(latency) or latency<0 or latency>elapsed+10:
            raise ValueError("Invalid latency")
        if not isinstance(r["witness"],dict) or not (r["code"] is None or type(r["code"]) is int and 100<=r["code"]<=599):
            raise ValueError("Invalid HTTP observation")
        if r["error"] is not None and (not isinstance(r["error"],str) or len(r["error"])>100):
            raise ValueError("Invalid transport failure")
    correct=sum(matches(r,candidate,runtime_id,phase["degraded"]) for r in samples)
    good=sum(matches(r,candidate,runtime_id,False) for r in samples)
    faults=sum(phase["degraded"] and r["path"]=="/health/ready" and matches(r,candidate,runtime_id,True) for r in samples)
    lat=[r["latency_ms"] for r in samples]
    budget=n*(10000-p["availability_bps"])//10000;bad=n-good
    p95=percentile(lat,95);rps=n*1000/elapsed
    blockers=[]
    if good*10000<n*p["availability_bps"]:blockers.append("AVAILABILITY")
    if p95>p["p95_ms_max"]:blockers.append("P95_LATENCY")
    if rps<p["throughput_rps_min"]:blockers.append("THROUGHPUT")
    if correct*10000<n*p["semantic_correctness_bps"]:blockers.append("SEMANTIC_CORRECTNESS")
    expected_faults=sum(path=="/health/ready" for _,path in roster(phase,p)) if phase["degraded"] else 0
    expected=correct==n and faults==expected_faults and blockers==(["AVAILABILITY"] if phase["degraded"] else [])
    return {"requests":n,"workers":phase["workers"],"elapsed_ms":round(elapsed,3),"available":good,
        "availability_pct":round(100*good/n,3),"semantic_matches":correct,"transport_errors":sum(r["error"] is not None for r in samples),
        "expected_fault_responses":expected_faults,"observed_fault_responses":faults,
        "http_503":sum(r["code"]==503 for r in samples),"errors":bad,"error_budget_allowed":budget,
        "error_budget_remaining":budget-bad,"throughput_rps":round(rps,3),
        "p50_ms":round(percentile(lat,50),3),"p95_ms":round(p95,3),"p99_ms":round(percentile(lat,99),3),
        "max_ms":round(max(lat),3),"slo_gate":"BLOCKED" if blockers else "PASS","slo_blockers":blockers,
        "experiment_gate":"PASS" if expected else "BLOCKED"}

def evaluate(raw_phases,candidate,runtime_id,cleanup,error,p):
    if len(raw_phases)>len(p["phases"]):raise ValueError("Unknown phases")
    results=[];blockers=[]
    for raw,phase in zip(raw_phases,p["phases"]):
        result=score_phase(raw,phase,candidate,runtime_id,p)
        results.append({"id":phase["id"],**result})
        if result["experiment_gate"]!="PASS":blockers.append(phase["id"].upper())
    if len(results)!=len(p["phases"]):blockers.append("INCOMPLETE_PHASES")
    if cleanup is not True:blockers.append("CLEANUP_UNVERIFIED")
    if error is not None:blockers.append("INFRASTRUCTURE_ERROR")
    return {"status":"BLOCKED" if blockers else "PASS","blockers":blockers,"phases":results,
            "total_attempts":sum(x["requests"] for x in results),"measured_attempts":sum(x["requests"] for x in results if x["id"]!="warmup"),
            "scope":SCOPE}

def verify_record(d,expected_version=__version__):
    p=policy()
    if d["format"]!="agentqa-performance-v1" or d["policy_hash"]!=digest(p) or d["policy"]!=p:raise ValueError("Performance policy mismatch")
    if d["runtime_id"]!="DR-"+d["run_id"][3:] or d["candidate"]["version"]!=expected_version:raise ValueError("Run/candidate version mismatch")
    if d["result"]!=evaluate(d["phases"],d["candidate"],d["runtime_id"],d["cleanup"],d["error"],p):
        raise ValueError("Performance replay mismatch")
    return d
