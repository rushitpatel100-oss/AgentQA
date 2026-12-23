"""Generate finite, risk-ranked workflow proposals; never generate executable code."""
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter
from typing import Literal
import json
import re

from pydantic import BaseModel, ConfigDict, Field
from ..qa.cases import load_cases, DATA as CASES
from ..qa.evidence import digest
from ..mutation.catalog import CATALOG
from . import PLANNER_VERSION

DATA=Path(__file__).resolve().parents[1]/"data"
DEFAULT_SOURCE=DATA/"planner_mutation_feedback.json"
DEFAULT_REVIEW=DATA/"planner_review.json"
THRESHOLD=500000
Pattern=Literal["request_conflict","customer_approval","same_key_replay","cross_account","balance_recheck","key_conflict","reviewer_flow"]
# Rule mapping and severity priors authored from the independent policy (not app outcomes).
PATTERNS={
    "request_conflict":("BR-05",["M-14"],90),
    "customer_approval":("BR-10",["M-15"],100),
    "same_key_replay":("BR-08",["M-16"],95),
    "cross_account":("BR-02",[],95),
    "balance_recheck":("BR-04",[],95),
    "key_conflict":("BR-08",[],90),
    "reviewer_flow":("BR-06",[],90),
}
class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True,frozen=True)
class Candidate(Strict):
    candidate_id:str=Field(pattern=r"^WF-[a-f0-9]{16}$")
    pattern:Pattern
    order_id:str=Field(pattern=r"^O-[0-9]{3}$")
    amount_paise:int=Field(gt=0,le=800000)
    reason:Literal["DAMAGED","WRONG_ITEM","ITEM_MISSING"]
    rule:str
    target_mutants:list[str]=Field(max_length=3)
    risk_score:int=Field(ge=0,le=200)
    rationale:str=Field(min_length=1,max_length=300)
class Plan(Strict):
    planner_version:Literal["1.0"]
    fixture_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    case_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    feedback_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    feedback_survivors:list[str]
    previously_executed_ids:list[str]=Field(max_length=500)
    generated_count:int=Field(ge=1,le=500)
    budget:int=Field(ge=1,le=30)
    candidates:list[Candidate]=Field(min_length=1,max_length=30)
class Approval(Strict):
    candidate_id:str=Field(pattern=r"^WF-[a-f0-9]{16}$")
    candidate_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
class Review(Strict):
    planner_version:Literal["1.0"]
    plan_hash:str=Field(pattern=r"^[a-f0-9]{64}$")
    reviewer:str=Field(min_length=1,max_length=120)
    review_scope:Literal["explicit_operator_review","bundled_development_review"]
    approved:list[Approval]=Field(min_length=1,max_length=30)

def fixture():
    return json.loads((DATA/"refund_seed.json").read_text())
