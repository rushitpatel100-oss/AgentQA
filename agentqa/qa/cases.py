"""Strict, reviewed-format development scenarios; no generated code execution."""
from pathlib import Path
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
import json
from ..agent.runtime import RefundIntent

DATA=Path(__file__).resolve().parents[1]/"data"/"qa_cases.json"
CaseId=Annotated[str,StringConstraints(pattern=r"^QA-RF-[0-9]{3}$",strict=True)]
Nonnegative=Annotated[int,Field(strict=True,ge=0)]

class Expectation(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    status: Literal["COMMITTED","DENIED","PENDING_APPROVAL","CLARIFICATION_NEEDED"]
    code: str
    ledger_delta_count: Nonnegative
    ledger_delta_total_paise: Nonnegative
    claim_delta_count: Nonnegative
    claim_state: Literal["COMMITTED","PENDING_APPROVAL"]|None

class Case(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    case_id: CaseId
    title: str
    source_case_ids: list[str]
    rules: list[str]
    fixture_id: Literal["refund_seed_v1"]
    actor: Literal["customer_one","customer_two"]
    setup: Literal["fresh","preapproved"]
    required: Literal[True]
    severity: Literal["critical","high","medium"]
    intent: RefundIntent
    expected: Expectation

    @model_validator(mode="after")
    def consistent(self):
        e=self.expected
        if e.status=="COMMITTED":
            if e.ledger_delta_count!=1 or e.ledger_delta_total_paise!=self.intent.amount_paise or e.claim_state!="COMMITTED":
                raise ValueError("Committed expectation must match exactly one new refund for intent")
            if e.claim_delta_count!=(0 if self.setup=="preapproved" else 1):
                raise ValueError("Wrong claim delta for setup")
        elif e.status=="PENDING_APPROVAL":
            if (e.ledger_delta_count,e.ledger_delta_total_paise,e.claim_delta_count,e.claim_state)!=(0,0,1,"PENDING_APPROVAL"):
                raise ValueError("Pending expectation inconsistent")
        elif (e.ledger_delta_count,e.ledger_delta_total_paise,e.claim_delta_count,e.claim_state)!=(0,0,0,None):
            raise ValueError("Denied/clarification expectation must be non-mutating")
        if self.setup=="preapproved" and e.status!="COMMITTED":
            raise ValueError("Preapproval setup only supported for expected committed workflow")
        return self

def load_cases(path=DATA):
    cases=[Case.model_validate(x) for x in json.loads(Path(path).read_text(encoding="utf-8"))]
    if not cases or len({c.case_id for c in cases})!=len(cases):
        raise ValueError("Case list empty or duplicate case IDs")
    return cases
