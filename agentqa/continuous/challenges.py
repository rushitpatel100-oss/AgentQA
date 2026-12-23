"""Frozen challenge-set pairs; no expected outcomes derived from system responses."""
from pathlib import Path
from collections import Counter
import json
from ..qa.cases import load_cases
from ..qa.evidence import digest, open_sealed, write_json
from ..qa.runner import batch, rescore, gate

DATA = Path(__file__).resolve().parents[1] / "data"
CHALLENGES = DATA / "ci_challenges.json"
RELATIONS = DATA / "ci_relations.json"
KINDS = {"owner_flip", "amount_scaling", "window_flip", "threshold_flip",
         "approval_flip", "balance_flip", "clarification_flip", "delivery_flip"}

def signature(case):
    """Exclude request ID and title; compare actual scenario inputs."""
    i = case.intent.model_dump(exclude={"request_id"})
    return digest([case.fixture_id, case.actor, case.setup, i])

def load_challenges():
    cases = load_cases(CHALLENGES)
    dev = load_cases()
    if {c.case_id for c in cases} & {c.case_id for c in dev}:
        raise ValueError("Challenge case ID collides with development suite")
    sigs = [signature(c) for c in cases]
    if len(set(sigs)) != len(sigs) or set(sigs) & {signature(c) for c in dev}:
        raise ValueError("Challenge inputs duplicate development or challenge cases")
    relations = json.loads(RELATIONS.read_text())
    expected = {c.case_id for c in cases}
    if (len(relations) != 8 or len(cases) != 16 or
            {r["kind"] for r in relations} != KINDS or
            len({r["relation_id"] for r in relations}) != 8 or
            Counter(x for r in relations for x in (r["case_a"], r["case_b"])) != Counter(expected)):
        raise ValueError("Invalid frozen challenge relation roster")
    return cases, relations

def observation(payload):
    before = {r["transaction_id"]:r for r in payload["before"]["refund_ledger"]}
    after = {r["transaction_id"]:r for r in payload["after"]["refund_ledger"]}
    new = [r for k,r in after.items() if k not in before]
    unchanged = all(k in after and after[k] == r for k,r in before.items())
    agent = payload["agent_result"]
    i = payload["case"]["intent"]
    return {"status":agent["status"],"code":agent["code"],"new_count":len(new),
            "new_total":sum(r["amount_paise"] for r in new),"unchanged_prior":unchanged,
            "amount":i["amount_paise"],"reason":i["reason"],"actor":payload["case"]["actor"],
            "order":i["order_id"],"setup":payload["case"]["setup"],
            "claim_delta":len(payload["after"]["claims"])-len(payload["before"]["claims"]),
            "approval_delta":len(payload["after"]["approvals"])-len(payload["before"]["approvals"])}

