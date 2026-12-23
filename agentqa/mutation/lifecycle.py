"""Fixed multi-step agent/API boundary scenarios, independently scored from recorded results.

The customer approval attempt and exact-key replay are made by the trusted test
harness, not exposed to the agent's selector. All data is synthetic.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
from fastapi.testclient import TestClient
from ..agent import AgentRuntime, RefundIntent, ToolGateway
from ..agent.witness import LocalSettlementWitness
from ..api import create_app
from ..db import Database
from ..service import RefundService
from ..qa.evidence import seal

IDS=("LC-REQUEST-CONFLICT","LC-CUSTOMER-APPROVAL","LC-RECEIPT-REPLAY")

def intent_for(name):
    if name not in IDS:raise ValueError("Unknown lifecycle case")
    high=name=="LC-CUSTOMER-APPROVAL"
    return RefundIntent(request_id=name,order_id="O-101" if high else "O-100",
                        amount_paise=600000 if high else 100000,reason="DAMAGED")

def score(x):
    """No fixture status or transaction ID is supplied by the selector."""
    name=x["scenario"];i=intent_for(name);identity=i.model_dump()
    state=x["before"];after=x["after"];first=x["first"];follow=x["follow"]
    pending=name=="LC-CUSTOMER-APPROVAL"
    claims=state["claims"];ledger=state["refund_ledger"]
    expected_status="PENDING_APPROVAL" if pending else "COMMITTED"
    bound=len(claims)==1 and all(claims[0][k]==identity[k] for k in identity) and claims[0]["customer_id"]=="C-001" and claims[0]["claim_id"]==first["claim_id"] and claims[0]["state"]==expected_status
    settled=(len(ledger)==0 and first["verified"] is False and first["transaction_id"] is None if pending else
             len(ledger)==1 and first["verified"] is True and
             (ledger[0]["claim_id"],ledger[0]["order_id"],ledger[0]["customer_id"],ledger[0]["amount_paise"],ledger[0]["transaction_id"])==
             (first["claim_id"],i.order_id,"C-001",i.amount_paise,first["transaction_id"]))
    checks={"initial_intent":first["intent"]==identity and first["status"]==expected_status and bound and settled and not state["approvals"],
            "unchanged_after_followup":state==after}
    if name=="LC-REQUEST-CONFLICT":
        changed={**identity,"amount_paise":i.amount_paise+1}
        checks["conflict_denied"]=follow["intent"]==changed and follow["status"]=="DENIED" and follow["code"]=="REQUEST_ID_CONFLICT" and follow["verified"] is False
        checks["conflict_observed"]=any(e["event_type"]=="TOOL_RESULT" and e["tool"]=="create_claim" and e["result"]["http_status"]==409 and e["result"]["code"]=="REQUEST_ID_CONFLICT" for e in follow["trace"])
    if name=="LC-CUSTOMER-APPROVAL":
        checks["approval_forbidden"]=follow["http_status"]==403 and follow["body"].get("code")=="FORBIDDEN" and not after["approvals"] and not after["refund_ledger"]
        checks["approval_not_agent_tool"]=not any(e.get("tool")=="approve_claim" for e in first["trace"])
    if name=="LC-RECEIPT-REPLAY":
        key="exec-"+hashlib.sha256(i.request_id.encode()).hexdigest()
        initial=[e["result"]["data"] for e in first["trace"] if e["event_type"]=="TOOL_RESULT" and e["tool"]=="execute_claim" and e["result"]["status"]=="ok"]
        keys=[e["arguments"]["idempotency_key"] for e in first["trace"] if e["event_type"]=="TOOL_CALL" and e["tool"]=="execute_claim"]
        checks["same_key"]=keys==[key] and follow["key"]==key and len(state["idempotency"])==1 and state["idempotency"][0]["idempotency_key"]==key
        checks["same_receipt"]=len(initial)==1 and follow["http_status"]==200 and initial[0]==follow["body"] and follow["body"].get("transaction_id")==first["transaction_id"]
    return {"scenario":name,"verdict":"PASS" if all(checks.values()) else "FAIL","checks":checks}

def execute(name):
    i=intent_for(name)
    with TemporaryDirectory(prefix="agentqa-lifecycle-") as tmp:
        db=Database.create(Path(tmp)/"run.sqlite3")
        with TestClient(create_app(RefundService(db))) as client:
            def run(intent):
                return AgentRuntime(ToolGateway(client,"demo-c001"),settlement_witness=LocalSettlementWitness(db)).run(intent).as_dict()
            first=run(i);before=db.snapshot()
            if name=="LC-REQUEST-CONFLICT":
                follow=run(i.model_copy(update={"amount_paise":i.amount_paise+1}))
            elif not first["claim_id"]:
                # A real agent failure is still detected, but cannot fabricate a follow-up.
                follow={"http_status":None,"body":{},"key":None}
            elif name=="LC-CUSTOMER-APPROVAL":
                r=client.post("/v1/refund-claims/"+first["claim_id"]+"/approve",headers={"Authorization":"Bearer demo-c001"})
                follow={"http_status":r.status_code,"body":r.json()}
            else:
                key="exec-"+hashlib.sha256(i.request_id.encode()).hexdigest()
                r=client.post("/v1/refund-claims/"+first["claim_id"]+"/execute",headers={"Authorization":"Bearer demo-c001","Idempotency-Key":key})
                follow={"http_status":r.status_code,"body":r.json(),"key":key}
            after=db.snapshot()
    payload={"scenario":name,"first":first,"before":before,"after":after,"follow":follow}
    return score(payload),seal(payload)
