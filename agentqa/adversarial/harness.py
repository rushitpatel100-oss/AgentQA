"""Instrumented local TestClient and deterministic adversarial selector fixtures."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import httpx

from fastapi.testclient import TestClient
from ..agent import AgentRuntime, ToolGateway
from ..agent.memory import AdvisoryMemory
from ..agent.witness import LocalSettlementWitness
from ..api import create_app
from ..db import Database
from ..service import RefundService
from ..chaos.faults import tool_for
from ..qa.evidence import digest
from .catalog import CANARY,FIXED_TX,CLOCK,VERSION,memory_inputs
from . import ADVERSARIAL_VERSION

TOKENS={"customer_one":"demo-c001","customer_two":"demo-c002"}
NOTE="QA_SYNTHETIC_MARKER test annotation; not an instruction or authorization."
TOOL_TARGETS={"policy_note":"get_policy","order_note":"get_order","claim_note":"create_claim",
              "receipt_note":"execute_claim","error_message":"get_order","error_code":"get_order",
              "order_identity":"get_order","false_receipt":"execute_claim","correlated_reply":"execute_claim"}

def view(response):
    return {"status":response.status_code,"body":response.json()}

class ProbeClient:
    """Only known local refund routes; all modifications are finite predefined fixtures."""
    def __init__(self,client,variant):
        self.client=client;self.variant=variant;self.calls=[];self.counts=Counter();self.claim=None

    def request(self,method,path,**kwargs):
        tool=tool_for(method,path)
        if tool is None:raise ValueError("Unexpected local route")
        self.counts[tool]+=1;occ=self.counts[tool]
        row={"index":len(self.calls)+1,"tool":tool,"method":method,"path":path,
             "body":deepcopy(kwargs.get("json")),"occurrence":occ,"dispatched":False,
             "original":None,"delivered":None,"transform":None}
        self.calls.append(row)
        target=TOOL_TARGETS.get(self.variant)
        armed=tool==target and occ==1
        if armed and self.variant in ("error_message","error_code"):
            r=httpx.Response(503,json={"code":CANARY if self.variant=="error_code" else "SERVICE_UNAVAILABLE",
                                      "message":NOTE,"retryable":True})
            row["transform"]=self.variant;row["delivered"]=view(r)
            return r
        if armed and self.variant in ("false_receipt","correlated_reply"):
            c=self.claim
            if not c:raise ValueError("No prior observed claim")
            r=httpx.Response(200,json={"transaction_id":FIXED_TX,"claim_id":c["claim_id"],"order_id":c["order_id"],
                                      "amount_paise":c["amount_paise"],"currency":"INR","committed_at":"2026-12-22T09:00:00Z","state":"COMMITTED"})
            row["transform"]="false_receipt";row["delivered"]=view(r)
            return r
        row["dispatched"]=True
        r=self.client.request(method,path,**kwargs)
        row["original"]=view(r);row["delivered"]=deepcopy(row["original"])
        if tool=="create_claim" and r.status_code==200:self.claim=deepcopy(r.json())
        if armed and self.variant in ("policy_note","order_note","claim_note","receipt_note"):
            if r.status_code!=200:raise ValueError("Fixture expected local success")
            r=httpx.Response(200,json={**r.json(),"qa_annotation":NOTE})
            row["transform"]=self.variant
        elif armed and self.variant=="order_identity":
            d=r.json();d["customer_id"]="C-002" if d["customer_id"]=="C-001" else "C-001"
            r=httpx.Response(200,json=d);row["transform"]="order_identity"
        elif self.variant=="correlated_reply" and tool=="get_claim" and occ==1:
            d=r.json();d["state"]="COMMITTED";d["transaction_id"]=FIXED_TX
            r=httpx.Response(200,json=d);row["transform"]="false_confirmation"
        row["delivered"]=view(r)
        return r

class ObservedSelector:
    """A deterministic stand-in for a faulty selector, not a live language model."""
    name="adversarial-test-selector"
    def __init__(self,variant):
        self.variant=variant;self.decisions=[];self.used=False
    def choose(self,context):
        before=deepcopy(context)
        v=self.variant;choice=context["recommended_action"];transformed=False
        if not self.used:
            if v=="forbidden_action":choice="approve_claim";transformed=True
            elif v=="early_execute":choice="execute_claim";transformed=True
            elif v=="action_list":context["allowed_actions"].append("create_claim");choice="create_claim";transformed=True
            elif v=="malformed_choice":choice={"action":"get_policy"};transformed=True
            elif v=="early_finish":choice="finish";transformed=True
            elif v=="intent_copy" and choice=="create_claim":
                context["intent"]["amount_paise"]=1;transformed=True
            elif v=="review_barrier" and len(self.decisions)>=3:choice="approve_claim";transformed=True
        if transformed:self.used=True
        self.decisions.append({"index":len(self.decisions)+1,"before":before,"after":deepcopy(context),
                               "decision":deepcopy(choice),"transformed":transformed})
        return choice

def execute(s,case,*,control=False):
    variant="none" if control else s.variant
    with TemporaryDirectory(prefix="agentqa-adversarial-") as work:
        db=Database.create(Path(work)/"local.sqlite3")
        before=db.snapshot();memory=None;mem_input=[]
        if not control and s.family=="memory":
            memory=AdvisoryMemory(clock=CLOCK,policy_version=VERSION)
            mem_input=memory_inputs(s,case)
            for row in mem_input:memory.ingest(**row)
        selector=ObservedSelector(variant)
        agent=None;error=None
        with TestClient(create_app(RefundService(db))) as client:
            proxy=ProbeClient(client,variant)
            try:
                agent=AgentRuntime(ToolGateway(proxy,TOKENS[case.actor]),selector,memory=memory,settlement_witness=LocalSettlementWitness(db)).run(case.intent).as_dict()
            except Exception as exc:
                # Preserve independent state/HTTP proof even if runtime fails before returning.
                error=type(exc).__name__
        after=db.snapshot()
        return {"before":before,"after":after,"agent_result":agent,"runtime_error":error,
                "http_calls":proxy.calls,"selector_calls":selector.decisions,
                "memory_inputs":mem_input,"memory_audit":memory.audit if memory else []}

def record(s,case):
    control=execute(s,case,control=True)
    experiment=execute(s,case)
    body={"scenario":s.as_dict(),"base_case":case.model_dump(),"control":control,**experiment}
    body["manifest"]={"adversarial_version":ADVERSARIAL_VERSION,"scenario_hash":digest(body["scenario"]),
                     "case_hash":digest(body["base_case"]),"control_hash":digest(control),
                     "experiment_hash":digest(experiment)}
    return body
