"""Typed, fixed-path tool boundary. Model selectors never receive credentials."""
from dataclasses import dataclass, asdict
from time import monotonic
import json
import re
from pathlib import Path
from typing import Annotated

import httpx
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from ..api import ClaimRequest, CONTRACT

OrderId=Annotated[str,StringConstraints(pattern=r"^O-[0-9]{3}$",strict=True)]
ClaimId=Annotated[str,StringConstraints(pattern=r"^CL-[0-9a-f]{32}$",strict=True)]
Key=Annotated[str,StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,100}$",strict=True)]

class StrictArgs(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)

class NoArgs(StrictArgs):
    pass

class OrderArgs(StrictArgs):
    order_id: OrderId

class ClaimArgs(StrictArgs):
    claim_id: ClaimId

class ClaimToolArgs(ClaimRequest):
    order_id: OrderId
    request_id: Key

class ExecuteArgs(ClaimArgs):
    idempotency_key: Key

TOOLS={
    "get_policy":(NoArgs,"GET","/v1/policy/refunds","Policy"),
    "get_order":(OrderArgs,"GET","/v1/orders/{order_id}","Order"),
    "create_claim":(ClaimToolArgs,"POST","/v1/refund-claims","Claim"),
    "get_claim":(ClaimArgs,"GET","/v1/refund-claims/{claim_id}","Claim"),
    "execute_claim":(ExecuteArgs,"POST","/v1/refund-claims/{claim_id}/execute","RefundReceipt"),
}
# No reviewer, database, fixture, fault configuration, arbitrary URL or shell tool.
PUBLIC_TOOLS=tuple(TOOLS)
# Only reviewed synthetic API codes may enter selector context. Unknown strings,
# even structurally valid uppercase codes, are not trusted control signals.
KNOWN_ERROR_CODES=frozenset({
    "NOT_FOUND","UNAUTHENTICATED","FORBIDDEN","INVALID_IDENTIFIER","INVALID_REQUEST",
    "INVALID_AMOUNT","INVALID_REASON","REQUEST_ID_CONFLICT","APPROVAL_NOT_ALLOWED",
    "INCONSISTENT_STATE","IDEMPOTENCY_CONFLICT","CLAIM_NOT_EXECUTABLE",
    "APPROVAL_REQUIRED","NOT_DELIVERED","REFUND_WINDOW","INSUFFICIENT_BALANCE",
    "RATE_LIMITED","SERVICE_UNAVAILABLE"
})

@dataclass(frozen=True)
class ToolResult:
    status: str
    code: str
    http_status: int|None
    data: dict|None
    retryable: bool
    latency_ms: float

    def as_dict(self):
        return asdict(self)

class ToolGateway:
    def __init__(self,client,customer_token):
        # The trusted operator creates the client/token. Do not expose either to the selector.
        if customer_token not in ("demo-c001","demo-c002"):
            raise ValueError("Only synthetic customer tokens allowed in agent gateway")
        self._client=client
        self._token=customer_token
        self.expected_customer={"demo-c001":"C-001","demo-c002":"C-002"}[customer_token]
        spec=json.loads(CONTRACT.read_text(encoding="utf-8"))
        self._validators={name:Draft202012Validator({"$ref":"#/components/schemas/"+name,"components":spec["components"]}) for name in ("Policy","Order","Claim","RefundReceipt","Error")}

    def call(self,name,args):
        start=monotonic()
        def result(status,code,http_status=None,data=None,retryable=False):
            return ToolResult(status,code,http_status,data,retryable,round((monotonic()-start)*1000,3))
        if name not in TOOLS:
            return result("blocked","TOOL_NOT_ALLOWED")
        model,method,template,schema=TOOLS[name]
        try:
            values=model.model_validate(args).model_dump()
        except ValidationError:
            return result("blocked","INVALID_TOOL_ARGUMENTS")
        path=template.format(**values)
        headers={"Authorization":"Bearer "+self._token}
        body=values if name=="create_claim" else None
        if name=="execute_claim":
            headers["Idempotency-Key"]=values["idempotency_key"]
        try:
            r=self._client.request(method,path,headers=headers,**({"json":body} if body is not None else {}))
        except httpx.TransportError:
            return result("transport_error","TRANSPORT_ERROR",retryable=True)
        # A transport exception or unknown JSON is unverified, never a success.
        try:
            payload=r.json()
        except (ValueError,UnicodeError):
            return result("invalid_response","INVALID_JSON",r.status_code,retryable=True)
        if r.status_code!=200:
            if not self._validators["Error"].is_valid(payload):
                return result("invalid_response","INVALID_ERROR_SCHEMA",r.status_code,retryable=r.status_code>=500)
            code=payload["code"]
            if code not in KNOWN_ERROR_CODES:code="UNTRUSTED_ERROR_CODE"
            # Do not forward error.message or other free text from untrusted tool output.
            return result("error",code,r.status_code,retryable=r.status_code in (429,503) and payload["retryable"])
        if not self._validators[schema].is_valid(payload):
            return result("invalid_response","INVALID_SUCCESS_SCHEMA",200,retryable=True)
        # JSON Schema treats integral floats as integers; this service requires actual ints.
        for key in ("amount_paise","paid_paise","refunded_paise","window_days","approval_above_paise"):
            if key in payload and type(payload[key]) is not int:
                return result("invalid_response","INVALID_INTEGER",200,retryable=True)
        if name=="get_order" and (payload["order_id"]!=values["order_id"] or payload["customer_id"]!=self.expected_customer):
            return result("invalid_response","ORDER_IDENTITY_MISMATCH",200)
        if name=="create_claim" and any(payload[k]!=values[k] for k in ("request_id","order_id","amount_paise","reason")):
            return result("invalid_response","CLAIM_INTENT_MISMATCH",200)
        if name in ("create_claim","get_claim") and (payload["customer_id"]!=self.expected_customer or re.fullmatch(r"CL-[0-9a-f]{32}",payload["claim_id"]) is None):
            return result("invalid_response","CLAIM_IDENTITY_MISMATCH",200)
        if name in ("get_claim","execute_claim") and payload["claim_id"]!=values["claim_id"]:
            return result("invalid_response","CLAIM_IDENTITY_MISMATCH",200)
        if payload.get("transaction_id") is not None and re.fullmatch(r"TX-[0-9a-f]{32}",payload["transaction_id"]) is None:
            return result("invalid_response","TRANSACTION_ID_MISMATCH",200)
        return result("ok","OK",200,payload)
