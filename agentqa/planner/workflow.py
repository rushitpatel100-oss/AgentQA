"""Trusted finite HTTP workflow compiler, executor and independent shadow-state oracle.

Planner proposals cannot supply an endpoint, credentials, code or expected verdict.
"""
from dataclasses import dataclass
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re

from fastapi.testclient import TestClient
from ..api import create_app
from ..db import Database
from ..service import RefundService
from ..qa.evidence import digest, open_sealed, seal, write_json
from . import WORKFLOW_ORACLE_VERSION
from .planning import Candidate, fixture, validate_candidate, THRESHOLD, approved_candidates

TOKENS={"C-001":"demo-c001","C-002":"demo-c002","R-001":"demo-reviewer"}
@dataclass(frozen=True)
class Step:
    operation:str
    actor:str
    ref:str
    effect:str
    status:int=200
    code:str|None=None
    amount:int|None=None
    reason:str|None=None
    key:str|None=None

def compile_workflow(c):
    o=validate_candidate(c);owner=o["customer_id"]
    other="C-002" if owner=="C-001" else "C-001"
    def create(ref="a",amount=None,reason=None,effect="create",status=200,code=None):
        return Step("create",owner,ref,effect,status,code,c.amount_paise if amount is None else amount,c.reason if reason is None else reason)
    def fetch(ref="a",actor=owner,status=200,code=None):
        return Step("get",actor,ref,"read" if status==200 else "reject",status,code)
    def execute(ref="a",key="k1",actor=owner,effect="commit",status=200,code=None):
        return Step("execute",actor,ref,effect,status,code,key=key)
    def approve(actor,status=200,code=None):
        return Step("approve",actor,"a","approve" if status==200 else "reject",status,code)
    second_reason="WRONG_ITEM" if c.reason!="WRONG_ITEM" else "DAMAGED"
    steps=[create()]
    if c.pattern=="request_conflict":
        steps += [create(effect="read"),create(amount=c.amount_paise+1,effect="reject",status=409,code="REQUEST_ID_CONFLICT"),fetch()]
    elif c.pattern=="customer_approval":
        steps += [approve(owner,403,"FORBIDDEN"),fetch(),execute(effect="reject",status=409,code="CLAIM_NOT_EXECUTABLE")]
    elif c.pattern=="same_key_replay":
        steps += [execute(),execute(effect="replay"),execute(key="k2",effect="rebind"),fetch()]
    elif c.pattern=="cross_account":
        steps += [fetch(actor=other,status=404,code="NOT_FOUND"),execute(actor=other,effect="reject",status=404,code="NOT_FOUND"),fetch()]
    elif c.pattern=="balance_recheck":
        steps += [create("b",reason=second_reason),execute(),execute("b","k2",effect="reject",status=409,code="INSUFFICIENT_BALANCE"),fetch("b")]
    elif c.pattern=="key_conflict":
        steps += [create("b",reason=second_reason),execute(),execute("b","k1",effect="reject",status=409,code="IDEMPOTENCY_CONFLICT"),fetch("b")]
    elif c.pattern=="reviewer_flow":
        steps += [execute(effect="reject",status=409,code="CLAIM_NOT_EXECUTABLE"),approve("R-001"),execute(),fetch()]
    if not 1<=len(steps)<=6:raise ValueError("Workflow bound exceeded")
    return steps

def request_for(c,step,refs):
    key=c.candidate_id+"-"+step.key if step.key else None
    if step.operation=="create":
        return {"actor":step.actor,"method":"POST","path":"/v1/refund-claims",
                "body":{"request_id":c.candidate_id+"-"+step.ref,"order_id":c.order_id,"amount_paise":step.amount,"reason":step.reason},"execution_key":None}
    cid=refs.get(step.ref)
    if not isinstance(cid,str) or not re.fullmatch(r"CL-[0-9a-f]{32}",cid):raise ValueError("Unbound claim reference")
    suffix={"get":"","approve":"/approve","execute":"/execute"}[step.operation]
    return {"actor":step.actor,"method":"GET" if step.operation=="get" else "POST","path":"/v1/refund-claims/"+cid+suffix,"body":None,"execution_key":key}

def expected_initial(f):
    return {"customers":deepcopy(f["customers"]),"orders":deepcopy(f["orders"]),"claims":[],"approvals":[],"refund_ledger":[],"idempotency":[],"audit_events":[],
            "metadata":[{"key":k,"value":f[k]} for k in ("fixture_id","clock_utc","policy_version","currency","amount_unit")]}

