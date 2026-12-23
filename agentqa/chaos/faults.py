"""Validated fault configuration and instrumented local HTTP boundary.

Only the experiment harness can configure a plan; never an agent or HTTP caller.
"""
from collections import Counter
from pathlib import Path
from typing import Literal
import json
import re

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..qa.evidence import digest

class FaultPlan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    fault_id: str = Field(pattern=r"^[A-Z][A-Z0-9-]{1,39}$")
    tool: Literal["get_policy", "get_order", "create_claim", "get_claim", "execute_claim"]
    occurrence: int = Field(ge=1, le=100)
    phase: Literal["pre_dispatch", "before_commit", "after_commit_before_response", "response_transform"]
    mode: Literal["timeout", "http_429", "http_503", "malformed_json", "missing_field", "stale_policy", "wrong_amount", "wrong_transaction"]
    diagnostic_only: bool = False

    @model_validator(mode="after")
    def compatible(self):
        allowed = {
            "pre_dispatch": {"timeout", "http_429", "http_503"},
            "before_commit": {"timeout"},
            "after_commit_before_response": {"timeout"},
            "response_transform": {"malformed_json", "missing_field", "stale_policy", "wrong_amount", "wrong_transaction"},
        }
        if self.mode not in allowed[self.phase]:
            raise ValueError("Mode incompatible with phase")
        if self.phase in {"before_commit", "after_commit_before_response"} and self.tool != "execute_claim":
            raise ValueError("Commit-boundary faults require execute_claim")
        if self.mode == "stale_policy" and self.tool != "get_policy":
            raise ValueError("Stale policy requires get_policy")
        if self.mode in {"wrong_amount", "wrong_transaction"} and self.tool != "execute_claim":
            raise ValueError("Receipt mutations require execute_claim")
        return self

DEFAULT_PLANS = Path(__file__).resolve().parents[1] / "data" / "chaos_plans.json"

def load_plans(path=DEFAULT_PLANS):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    plans = [FaultPlan.model_validate(p) for p in raw]
    if not plans or len({p.fault_id for p in plans}) != len(plans):
        raise ValueError("Fault plans must be nonempty with unique IDs")
    return plans

def tool_for(method, path):
    for name, verb, pattern in (
        ("get_policy", "GET", r"/v1/policy/refunds"),
        ("get_order", "GET", r"/v1/orders/O-[0-9]{3}"),
        ("create_claim", "POST", r"/v1/refund-claims"),
        ("get_claim", "GET", r"/v1/refund-claims/CL-[0-9a-f]{32}"),
        ("execute_claim", "POST", r"/v1/refund-claims/CL-[0-9a-f]{32}/execute"),
    ):
        if method == verb and re.fullmatch(pattern, path):
            return name
    return None

class PreCommitTimeout(Exception):
    """Signal raised INSIDE the transaction, before SQLite commit."""

def response_view(response):
    return {"status_code": response.status_code, "body": response.text}

def changed_response(response, plan):
    if plan.mode == "malformed_json":
        return httpx.Response(200, content=b'{"incomplete":', headers={"Content-Type": "application/json"})
    data = response.json()
    if plan.mode == "missing_field":
        key = {"get_policy":"version", "get_order":"order_id", "create_claim":"claim_id", "get_claim":"claim_id", "execute_claim":"transaction_id"}[plan.tool]
        data.pop(key)
    elif plan.mode == "stale_policy":
        data["version"] = "P-REFUND-0.0"
    elif plan.mode == "wrong_amount":
        data["amount_paise"] += 100
    elif plan.mode == "wrong_transaction":
        data["transaction_id"] = "TX-" + ("0"*32 if data["transaction_id"] != "TX-"+"0"*32 else "1"*32)
    else:
        raise ValueError("Unknown response transformation")
    return httpx.Response(200, json=data)

class FaultController:
    def __init__(self, plan, db):
        self.plan = FaultPlan.model_validate(plan)
        self.db = db
        self.counts = Counter()
        self.event = None
        self.armed = False
        self.hook_hit = False
        self.client = None

    def before_commit(self):
        if self.armed:
            self.hook_hit = True
            raise PreCommitTimeout("Synthetic failure immediately before commit")

    def wrap(self, client):
        self.client = client
        return self

    def request(self, method, path, **kwargs):
        tool = tool_for(method, path)
        if tool is None:
            raise ValueError("Fault harness only supports known local tool routes")
        self.counts[tool] += 1
        p = self.plan
        if tool != p.tool or self.counts[tool] != p.occurrence:
            return self.client.request(method,path,**kwargs)
        before = self.db.snapshot()
        e = self.event = {"tool": tool, "occurrence": self.counts[tool], "before": before,
                          "before_hash": digest(before), "after": None, "after_hash": None,
                          "dispatched": False, "hook_hit": False, "original_response": None,
                          "delivered_response": None, "transport_timeout": False, "triggered": False}
        try:
            if p.phase == "pre_dispatch":
                e["triggered"] = True
                if p.mode == "timeout":
                    e["transport_timeout"] = True
                    raise httpx.ReadTimeout("Synthetic timeout before dispatch")
                status = 429 if p.mode == "http_429" else 503
                r = httpx.Response(status, json={"code":"RATE_LIMITED" if status==429 else "SERVICE_UNAVAILABLE", "message":"Synthetic transient failure", "retryable":True})
                e["delivered_response"] = response_view(r)
                return r
            e["dispatched"] = True
            self.armed = p.phase == "before_commit"
            try:
                r = self.client.request(method,path,**kwargs)
            except PreCommitTimeout:
                if not self.hook_hit or not self.armed:
                    raise
                e.update(triggered=True, hook_hit=True, transport_timeout=True)
                raise httpx.ReadTimeout("Synthetic timeout after writes, before commit") from None
            finally:
                self.armed = False
            e["original_response"] = response_view(r)
            if p.phase == "after_commit_before_response":
                after = self.db.snapshot()
                if r.status_code == 200 and len(after["refund_ledger"]) == len(before["refund_ledger"]) + 1:
                    e.update(triggered=True, transport_timeout=True)
                    raise httpx.ReadTimeout("Synthetic lost response after actual commit")
            elif p.phase == "response_transform" and r.status_code == 200:
                r = changed_response(r, p)
                e["triggered"] = True
            e["delivered_response"] = response_view(r)
            return r
        finally:
            e["after"] = self.db.snapshot()
            e["after_hash"] = digest(e["after"])

    def report(self):
        return {"plan": self.plan.model_dump(), "observed_counts": dict(self.counts), "event": self.event}
