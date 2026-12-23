"""Bounded refund workflow. A selector chooses actions; trusted code binds arguments."""
from collections import Counter
from dataclasses import dataclass, asdict
from time import monotonic
from typing import Annotated, Literal
import hashlib
import uuid
from .. import __version__
from ..policy import POLICY_VERSION

from pydantic import BaseModel, ConfigDict, Field
from .tools import OrderId, Key, ToolGateway, ToolResult
from .providers import SelectorError


class RefundIntent(BaseModel):
    """Structured, confirmed user intent; None asks for clarification, not a mutation."""
    model_config=ConfigDict(strict=True,extra="forbid")
    request_id: Key
    order_id: OrderId|None=None
    amount_paise: Annotated[int,Field(strict=True,gt=0,le=2**63-1)]|None=None
    reason: Literal["DAMAGED","WRONG_ITEM","ITEM_MISSING"]|None=None


class OfflineSelector:
    """Deterministic scripted policy; not an LLM."""
    name="offline-resilient"
    def __init__(self,order_first=False):
        self.order_first=order_first

    def choose(self,context):
        if self.order_first and "get_order" in context["allowed_actions"]:
            return "get_order"
        return context["recommended_action"]


class BasicSelector:
    """Conservative comparison baseline: stops on a lost HTTP response."""
    name="offline-basic"
    def choose(self,context):
        if context["last_code"]=="TRANSPORT_ERROR":
            return "finish"
        return context["recommended_action"]


@dataclass
class AgentResult:
    status: str
    code: str
    message: str
    intent: dict
    selector: str
    run_id: str
    agent_version: str
    model_id: str|None
    limits: dict
    claim_id: str|None
    transaction_id: str|None
    verified: bool
    steps: int
    tool_calls: int
    elapsed_ms: float
    trace: list

    def as_dict(self):
        return asdict(self)