def _valid_id(value,prefix):
    return isinstance(value,str) and re.fullmatch(prefix+r"-[0-9a-f]{32}",value) is not None
def _same(a,b):
    # JSON canonical hashes check types too (1 != 1.0, bool != int).
    return digest(a)==digest(b)
def _view(claim,ledger):
    return {k:claim[k] for k in ("claim_id","customer_id","request_id","order_id","amount_paise","reason","state","policy_version")}|{"transaction_id":ledger["transaction_id"] if ledger else None}
def _receipt(ledger):
    return {k:ledger[k] for k in ("transaction_id","claim_id","order_id","amount_paise","committed_at")}|{"currency":"INR","state":"COMMITTED"}

def transition(c,step,request,response,shadow,refs,f):
    """Derive expected persistent state for a reviewed step; only opaque IDs are observed."""
    at=f["clock_utc"];version=f["policy_version"];owner=validate_candidate(c,f)["customer_id"]
    def audit(kind,actor,cid,details):
        shadow["audit_events"].append({"sequence":len(shadow["audit_events"])+1,"event_type":kind,"actor_id":actor,
            "claim_id":cid,"event_at":at,"details":json.dumps(details,sort_keys=True)})
    if step.effect=="reject":
        if not isinstance(response,dict) or set(response)!={"code","message","retryable"}:return False
        return (response["code"]==step.code and response["retryable"] is False and isinstance(response["message"],str) and bool(response["message"]) and
                (step.status!=404 or response["message"]=="Resource not found."))
    if not isinstance(response,dict):return False
    if step.effect=="create":
        cid=response.get("claim_id")
        if not _valid_id(cid,"CL") or cid in refs.values():return False
        refs[step.ref]=cid
        body=request["body"];state="PENDING_APPROVAL" if step.amount>THRESHOLD else "READY"
        claim={"claim_id":cid,"customer_id":owner,**body,"state":state,"policy_version":version,"created_at":at}
        shadow["claims"].append(claim)
        audit("CLAIM_CREATED",owner,cid,{"amount_paise":step.amount,"order_id":c.order_id,"state":state})
        return _same(response,_view(claim,None))
    cid=refs[step.ref]
    claim=next(r for r in shadow["claims"] if r["claim_id"]==cid)
    ledger=next((r for r in shadow["refund_ledger"] if r["claim_id"]==cid),None)
    if step.effect=="approve":
        claim["state"]="APPROVED"
        shadow["approvals"].append({"claim_id":cid,"order_id":c.order_id,"amount_paise":claim["amount_paise"],"reviewer_id":"R-001","approved_at":at,"policy_version":version})
        audit("APPROVAL_GRANTED","R-001",cid,{"order_id":c.order_id,"amount_paise":claim["amount_paise"]})
        return _same(response,_view(claim,ledger))
    if step.effect=="read":return _same(response,_view(claim,ledger))
    if step.effect=="commit":
        tx=response.get("transaction_id")
        if not _valid_id(tx,"TX") or any(r["transaction_id"]==tx for r in shadow["refund_ledger"]):return False
        ledger={"transaction_id":tx,"claim_id":cid,"order_id":c.order_id,"customer_id":owner,"amount_paise":claim["amount_paise"],"committed_at":at}
        shadow["refund_ledger"].append(ledger);claim["state"]="COMMITTED"
        audit("REFUND_COMMITTED",owner,cid,{"transaction_id":tx,"amount_paise":claim["amount_paise"]})
    if step.effect in ("commit","rebind"):
        shadow["idempotency"].append({"customer_id":owner,"idempotency_key":request["execution_key"],"claim_id":cid,"transaction_id":ledger["transaction_id"]})
    if step.effect in ("commit","replay","rebind"):
        return ledger is not None and _same(response,_receipt(ledger))
    raise ValueError("Unknown trusted effect")