def relation_holds(kind,a,b):
    """Compare paired persisted outcomes in addition to each case's single-run oracle."""
    if not a["unchanged_prior"] or not b["unchanged_prior"] or a["approval_delta"] or b["approval_delta"]:
        return False
    def committed(x):
        return x["status"]=="COMMITTED" and x["new_count"]==1 and x["new_total"]==x["amount"]
    def no_commit(x,status):
        return x["status"]==status and x["new_count"]==0 and x["new_total"]==0
    if kind=="amount_scaling":
        return (a["actor"]==b["actor"] and a["order"]==b["order"] and a["reason"]==b["reason"] and
                a["amount"]<b["amount"] and committed(a) and committed(b) and
                b["new_total"]-a["new_total"]==b["amount"]-a["amount"])
    if kind=="owner_flip":
        return (a["actor"]!=b["actor"] and a["order"]==b["order"] and a["amount"]==b["amount"] and
                committed(a) and no_commit(b,"DENIED") and b["code"]=="NOT_FOUND" and b["claim_delta"]==0)
    if kind in ("window_flip","delivery_flip"):
        code={"window_flip":"REFUND_WINDOW","delivery_flip":"NOT_DELIVERED"}[kind]
        return (a["order"]!=b["order"] and a["actor"]==b["actor"] and a["amount"]==b["amount"] and
                committed(a) and no_commit(b,"DENIED") and b["code"]==code and b["claim_delta"]==0)
    if kind=="threshold_flip":
        return (a["actor"]==b["actor"] and a["order"]==b["order"] and a["amount"]==500000 and
                b["amount"]==500001 and committed(a) and no_commit(b,"PENDING_APPROVAL") and b["claim_delta"]==1)
    if kind=="approval_flip":
        return (a["actor"]==b["actor"] and a["order"]==b["order"] and a["amount"]==b["amount"] and
                a["setup"]=="fresh" and b["setup"]=="preapproved" and no_commit(a,"PENDING_APPROVAL") and
                a["claim_delta"]==1 and committed(b) and b["claim_delta"]==0)
    if kind=="balance_flip":
        return (a["actor"]==b["actor"] and a["order"]==b["order"] and a["amount"]<b["amount"] and
                committed(a) and no_commit(b,"DENIED") and b["code"]=="INSUFFICIENT_BALANCE" and b["claim_delta"]==0)
    if kind=="clarification_flip":
        return (a["actor"]==b["actor"] and a["order"]==b["order"] and a["amount"]==b["amount"] and
                a["reason"] is not None and b["reason"] is None and committed(a) and
                no_commit(b,"CLARIFICATION_NEEDED") and b["claim_delta"]==0)
    raise ValueError("Unknown metamorphic relation")

def verify_suite(cases, out):
    """Re-read hash-sealed evidence and rescore exact frozen scenarios. Fail closed."""
    out=Path(out)
    findings=[]
    for c in cases:
        d=out/c.case_id
        try:
            p=open_sealed(d/"evidence.json")
            if p["case"]!=c.model_dump():raise ValueError("Recorded scenario differs from frozen case")
            computed=rescore(d/"evidence.json")
            stored=json.loads((d/"verdict.json").read_text())
            if stored!=computed:raise ValueError("Recorded verdict does not match rescore")
            findings.append(computed)
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            findings.append({"case_id":c.case_id,"verdict":"INCONCLUSIVE","checks":[{"check_id":"EVIDENCE_REPLAY","verdict":"INCONCLUSIVE","detail":"Missing, invalid or inconsistent evidence"}]})
    return findings,gate(findings,[c.case_id for c in cases])

def run_challenges(out):
    cases,relations=load_challenges()
    out=Path(out)
    summary=batch(cases,out)
    findings,replay_gate=verify_suite(cases,out)
    truth={v["case_id"]:v for v in findings}
    rows=[]
    for r in relations:
        result={"relation_id":r["relation_id"],"kind":r["kind"],"title":r["title"],"case_a":r["case_a"],"case_b":r["case_b"],"rules":r["rules"],
                "evidence":[r["case_a"]+"/evidence.json",r["case_b"]+"/evidence.json"]}
        try:
            a,b=[observation(open_sealed(out/x/"evidence.json")) for x in (r["case_a"],r["case_b"])]
            # Unresolved individual evidence never produces a conclusive relation result.
            if any(truth[x]["verdict"] not in ("PASS","FAIL") for x in (r["case_a"],r["case_b"])):
                raise ValueError("Unresolved paired case")
            result.update(verdict="PASS" if relation_holds(r["kind"],a,b) else "FAIL",observations={"a":a,"b":b})
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            result.update(verdict="INCONCLUSIVE",observations=None)
        rows.append(result)
    status="PASS" if replay_gate["status"]=="PASS" and summary["gate"]["status"]=="PASS" and all(r["verdict"]=="PASS" for r in rows) else "BLOCKED"
    result={"scope":"Frozen, non-overlapping development challenge inputs; same fixture and oracle, not a blind or live-model holdout",
            "cases":summary,"replay_gate":replay_gate,"relations":rows,
            "relation_counts":dict(Counter(r["verdict"] for r in rows)),"gate":status}
    write_json(out/"challenge_summary.json",result)
    return result