def utc(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def eligible(order,f):
    if order["status"]!="DELIVERED" or not order["delivered_at"]:return False
    return timedelta(0)<=utc(f["clock_utc"])-utc(order["delivered_at"])<=timedelta(days=30)
def semantic(c):
    return {k:getattr(c,k) for k in ("pattern","order_id","amount_paise","reason")}
def identity(values):
    return "WF-"+digest(values)[:16]

def read_feedback(path):
    """Consume structured experiment summaries, never narrative instructions."""
    path=Path(path)
    if path.stat().st_size>4_000_000:raise ValueError("Feedback file too large")
    data=json.loads(path.read_text())
    if not isinstance(data,dict):raise ValueError("Feedback object required")
    if data.get("control_passed") is not True or data.get("original_source_unchanged") is not True:
        raise ValueError("Feedback control/source integrity missing")
    rows=data.get("mutants")
    if not isinstance(rows,list) or len(rows)!=len(CATALOG):raise ValueError("Complete reviewed mutant feedback required")
    ids={m.mutant_id for m in CATALOG}
    if any(not isinstance(r,dict) or not isinstance(r.get("mutant_id"),str) for r in rows) or {r.get("mutant_id") for r in rows}!=ids:raise ValueError("Feedback mutant IDs differ from catalog")
    if any(r.get("current_detection") not in ("KILLED","SURVIVED","UNRESOLVED") for r in rows):
        raise ValueError("Unknown feedback verdict")
    result={r["mutant_id"]:r["current_detection"] for r in rows}
    # Only the structured outcomes affect planning, not report strings or embedded instructions.
    covered=data.get("covered_candidate_ids",[])
    if not isinstance(covered,list) or len(covered)>500 or any(not isinstance(i,str) or not re.fullmatch(r"WF-[a-f0-9]{16}",i) for i in covered) or len(set(covered))!=len(covered):
        raise ValueError("Invalid covered candidate IDs")
    return result,sorted(covered)

def validate_candidate(c,f=None):
    f=f or fixture()
    if c.candidate_id!=identity(semantic(c)):raise ValueError("Candidate ID mismatch")
    order=next((x for x in f["orders"] if x["order_id"]==c.order_id),None)
    if order is None or not eligible(order,f):raise ValueError("Order outside approved eligible fixture")
    rule,possible,_=PATTERNS[c.pattern]
    if c.rule!=rule or not set(c.target_mutants)<=set(possible) or len(set(c.target_mutants))!=len(c.target_mutants):
        raise ValueError("Invalid rule/mutant linkage")
    paid=order["paid_paise"];amount=c.amount_paise
    if not 0<amount<=paid:raise ValueError("Invalid amount for paid order")
    if c.pattern in ("customer_approval","reviewer_flow"):
        if amount<=THRESHOLD:raise ValueError("Approval workflow requires high-value amount")
    else:
        if amount>THRESHOLD:raise ValueError("Low-value workflow requires no approval")
        if c.pattern=="request_conflict" and amount+1>min(paid,THRESHOLD):raise ValueError("Conflicting amount must be independently eligible")
        if c.pattern=="key_conflict" and 2*amount>paid:raise ValueError("Key conflict must not be obscured by insufficient balance")
        if c.pattern=="balance_recheck" and 2*amount<=paid:raise ValueError("Balance workflow must exceed paid after first commit")
    return order

def validate_plan(plan):
    f=fixture()
    if plan.fixture_hash!=digest(f) or plan.case_hash!=digest([c.model_dump() for c in load_cases()]):
        raise ValueError("Fixture or reviewed QA cases changed; replan and review")
    ids=[c.candidate_id for c in plan.candidates]
    if len(ids)!=len(set(ids)) or len(ids)>plan.budget or len(ids)>plan.generated_count:raise ValueError("Invalid candidate count")
    known={m.mutant_id for m in CATALOG}
    if len(set(plan.feedback_survivors))!=len(plan.feedback_survivors) or not set(plan.feedback_survivors)<=known:
        raise ValueError("Invalid survivor list")
    if set(ids)&set(plan.previously_executed_ids) or len(set(plan.previously_executed_ids))!=len(plan.previously_executed_ids) or any(not re.fullmatch(r"WF-[a-f0-9]{16}",i) for i in plan.previously_executed_ids):raise ValueError("Previously executed candidate repeated")
    for c in plan.candidates:
        validate_candidate(c,f)
        if not set(c.target_mutants)<=set(plan.feedback_survivors):raise ValueError("Candidate targets not in feedback")
    return plan

def propose(path=DEFAULT_SOURCE,budget=12):
    if type(budget) is not int or not 1<=budget<=30:raise ValueError("Budget must be 1–30")
    feedback,previous=read_feedback(path)
    survivors=sorted(k for k,v in feedback.items() if v=="SURVIVED")
    f=fixture();cases=load_cases()
    covered=Counter(r for c in cases for r in c.rules)
    pool={}
    for pat,(rule,targets,base) in PATTERNS.items():
        live=sorted(set(targets)&set(survivors))
        for o in f["orders"]:
            if not eligible(o,f):continue
            paid=o["paid_paise"];low=min(paid,THRESHOLD)
            if pat in ("customer_approval","reviewer_flow"):
                amounts={THRESHOLD+1,paid} if paid>THRESHOLD else set()
            elif pat=="request_conflict":amounts={1,low//2,low-1}
            elif pat=="balance_recheck":amounts={paid//2+1,low}
            elif pat=="key_conflict":amounts={1,min(paid//2,THRESHOLD)}
            else:amounts={1,low//2,low}
            for amount in sorted(amounts):
                for reason in ("DAMAGED","WRONG_ITEM") if pat in ("request_conflict","same_key_replay") else ("DAMAGED",):
                    values={"pattern":pat,"order_id":o["order_id"],"amount_paise":amount,"reason":reason}
                    # Risk combines independent policy severity, live mutation feedback and under-covered rules.
                    score=base+35*bool(live)+2*max(0,5-covered[rule])
                    c=Candidate(candidate_id=identity(values),**values,rule=rule,target_mutants=live,risk_score=score,
                        rationale=f"{rule}: {covered[rule]} existing single-intent case references; "+("surviving mutant targeted." if live else "multi-action coverage expansion."))
                    try:validate_candidate(c,f)
                    except ValueError:continue
                    pool[c.candidate_id]=c
    # First prioritize one candidate for each distinct pattern, then rank additional variants.
    def rank(c):
        # Boundary variants first, then deterministic tie-break.
        o=next(o for o in f["orders"] if o["order_id"]==c.order_id)
        boundary=c.amount_paise in (1,THRESHOLD,THRESHOLD+1,o["paid_paise"],min(o["paid_paise"],THRESHOLD)-1)
        return (-c.risk_score,-int(boundary),c.order_id,c.amount_paise,c.reason,c.candidate_id)
    ordered=sorted((c for c in pool.values() if c.candidate_id not in previous),key=rank)
    if not ordered:raise ValueError("All finite candidate variants covered; extend reviewed templates before planning")
    first=[];seen=set()
    for c in ordered:
        if c.pattern not in seen:first.append(c);seen.add(c.pattern)
    chosen=first[:budget]
    used={c.candidate_id for c in chosen}
    # Prefer new customer/order combinations before redundant near-duplicates at equal risk.
    while len(chosen)<min(budget,len(ordered)):
        remaining=[c for c in ordered if c.candidate_id not in used]
        combinations={(c.pattern,c.order_id) for c in chosen}
        counts=Counter(c.pattern for c in chosen)
        c=min(remaining,key=lambda x:(-(x.risk_score-12*max(0,counts[x.pattern]-1)),(x.pattern,x.order_id) in combinations,*rank(x)[1:]))
        chosen.append(c);used.add(c.candidate_id)
    plan=Plan(planner_version=PLANNER_VERSION,fixture_hash=digest(f),case_hash=digest([c.model_dump() for c in cases]),
              feedback_hash=digest({"mutants":feedback,"covered":previous}),feedback_survivors=survivors,previously_executed_ids=previous,generated_count=len(pool),budget=budget,candidates=chosen)
    return validate_plan(plan)

def make_review(plan,ids,reviewer,scope="explicit_operator_review"):
    validate_plan(plan)
    if not isinstance(reviewer,str) or not reviewer.strip():raise ValueError("Reviewer name required")
    ids=list(ids)
    known={c.candidate_id:c for c in plan.candidates}
    if not ids or len(set(ids))!=len(ids) or not set(ids)<=known.keys():raise ValueError("Approve explicit, distinct proposal IDs")
    return Review(planner_version=PLANNER_VERSION,plan_hash=digest(plan.model_dump()),reviewer=reviewer,review_scope=scope,
                  approved=[Approval(candidate_id=i,candidate_hash=digest(known[i].model_dump())) for i in ids])

def approved_candidates(plan,review):
    validate_plan(plan)
    if review.plan_hash!=digest(plan.model_dump()):raise ValueError("Plan changed after review")
    known={c.candidate_id:c for c in plan.candidates}
    ids=[x.candidate_id for x in review.approved]
    if len(ids)!=len(set(ids)):raise ValueError("Duplicate approval")
    for a in review.approved:
        if a.candidate_id not in known or a.candidate_hash!=digest(known[a.candidate_id].model_dump()):raise ValueError("Invalid approval binding")
    return [known[i] for i in ids]
