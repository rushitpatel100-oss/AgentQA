"""Replay and cross-bind three local rehearsals to one strict CI candidate.

The envelope is integrity evidence, not a cryptographic signature or authorization.
Bundled review is simulated and never a live approval.
"""
import re
from .. import __version__
from ..qa.evidence import digest
from ..release.manager import STAGES
from ..release.inventory import read_object,unseal
from ..deployment.runner import CHECK_ROSTER
from ..performance.scoring import verify_record as verify_performance
from ..security.checks import verify_record as verify_security
from ..dashboard.reports import safe_path

REPORT_ID="archive-ci-phase20"
SCOPE="Same-candidate synthetic strict CI and isolated staging, HTTP performance and defensive security experiments. Simulated review only; no production authorization, live model inference or comprehensive security certification."

def require(ok,message):
    if not ok:raise ValueError(message)

def evaluate(record):
    c=record["candidate"];approval=record["approval"];sha=record["approved_zip_sha256"]
    require(c["version"]==__version__ and c["gate"]=="PASS" and tuple(x["id"] for x in c["stages"])==STAGES,"Strict current candidate required")
    require(c["candidate_id"]=="RC-"+digest({k:v for k,v in c.items() if k!="candidate_id"})[:20],"Candidate identity mismatch")
    require(approval["candidate_id"]==c["candidate_id"] and approval["candidate_hash"]==digest(c),"Approval identity mismatch")
    ah=digest(approval)
    require(re.fullmatch(r"[a-f0-9]{64}",sha) is not None,"Invalid export digest")
    labs=record["labs"];require(set(labs)=={"deployment","performance","security"},"Complete lab roster required")
    d=labs["deployment"];p=verify_performance(labs["performance"]);s=verify_security(labs["security"])
    for lab in (d,p,s):
        require(lab["approved_zip_sha256"]==sha and lab["approval_hash"]==ah,"Lab archive or approval differs")
    for lab in (d,s):
        require(lab["candidate_id"]==c["candidate_id"] and lab["version"]==c["version"],"Lab candidate differs")
    require(p["candidate"]=={k:c[k] for k in ("candidate_id","version","source_hash")},"Performance candidate differs")
    require(d["format"]=="agentqa-deployment-rehearsal-v1" and d["scheduled_checks"]==len(CHECK_ROSTER),"Deployment roster mismatch")
    rows=d["checks"];ids=[x["id"] for x in rows];passed=sum(x["status"]=="PASS" for x in rows)
    require(len(ids)==len(set(ids)) and set(ids)<=set(CHECK_ROSTER) and all(x["status"] in ("PASS","FAIL") for x in rows) and passed==d["passed_checks"],"Deployment counts mismatch")
    deploy_ok=(tuple(ids)==CHECK_ROSTER and passed==len(CHECK_ROSTER) and d["error"] is None and d["runtimes_remaining"]==0 and d["final_rehearsal_slot"]=="blue")
    require(d["gate"]==("PASS" if deploy_ok else "BLOCKED"),"Deployment gate mismatch")
    checks=[
        {"id":"strict_ci","status":c["gate"],"detail":str(len(c["stages"]))+" required stages"},
        {"id":"deployment","status":d["gate"],"detail":f'{d["passed_checks"]}/{d["scheduled_checks"]} checks'},
        {"id":"performance","status":p["result"]["status"],"detail":f'{p["result"]["total_attempts"]} HTTP attempts (warmup included)'},
        {"id":"security","status":s["result"]["status"],"detail":f'{s["result"]["passed_checks"]}/{s["result"]["scheduled_checks"]} checks'},
    ]
    blockers=[x["id"] for x in checks if x["status"]!="PASS"]
    return {"status":"BLOCKED" if blockers else "PASS","checks":checks,"blockers":blockers,"scope":SCOPE}

def build(candidate,approval,sha,labs):
    d={"format":"agentqa-portfolio-v1","candidate":candidate,"approval":approval,"approved_zip_sha256":sha,"labs":labs,
       "demo":True,"review_scope":"Simulated reviewer, not a live workspace approval"}
    d["result"]=evaluate(d)
    return verify_record(d)

def verify_record(d):
    require(d["format"]=="agentqa-portfolio-v1" and d["demo"] is True and d["review_scope"]=="Simulated reviewer, not a live workspace approval","Portfolio format or provenance mismatch")
    require(d["result"]==evaluate(d),"Portfolio result replay mismatch")
    return d

def read_demo(report_root):
    path=safe_path(report_root,"phase20_portfolio_demo","summary.json")
    return verify_record(unseal(read_object(path))) if path.is_file() else None