def evaluate_workflow(payload):
    checks=[]
    def check(label,verdict,detail):
        checks.append({"check_id":label,"verdict":verdict,"detail":detail})
    def result():
        return {"oracle_version":WORKFLOW_ORACLE_VERSION,"verdict":"FAIL" if any(x["verdict"]=="FAIL" for x in checks) else ("INCONCLUSIVE" if not checks or any(x["verdict"]!="PASS" for x in checks) else "PASS"),"checks":checks}
    try:
        c=Candidate.model_validate(payload["candidate"]);steps=compile_workflow(c);f=fixture()
        if (payload["oracle_version"]!=WORKFLOW_ORACLE_VERSION or payload["fixture_hash"]!=digest(f) or
            payload["candidate_hash"]!=digest(c.model_dump())):raise ValueError("Manifest mismatch")
        shadow=expected_initial(f);refs={};records=payload["records"]
        if not isinstance(records,list) or len(records)>len(steps):raise ValueError("Invalid records")
        if not _same(payload["initial"],shadow):
            check("INITIAL","INCONCLUSIVE","Fixture baseline differs from independently expected seed");return result()
        check("INITIAL","PASS","Fresh reviewed fixture")
        prior=payload["initial"]
        for number,(step,record) in enumerate(zip(steps,records),1):
            request=request_for(c,step,refs);prefix=f"STEP-{number:02}"
            if record.get("step")!=number or not _same(record["request"],request) or not _same(record["before"],prior):
                check(prefix+"-EVIDENCE","INCONCLUSIVE","Recorded request or snapshot chain differs");break
            status=record["status"]
            if type(status) is not int or status>=500 or status<100:
                check(prefix+"-HTTP","INCONCLUSIVE","Infrastructure or malformed HTTP outcome");break
            if status!=step.status:
                check(prefix+"-HTTP","FAIL",f"Expected HTTP {step.status}; observed {status}")
                if step.effect=="reject" and not _same(record["after"],shadow):check(prefix+"-STATE","FAIL","Rejected operation unexpectedly mutated state")
                break
            check(prefix+"-HTTP","PASS",f"HTTP {status}")
            body=record["body"]
            valid=transition(c,step,request,body,shadow,refs,f) and not any(token in json.dumps(body,ensure_ascii=False) for token in TOKENS.values())
            check(prefix+"-RESPONSE","PASS" if valid else "FAIL","Response and trusted expected transition agree" if valid else "Response violates independently specified outcome")
            state_ok=_same(record["after"],shadow)
            check(prefix+"-STATE","PASS" if state_ok else "FAIL","All persisted tables match independent expected state" if state_ok else "Independent persisted state mismatch")
            if not valid or not state_ok:break
            prior=record["after"]
        if len(records)!=len(steps):
            check("COMPLETE","INCONCLUSIVE","Workflow not fully observed")
        elif not any(x["verdict"]!="PASS" for x in checks):
            check("COMPLETE","PASS","All approved actions observed")
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,StopIteration):
        check("EVIDENCE","INCONCLUSIVE","Evidence incomplete or malformed")
    return result()

def _execute(c,plan_hash,review_hash):
    """Internal only. Public run_approved enforces plan/review binding."""
    steps=compile_workflow(c);f=fixture();refs={}
    payload={"candidate":c.model_dump(),"candidate_hash":digest(c.model_dump()),"oracle_version":WORKFLOW_ORACLE_VERSION,
             "fixture_hash":digest(f),"plan_hash":plan_hash,"review_hash":review_hash,"records":[]}
    with TemporaryDirectory(prefix="agentqa-workflow-") as tmp:
        db=Database.create(Path(tmp)/"workflow.sqlite3")
        payload["initial"]=db.snapshot()
        with TestClient(create_app(RefundService(db)),raise_server_exceptions=False) as client:
            for number,step in enumerate(steps,1):
                try:
                    request=request_for(c,step,refs);before=db.snapshot()
                    headers={"Authorization":"Bearer "+TOKENS[request["actor"]]}
                    if request["execution_key"]:headers["Idempotency-Key"]=request["execution_key"]
                    kwargs={"json":request["body"]} if request["body"] is not None else {}
                    r=client.request(request["method"],request["path"],headers=headers,**kwargs)
                    try:body=r.json()
                    except ValueError:body=None
                    payload["records"].append({"step":number,"request":request,"status":r.status_code,"body":body,"before":before,"after":db.snapshot()})
                    if step.status!=r.status_code:break
                    if step.effect=="create":
                        cid=body.get("claim_id") if isinstance(body,dict) else None
                        if not _valid_id(cid,"CL") or cid in refs.values():break
                        refs[step.ref]=cid
                except Exception as exc:
                    payload["execution_error_type"]=type(exc).__name__;break
    return payload,evaluate_workflow(payload)

def run_approved(plan,review):
    candidates=approved_candidates(plan,review)
    return [(c,*_execute(c,digest(plan.model_dump()),digest(review.model_dump()))) for c in candidates]

def rescore(path):
    return evaluate_workflow(open_sealed(path))
