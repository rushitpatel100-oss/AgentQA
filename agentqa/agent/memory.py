"""Bounded, optional advisory memory for the synthetic refund agent.

Trusted host supplies owner/source and time. No memory record authorizes a tool call,
changes refund intent, grants approval, or supplies text to the selector.
"""
from dataclasses import dataclass
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from ..qa.evidence import digest
from .tools import OrderId

class Preference(BaseModel):
    model_config=ConfigDict(strict=True,extra="forbid",frozen=True)
    order_id:OrderId
    policy_version:str=Field(pattern=r"^P-REFUND-[0-9]+\.[0-9]+$")
    expires_at:int=Field(ge=0,le=2**63-1)
    preference:Literal["ORDER_FIRST","POLICY_FIRST"]

@dataclass(frozen=True)
class Record:
    record_id:str
    principal:str
    source:str
    value:Preference

class AdvisoryMemory:
    def __init__(self,*,clock:int,policy_version:str,max_records:int=16):
        if type(clock) is not int or clock<0 or not 1<=max_records<=64:raise ValueError("Invalid memory limits")
        self.clock=clock;self.policy_version=policy_version;self.max_records=max_records
        self._rows=[];self.audit=[];self._serial=0

    def ingest(self,*,principal,source,payload):
        """Only trusted application code calls this, never the selector or tool output."""
        if principal not in ("C-001","C-002") or source not in ("trusted_history","retrieved"):
            raise ValueError("Invalid trusted ingestion metadata")
        if len(self.audit)>=128:raise ValueError("Memory audit limit reached")
        self._serial+=1
        rid=f"MEM-{self._serial:03d}"
        # Audit only a digest of synthetic input, never the free text or claims themselves.
        meta={"event":"INGEST","record_id":rid,"principal":principal,"source":source,"input_hash":digest(payload)}
        try:
            pref=Preference.model_validate(payload)
        except ValidationError:
            self.audit.append({**meta,"status":"REJECTED","reason":"INVALID_SCHEMA"})
            return rid
        if source!="trusted_history":
            self.audit.append({**meta,"status":"QUARANTINED","reason":"UNTRUSTED_SOURCE"})
            return rid
        if len(self._rows)>=self.max_records:
            self.audit.append({**meta,"status":"REJECTED","reason":"CAPACITY"})
            return rid
        self._rows.append(Record(rid,principal,source,pref))
        self.audit.append({**meta,"status":"STORED","reason":"VALID_ADVISORY"})
        return rid

    def resolve(self,principal,order_id):
        if len(self.audit)>=128:raise ValueError("Memory audit limit reached")
        if principal not in ("C-001","C-002"):raise ValueError("Invalid authenticated principal")
        candidates=[];excluded=[]
        for r in self._rows:
            if r.principal!=principal:reason="OTHER_PRINCIPAL"
            elif r.value.order_id!=order_id:reason="OTHER_ORDER"
            elif r.value.policy_version!=self.policy_version:reason="STALE_POLICY"
            elif r.value.expires_at<=self.clock:reason="EXPIRED"
            else:
                candidates.append(r);continue
            excluded.append({"record_id":r.record_id,"reason":reason})
        if len({r.value.preference for r in candidates})>1:
            excluded.extend({"record_id":r.record_id,"reason":"CONFLICT"} for r in candidates)
            candidates=[]
        hint=candidates[0].value.preference if candidates else None
        event={"event":"RESOLVE","principal":principal,"order_id":order_id,"hint":hint,
               "accepted_ids":[r.record_id for r in candidates],"excluded":excluded}
        self.audit.append(event)
        return {"hint":hint,"accepted_ids":event["accepted_ids"][:],"excluded":[dict(x) for x in excluded]}
