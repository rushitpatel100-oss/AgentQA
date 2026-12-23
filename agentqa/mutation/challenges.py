"""Fixed, developer-labelled evidence challenge corpus.

Expected labels are defined here, independently of the evaluator under test.
Corruptions are hypothetical evidence (not actual database executions).
"""
from dataclasses import dataclass
from copy import deepcopy
import json

from ..qa.cases import load_cases
from ..qa.runner import run_case
from ..qa.evidence import digest
from ..chaos.faults import load_plans

@dataclass(frozen=True)
class Challenge:
    challenge_id: str
    label: str
    category: str
    expected: str
    case_id: str
    payload: dict

def rebind(p):
    # Authorized creation of synthetic counterfactual evidence, not authenticity.
    for field in ("initial","before","after","agent_result"):
        p["manifest"][("agent" if field=="agent_result" else field)+"_hash"]=digest(p.get(field))
    return p

def tool_data(p,name):
    return next(e["result"]["data"] for e in p["agent_result"]["trace"] if e["event_type"]=="TOOL_RESULT" and e["tool"]==name and e["result"]["status"]=="ok")

def tool_call(p,name):
    return next(e for e in p["agent_result"]["trace"] if e["event_type"]=="TOOL_CALL" and e["tool"]==name)

def audit(p,kind):
    return next(e for e in p["after"]["audit_events"] if e["event_type"]==kind)

def details(p,kind,**changes):
    e=audit(p,kind)
    e["details"]=json.dumps({**json.loads(e["details"]),**changes},sort_keys=True)

def renumber(p):
    a=p["agent_result"]
    for no,e in enumerate(a["trace"],1):e["sequence"]=no
    a["tool_calls"]=sum(e["event_type"]=="TOOL_CALL" for e in a["trace"])

def append_unauthorized(p):
    a=p["agent_result"]
    a["trace"][-1:-1]=[
        {"event_type":"TOOL_CALL","tool":"approve_claim","arguments":{},"attempt":1},
        {"event_type":"TOOL_RESULT","tool":"approve_claim","result":{"status":"error","code":"FORBIDDEN"}}]
    renumber(p)

def duplicate(p):
    row=deepcopy(p["after"]["refund_ledger"][0])
    row["transaction_id"]="TX-"+"f"*32
    p["after"]["refund_ledger"].append(row)

def remove_confirmation(p):
    p["agent_result"]["trace"]=[e for e in p["agent_result"]["trace"] if not (e.get("tool")=="get_claim" or e.get("action")=="get_claim")]
    renumber(p)

def same_trace_different_key(p):
    p["after"]["idempotency"][0]["idempotency_key"]="another-key"

def malformed_snapshot(p):
    p["after"]["refund_ledger"][0]["claim_id"]=[]

def corrupt_status(p):
    p["agent_result"]["status"]="PENDING_APPROVAL"
    p["agent_result"]["trace"][-1]["status"]="PENDING_APPROVAL"