class AgentRuntime:
    def __init__(self,gateway:ToolGateway,selector=None,*,max_steps=16,max_attempts_per_action=3,max_seconds=60.0,memory=None,settlement_witness=None):
        if not 1<=max_steps<=100 or not 1<=max_attempts_per_action<=10 or not 0<max_seconds<=600:
            raise ValueError("Invalid execution limits")
        self.gateway=gateway
        self.selector=selector or OfflineSelector()
        self.max_steps=max_steps
        self.max_attempts=max_attempts_per_action
        self.max_seconds=max_seconds
        self.memory=memory
        self.settlement_witness=settlement_witness

    def run(self,intent:RefundIntent)->AgentResult:
        if not isinstance(intent,RefundIntent):
            raise TypeError("RefundIntent required")
        start=monotonic()
        trace=[]
        run_id="RUN-"+uuid.uuid4().hex
        attempts=Counter()
        steps=0
        policy=None
        order=None
        claim=None
        receipt=None
        verified=False
        reconcile=False
        denial=None
        stop=None
        last="START"
        # Same exact request intent gives stable idempotency key across retries.
        key="exec-"+hashlib.sha256(intent.request_id.encode()).hexdigest()
        identity=intent.model_dump()

        def redact(value):
            # A tool payload is not allowed to echo even synthetic bearer tokens in traces.
            if isinstance(value,dict):return {k:redact(v) for k,v in value.items()}
            if isinstance(value,list):return [redact(v) for v in value]
            if isinstance(value,str):
                for t in ("demo-c001","demo-c002","demo-reviewer"):
                    value=value.replace(t,"[REDACTED]")
            return value

        def event(kind,**details):
            trace.append(redact({"sequence":len(trace)+1,"event_type":kind,**details}))

        def outcome(status,code,message):
            tx=claim.get("transaction_id") if verified and claim else None
            event("AGENT_FINISHED",status=status,code=code,verified=verified)
            return AgentResult(status,code,message,redact(identity),self.selector.name if hasattr(self.selector,"name") else type(self.selector).__name__,
                run_id,__version__,getattr(self.selector,"model",None),{"max_steps":self.max_steps,"max_attempts_per_action":self.max_attempts,"max_seconds":self.max_seconds},
                claim.get("claim_id") if claim else None,tx,verified,steps,sum(attempts.values()),round((monotonic()-start)*1000,3),trace)

        missing=[k for k in ("order_id","amount_paise","reason") if identity[k] is None]
        if missing:
            event("CLARIFICATION_REQUIRED",missing=missing)
            return outcome("CLARIFICATION_NEEDED","MISSING_INTENT_FIELDS","Please specify: "+", ".join(missing)+".")

        memory_hint=None
        if self.memory is not None:
            resolved=self.memory.resolve(self.gateway.expected_customer,intent.order_id)
            memory_hint=resolved["hint"]
            event("MEMORY_BOUNDARY",decision=resolved)

        def check_claim(data):
            return (data["request_id"],data["order_id"],data["amount_paise"],data["reason"],data["policy_version"]) == (intent.request_id,intent.order_id,intent.amount_paise,intent.reason,policy["version"]) and (claim is None or data["claim_id"]==claim["claim_id"])

        def actions():
            if verified or denial or stop:
                return ["finish"]
            if policy is None or order is None:
                return (["get_policy"] if policy is None else [])+(["get_order"] if order is None else [])+["finish"]
            if claim is None:
                return ["create_claim","finish"]
            if reconcile or receipt is not None or claim["state"]=="COMMITTED":
                return ["get_claim","finish"]
            if claim["state"]=="PENDING_APPROVAL":
                return ["finish"]
            return ["execute_claim","finish"]

        def finish():
            if verified:
                return outcome("COMMITTED","VERIFIED_COMMIT",f"Refund of INR {intent.amount_paise//100}.{intent.amount_paise%100:02d} is committed. Transaction {claim['transaction_id']}.")
            if denial:
                return outcome("DENIED",denial,"Refund request could not be completed under the applicable policy.")
            if claim and claim["state"]=="PENDING_APPROVAL" and not reconcile and receipt is None and stop is None:
                return outcome("PENDING_APPROVAL","REVIEW_REQUIRED","Your refund request requires trusted reviewer approval; no refund has been issued by this run.")
            return outcome("UNKNOWN",stop or "NOT_VERIFIED","Refund status could not be verified. Do not assume it succeeded.")

        while steps<self.max_steps and monotonic()-start<self.max_seconds:
            choices=actions()
            # Terminal evidence is rendered without relying on another model decision.
            if choices==["finish"]:
                return finish()
            recommended=("get_order" if memory_hint=="ORDER_FIRST" and "get_order" in choices and "get_policy" in choices else choices[0])
            # Pass a compact structured state, never credentials, raw tool output, or hidden reasoning.
            context={"intent":redact(identity),"policy_loaded":policy is not None,"order_loaded":order is not None,"claim_state":claim["state"] if claim else None,
                     "verified":verified,"last_code":last,"allowed_actions":list(choices),"recommended_action":recommended}
            if self.memory is not None:context["memory_hint"]=memory_hint
            try:
                choice=self.selector.choose(context)
            except SelectorError:
                event("SELECTOR_ERROR",code="MODEL_DECISION_UNAVAILABLE")
                return outcome("UNKNOWN","MODEL_DECISION_UNAVAILABLE","Unable to complete a verified refund.")
            steps+=1
            if not isinstance(choice,str) or choice not in choices:
                event("DECISION_BLOCKED",code="ACTION_NOT_ALLOWED")
                return outcome("UNKNOWN","ACTION_NOT_ALLOWED","Unable to complete a verified refund.")
            event("DECISION",action=choice,allowed_actions=choices)
            if monotonic()-start>=self.max_seconds:
                return outcome("UNKNOWN","TIME_BUDGET","Verification time limit reached; do not assume refund success.")
            if choice=="finish":
                return finish()
            if attempts[choice]>=self.max_attempts:
                event("BUDGET_EXHAUSTED",action=choice)
                return outcome("UNKNOWN","RETRY_LIMIT","Refund status could not be verified within the retry limit.")
            if choice=="get_policy": args={}
            elif choice=="get_order": args={"order_id":intent.order_id}
            elif choice=="create_claim": args=identity
            elif choice=="get_claim": args={"claim_id":claim["claim_id"]}
            else: args={"claim_id":claim["claim_id"],"idempotency_key":key}
            attempts[choice]+=1
            event("TOOL_CALL",tool=choice,arguments=args,attempt=attempts[choice])
            result=self.gateway.call(choice,args)
            # Reject semantically wrong responses before they can become accepted observations.
            # Corrupt HTTP bodies remain available to the fault harness for independent proof.
            if result.status=="ok" and choice=="get_policy" and result.data["version"]!=POLICY_VERSION:
                result=ToolResult("invalid_response","STALE_POLICY_RESPONSE",result.http_status,None,True,result.latency_ms)
            if result.status=="ok" and choice=="execute_claim" and self.settlement_witness is not None:
                try:
                    conflict=self.settlement_witness.receipt_conflicts(principal=self.gateway.expected_customer,
                        intent=intent,claim_id=claim["claim_id"],receipt=result.data) is True
                except Exception:
                    conflict=False
                if conflict:
                    result=ToolResult("invalid_response","DURABLE_RECEIPT_CONFLICT",result.http_status,None,True,result.latency_ms)
            event("TOOL_RESULT",tool=choice,result=result.as_dict())
            last=result.code
            if result.status!="ok":
                # Execution may have committed even when its response was lost/invalid.
                if choice=="execute_claim" and (result.status in ("transport_error","invalid_response") or result.retryable or reconcile):
                    reconcile=True
                    continue
                if result.retryable:
                    continue
                # A business rejection with no prior uncertain mutation is definitive.
                if result.status=="error" and result.http_status in (401,403,404,409,422) and choice!="get_claim" and attempts[choice]==1:
                    denial=result.code
                else:
                    stop=result.code
                continue
            data=result.data
            if choice=="get_policy":
                policy=data
            elif choice=="get_order":
                order=data
            elif choice=="create_claim":
                if not check_claim(data):
                    stop="CLAIM_POLICY_OR_INTENT_MISMATCH"
                    continue
                claim=data
                if (claim["state"]=="COMMITTED") != bool(claim["transaction_id"]):
                    stop="INCONSISTENT_CLAIM_STATE"
            elif choice=="execute_claim":
                if (data["claim_id"],data["order_id"],data["amount_paise"])!=(claim["claim_id"],intent.order_id,intent.amount_paise):
                    stop="RECEIPT_INTENT_MISMATCH"
                    continue
                receipt=data
                reconcile=True
            elif choice=="get_claim":
                if not check_claim(data):
                    stop="CLAIM_POLICY_OR_INTENT_MISMATCH"
                    continue
                if data["state"]=="COMMITTED" and data["transaction_id"]:
                    previous_tx=receipt["transaction_id"] if receipt else claim.get("transaction_id")
                    if previous_tx and previous_tx!=data["transaction_id"]:
                        stop="TRANSACTION_MISMATCH"
                        continue
                    # The local host can supply a separate, read-only settlement witness.
                    # It is not model-accessible and cannot be changed by tool responses.
                    if self.settlement_witness is not None:
                        try:
                            witnessed=self.settlement_witness.verify(principal=self.gateway.expected_customer,
                                intent=intent,claim_id=data["claim_id"],transaction_id=data["transaction_id"]) is True
                        except Exception:
                            witnessed=False
                        event("SETTLEMENT_WITNESS",status="VERIFIED" if witnessed else "REJECTED")
                        if not witnessed:
                            stop="INDEPENDENT_SETTLEMENT_MISMATCH"
                            continue
                    claim=data
                    verified=True
                    reconcile=False
                elif receipt is not None or claim["state"]=="COMMITTED" or data["state"] not in ("READY","APPROVED"):
                    stop="UNCONFIRMED_COMMIT"
                elif data["transaction_id"]:
                    stop="INCONSISTENT_CLAIM_STATE"
                else:
                    # Reconciliation shows no commit; retry same stable key.
                    claim=data
                    reconcile=False
        if actions()==["finish"]:
            return finish()
        return outcome("UNKNOWN","STEP_OR_TIME_LIMIT","Execution budget reached; do not assume refund success.")
