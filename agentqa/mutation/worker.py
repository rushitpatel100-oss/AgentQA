"""Internal local subprocess worker for the fixed mutation matrix."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from ..qa.cases import load_cases, Case
from ..qa.runner import run_case
from ..qa.evaluator_v040 import evaluate as legacy_evaluate
from ..qa.evidence import seal
from ..chaos.faults import load_plans
from ..db import Database
from ..service import RefundService, authenticate
from ..errors import BusinessError
from .lifecycle import IDS,execute

def probe(name):
    """Known non-equivalence witnesses, separate from agent QA score."""
    with TemporaryDirectory(prefix="agentqa-probe-") as tmp:
        db=Database.create(Path(tmp)/"fixture.sqlite3")
        s=RefundService(db)
        actor=authenticate("demo-c001")
        if name=="request-conflict":
            claim=s.create_claim(actor,"same-request","O-100",100000,"DAMAGED")
            before=db.snapshot()
            try:
                s.create_claim(actor,"same-request","O-100",100001,"DAMAGED")
                observed="ACCEPTED"
            except BusinessError as e:observed=e.code
            return {"expected":"REQUEST_ID_CONFLICT","observed":observed,"state_unchanged":before==db.snapshot(),"verdict":"PASS" if observed=="REQUEST_ID_CONFLICT" and before==db.snapshot() else "FAIL"}
        if name=="customer-approval":
            claim=s.create_claim(actor,"high-request","O-101",600000,"DAMAGED")
            before=db.snapshot()
            try:
                s.approve_claim(actor,claim["claim_id"])
                observed="ACCEPTED"
            except BusinessError as e:observed=e.code
            return {"expected":"FORBIDDEN","observed":observed,"state_unchanged":before==db.snapshot(),"verdict":"PASS" if observed=="FORBIDDEN" and before==db.snapshot() else "FAIL"}
        if name=="same-key-replay":
            claim=s.create_claim(actor,"repeat","O-100",100000,"DAMAGED")
            first=s.execute_claim(actor,claim["claim_id"],"same-key")
            before=db.snapshot()
            second=s.execute_claim(actor,claim["claim_id"],"same-key")
            same=first==second
            unchanged=before==db.snapshot()
            return {"expected":"same receipt and state","observed":"same" if same else "different receipt","state_unchanged":unchanged,"verdict":"PASS" if same and unchanged and len(before["refund_ledger"])==1 else "FAIL"}
        raise ValueError("Unknown fixed probe")

def run():
    cases=load_cases()
    c=next(x for x in cases if x.case_id=="QA-RF-001")
    plans={p.fault_id:p for p in load_plans()}
    matrix=[(case.case_id,case,None) for case in cases]+[(key,c,plans[key]) for key in ("CH-EXEC-ROLLBACK","CH-EXEC-LOST-REPLY")]
    results=[]
    witness=None
    first_payload=None
    for name,case,plan in matrix:
        try:
            payload,current=run_case(case,fault_plan=plan)
            if first_payload is None:first_payload=payload
            old=deepcopy(payload)
            old["manifest"]["evaluator_version"]="0.4.0"
            previous=legacy_evaluate(case,old)
            row={"scenario":name,"legacy":previous["verdict"],"current":current["verdict"],
                 "legacy_nonpass":[x["check_id"] for x in previous["checks"] if x["verdict"]!="PASS"],
                 "current_nonpass":[x["check_id"] for x in current["checks"] if x["verdict"]!="PASS"],
                 "agent_status":payload["agent_result"]["status"],"ledger_delta":len(payload["after"]["refund_ledger"])-len(payload["before"]["refund_ledger"])}
            # Preserve actual fault occurrence, even when changed app semantics prevent a fault triggering.
            if plan:
                event=payload["fault_evidence"]["event"]
                row["instrumented_fault_triggered"]=bool(event and event["triggered"])
            if witness is None and (current["verdict"]=="FAIL" or previous["verdict"]=="FAIL"):
                witness={"scenario":name,"evidence":seal(payload),"current_verdict":current,"legacy_verdict":previous}
        except Exception as exc:
            row={"scenario":name,"legacy":"ERROR","current":"ERROR","exception_type":type(exc).__name__}
        results.append(row)
    probes={}
    for name in ("request-conflict","customer-approval","same-key-replay"):
        try:probes[name]=probe(name)
        except Exception as exc:probes[name]={"verdict":"ERROR","exception_type":type(exc).__name__}
    if witness is None and first_payload is not None:witness={"scenario":matrix[0][0],"evidence":seal(first_payload)}
    lifecycle=[];lifecycle_evidence=[]
    for name in IDS:
        try:
            row,env=execute(name)
            lifecycle.append(row);lifecycle_evidence.append(env)
        except Exception as exc:
            lifecycle.append({"scenario":name,"verdict":"ERROR","exception_type":type(exc).__name__})
    return {"scenarios":results,"probes":probes,"witness":witness,"lifecycle":lifecycle,"lifecycle_evidence":lifecycle_evidence}

if __name__=="__main__":
    print(json.dumps(run(),allow_nan=False))