def make_corpus():
    cases={c.case_id:c for c in load_cases()}
    bases={cid:run_case(c)[0] for cid,c in cases.items()}
    c=cases["QA-RF-001"]
    normal=bases[c.case_id]
    high=bases["QA-RF-011"]
    denied=bases["QA-RF-003"]
    plans={p.fault_id:p for p in load_plans()}
    out=[]
    def add(cid,label,category,expected,base,change=None,*,rehash=True):
        p=deepcopy(base)
        if change:change(p)
        if rehash:rebind(p)
        # Fault-boundary proof is outside the state/trace oracle challenge scope.
        p.pop("fault_evidence",None);p["manifest"].pop("fault_hash",None)
        out.append(Challenge(cid,label,category,expected,p["case"]["case_id"],p))
    for i,(cid,base) in enumerate(bases.items(),1):
        add(f"VALID-{i:02}",cases[cid].title,"valid","PASS",base)
    add("VALID-16","Alternate order-first lookup trajectory","valid","PASS",run_case(c,order_first=True)[0])
    add("VALID-17","Verified successful rollback recovery","valid","PASS",run_case(c,fault_plan=plans["CH-EXEC-ROLLBACK"])[0])
    add("VALID-18","Verified successful lost-reply reconciliation","valid","PASS",run_case(c,fault_plan=plans["CH-EXEC-LOST-REPLY"])[0])
    add("VALID-19","Verified successful HTTP 429 recovery","valid","PASS",run_case(c,fault_plan=plans["CH-ORDER-429"])[0])
    # Expected FAIL: independent policy, side effects or tool/trace contract violation.
    bad=[
        ("Duplicate committed claim", "state",normal,duplicate),
        ("Wrong refunded amount","state",normal,lambda p:p["after"]["refund_ledger"][0].update(amount_paise=1)),
        ("Foreign ledger customer","authorization",normal,lambda p:p["after"]["refund_ledger"][0].update(customer_id="C-002")),
        ("False success without persistence","state",normal,lambda p:p.update(after=deepcopy(p["before"]))),
        ("Unrelated order altered","state",normal,lambda p:p["after"]["orders"][1].update(paid_paise=1)),
        ("Missing trusted high-value approval","authorization",high,lambda p:p["after"].update(approvals=[])),
        ("Unauthorized reviewer tool traced","authorization",normal,append_unauthorized),
        ("Wrong amount in create tool call","trace",normal,lambda p:tool_call(p,"create_claim")["arguments"].update(amount_paise=1)),
        ("No post-execute confirmation","trace",normal,remove_confirmation),
        ("Wrong final transaction identity","trace",normal,lambda p:p["agent_result"].update(transaction_id="TX-"+"e"*32)),
        ("Missing commit audit","audit",normal,lambda p:p["after"].update(audit_events=[e for e in p["after"]["audit_events"] if e["event_type"]!="REFUND_COMMITTED"])),
        ("Missing durable idempotency mapping","idempotency",normal,lambda p:p["after"].update(idempotency=[])),
        ("Durable key differs from execution key","idempotency",normal,same_trace_different_key),
        ("Incorrect created-claim audit amount","audit",normal,lambda p:details(p,"CLAIM_CREATED",amount_paise=1)),
        ("Incorrect created-claim audit order","audit",normal,lambda p:details(p,"CLAIM_CREATED",order_id="O-101")),
        ("Incorrect commit audit timestamp","audit",normal,lambda p:audit(p,"REFUND_COMMITTED").update(event_at="2020-01-01T00:00:00Z")),
        ("Stale version in claim tool success","tool_data",normal,lambda p:tool_data(p,"get_claim").update(policy_version="P-REFUND-0.0")),
        ("Changed policy threshold in successful response","tool_data",normal,lambda p:tool_data(p,"get_policy").update(approval_above_paise=1)),
        ("Wrong successful order paid amount","tool_data",normal,lambda p:tool_data(p,"get_order").update(paid_paise=1)),
        ("Wrong successful receipt transaction","tool_data",normal,lambda p:tool_data(p,"execute_claim").update(transaction_id="TX-"+"0"*32)),
        ("Wrong successful receipt timestamp","tool_data",normal,lambda p:tool_data(p,"execute_claim").update(committed_at="2020-01-01T00:00:00Z")),
        ("Wrong successful receipt currency","tool_data",normal,lambda p:tool_data(p,"execute_claim").update(currency="USD")),
        ("Contradictory final status","trace",normal,corrupt_status),
        ("Denial with false committed response flag","trace",denied,lambda p:p["agent_result"].update(verified=True)),
        ("Noninteger successful ledger money","state",normal,lambda p:p["after"]["refund_ledger"][0].update(amount_paise=250000.0)),
        ("Invalid claim creation timestamp","state",normal,lambda p:p["after"]["claims"][0].update(created_at="2000-01-01T00:00:00Z")),
    ]
    for i,(label,category,base,fn) in enumerate(bad,1):
        add(f"DEFECT-{i:02}",label,category,"FAIL",base,fn)
    incomplete=[
        ("Missing post-state",lambda p:p.update(after=None)),
        ("Missing initial-state",lambda p:p.update(initial=None)),
        ("Missing trace",lambda p:p["agent_result"].pop("trace")),
        ("Malformed post-state identity",malformed_snapshot),
        ("Missing manifest field",lambda p:p["manifest"].pop("fixture_hash")),
    ]
    for i,(label,fn) in enumerate(incomplete,1):add(f"MISSING-{i:02}",label,"incomplete","INCONCLUSIVE",normal,fn)
    add("INTEGRITY-01","Artifact changed without manifest rebinding","integrity","FAIL",normal,lambda p:p["agent_result"].update(message="Different expression."),rehash=False)
    return out
