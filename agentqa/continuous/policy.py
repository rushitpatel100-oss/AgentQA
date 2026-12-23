"""Explicit frozen scope and exact, non-waiving known-debt fingerprints."""
from pathlib import Path
from dataclasses import asdict
import hashlib
import json
from ..qa.evidence import digest
from ..mutation.catalog import CATALOG

PACKAGE=Path(__file__).resolve().parents[1]
POLICY=PACKAGE/"data"/"ci_policy.json"
FILES=("qa_cases.json","ci_challenges.json","ci_relations.json","chaos_plans.json",
       "refund_seed.json","refund_policy.md","planner_mutation_feedback.json","planner_review.json","adversarial_templates.json")

def scope_hashes():
    result={name:hashlib.sha256((PACKAGE/"data"/name).read_bytes()).hexdigest() for name in FILES}
    result["mutant_catalog"]=digest([asdict(m) for m in CATALOG])
    return result

def fingerprint(stage,item,kind,signature):
    return digest({"stage":stage,"item":item,"kind":kind,"signature":signature})

def chaos_signature(row):
    return {"fault_status":row["fault"]["status"],"verdict":row["verdict"],
            "qa_verdict":row["qa_verdict"],"agent_status":row["agent_status"],
            "agent_code":row.get("agent_code"),"ledger_delta_final":row["ledger_delta_final"],
            "failed_checks":sorted(row["failed_checks"])}

def read_policy():
    p=json.loads(POLICY.read_text())
    if set(p)!={"policy_version","scope_hashes","known_debt","oracle_challenge_ids","scope_note"} or p["policy_version"]!="1.1":
        raise ValueError("Invalid CI policy schema")
    if set(p["scope_hashes"])!=set(scope_hashes()):raise ValueError("Scope file roster differs")
    debt=p["known_debt"]
    if len({d["fingerprint"] for d in debt})!=len(debt) or any(
        d["stage"] not in ("resilience","agent_mutation") or
        d["kind"] not in ("VERIFIED_RECOVERY_FAILURE","SURVIVING_MUTANT") or
        d["fingerprint"]!=fingerprint(d["stage"],d["item"],d["kind"],d["signature"])
        for d in debt):
        raise ValueError("Invalid known-debt fingerprints")
    if not p["oracle_challenge_ids"] or len(set(p["oracle_challenge_ids"]))!=len(p["oracle_challenge_ids"]):
        raise ValueError("Invalid oracle roster")
    return p

def finding(stage,item,kind,signature,detail,evidence=(),eligible=False):
    fp=fingerprint(stage,item,kind,signature)
    return {"id":"AQ-"+fp[:14],"fingerprint":fp,"stage":stage,"item":item,"kind":kind,
            "signature":signature,"detail":detail,"evidence":list(evidence),"debt_eligible":eligible}

def classify(findings,policy):
    known={d["fingerprint"] for d in policy["known_debt"]}
    return [{**f,"classification":"KNOWN_DEBT" if f["debt_eligible"] and f["fingerprint"] in known else "NEW_BLOCKER"} for f in findings]

def gates(profile,stages,findings,policy):
    # Every full-profile stage must execute. The change gate is not release authorization.
    required=["scope","unit","regression","challenge","adversarial"]+(
        ["resilience","agent_mutation","combined_mutation"] if profile=="full" else [])
    observed={s["id"]:s for s in stages}
    incomplete=[s for s in required if s not in observed or observed[s]["status"] in ("ERROR","NOT_RUN")]
    # A BLOCKED stage must have actual matching findings, not an unexplained red status.
    incomplete += [s for s in required if s in observed and observed[s]["status"]=="BLOCKED"
                   and not any(f["stage"]==s for f in findings)]
    classified=classify(findings,policy)
    new=[f["id"] for f in classified if f["classification"]=="NEW_BLOCKER"]
    known=[f["id"] for f in classified if f["classification"]=="KNOWN_DEBT"]
    if incomplete:new += ["INCOMPLETE:"+s for s in incomplete]
    change={"status":"BLOCKED" if new else "PASS","blockers":new,
            "scope":"No new blockers within executed profile; exact known debt remains open"}
    release={"status":"NOT_EVALUATED" if profile!="full" else "BLOCKED" if new or known else "PASS",
             "blockers":new+known if profile=="full" else [],
             "scope":"All required full-profile scopes passing, including strict resilient recovery and agent/API lifecycle-integrated and combined mutation coverage; synthetic only"}
    return change,release,classified
