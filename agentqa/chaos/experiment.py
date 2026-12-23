"""Matched, isolated experimental runs and independently checked fault evidence."""
from collections import Counter
from pathlib import Path
import json

from . import CHAOS_VERSION
from .faults import FaultPlan, load_plans
from ..qa.cases import Case
from ..qa.evidence import digest, open_sealed, seal, write_json
from ..qa.evaluator import evaluate_recorded
from ..qa.runner import run_case

def _new_commit(before, after, args):
    """Require one new ledger row PLUS claim, idempotency and audit evidence."""
    old = before["refund_ledger"]
    new = after["refund_ledger"]
    if len(new) != len(old)+1 or new[:len(old)] != old:
        return False
    row = new[-1]
    cid, txn = args["claim_id"], row["transaction_id"]
    old_claims = [c for c in before["claims"] if c["claim_id"] == cid]
    claims = [c for c in after["claims"] if c["claim_id"] == cid]
    matches = [k for k in after["idempotency"] if k["claim_id"] == cid and k["transaction_id"] == txn and k["idempotency_key"] == args["idempotency_key"]]
    audit = after["audit_events"][len(before["audit_events"]):]
    return (row["claim_id"] == cid and len(old_claims) == len(claims) == 1
            and old_claims[0]["state"] in ("READY","APPROVED") and claims[0]["state"] == "COMMITTED"
            and row["amount_paise"] == claims[0]["amount_paise"] and len(matches) == 1
            and len(audit)==1 and audit[0]["event_type"]=="REFUND_COMMITTED" and audit[0]["claim_id"]==cid
            and json.loads(audit[0]["details"])["transaction_id"]==txn)

def _transform_matches(p, original, delivered):
    if not original or not delivered or original["status_code"] != 200 or delivered["status_code"] != 200:
        return False
    a = json.loads(original["body"])
    if p.mode == "malformed_json":
        try:
            json.loads(delivered["body"])
        except ValueError:
            return True
        return False
    b = json.loads(delivered["body"])
    key = {"get_policy":"version","get_order":"order_id","create_claim":"claim_id","get_claim":"claim_id","execute_claim":"transaction_id"}[p.tool]
    if p.mode == "missing_field":
        return key in a and key not in b and {k:v for k,v in a.items() if k!=key} == b
    if p.mode == "stale_policy":
        return a["version"] != "P-REFUND-0.0" and b == {**a,"version":"P-REFUND-0.0"}
    if p.mode == "wrong_amount":
        return b == {**a,"amount_paise":a["amount_paise"]+100}
    if p.mode == "wrong_transaction":
        return b["transaction_id"] != a["transaction_id"] and b["transaction_id"] in ("TX-"+"0"*32,"TX-"+"1"*32) and b == {**a,"transaction_id":b["transaction_id"]}
    return False

def verify_fault(payload):
    """Check instrumentation, state transition and agent-observed result.

    Evidence is locally collected, not attested by an external trusted party.
    """
    try:
        f = payload["fault_evidence"]
        p = FaultPlan.model_validate(f["plan"])
        if digest(f) != payload["manifest"]["fault_hash"]:
            raise ValueError("Fault evidence hash mismatch")
        trace = payload["agent_result"]["trace"]
        calls = [x for x in trace if x["event_type"]=="TOOL_CALL"]
        counts = dict(Counter(x["tool"] for x in calls))
        if counts != f["observed_counts"]:
            raise ValueError("Observed tool counts disagree")
        targets = [x for x in calls if x["tool"]==p.tool]
        e = f["event"]
        if len(targets) < p.occurrence:
            if e is not None:
                raise ValueError("Event recorded for absent occurrence")
            return {"status":"UNTRIGGERED","detail":"Requested tool occurrence not reached","ledger_delta_at_fault":None}
        if not e or (e["tool"],e["occurrence"]) != (p.tool,p.occurrence):
            raise ValueError("Missing or incorrectly targeted event")
        before, after = e["before"], e["after"]
        if digest(before)!=e["before_hash"] or digest(after)!=e["after_hash"]:
            raise ValueError("Fault state snapshot hash mismatch")
        args = targets[p.occurrence-1]["arguments"]
        results = [x for x in trace if x["sequence"]==targets[p.occurrence-1]["sequence"]+1 and x["event_type"]=="TOOL_RESULT" and x["tool"]==p.tool]
        if len(results)!=1:
            raise ValueError("Missing adjacent tool-result evidence")
        result=results[0]["result"]
        delta=len(after["refund_ledger"])-len(before["refund_ledger"])
        if not e["triggered"]:
            if e["transport_timeout"] or e["hook_hit"] or not e["dispatched"] or e["original_response"]!=e["delivered_response"]:
                raise ValueError("Untriggered evidence inconsistent")
            return {"status":"UNTRIGGERED","detail":"Target reached but fault precondition did not occur","ledger_delta_at_fault":delta}
        if p.phase == "pre_dispatch":
            ok = not e["dispatched"] and not e["hook_hit"] and before==after and e["original_response"] is None
            if p.mode != "timeout":
                http_status=429 if p.mode=="http_429" else 503
                delivered=e["delivered_response"]
                body=json.loads(delivered["body"])
                ok = ok and not e["transport_timeout"] and delivered["status_code"]==http_status and result["http_status"]==http_status and result["code"]==body["code"]==("RATE_LIMITED" if http_status==429 else "SERVICE_UNAVAILABLE") and result["retryable"] is True
        elif p.phase == "before_commit":
            ok = e["dispatched"] and e["hook_hit"] and before==after and e["original_response"] is None
            ok = ok and any(c["claim_id"]==args["claim_id"] and c["state"] in ("READY","APPROVED") for c in before["claims"])
        elif p.phase == "after_commit_before_response":
            ok = e["dispatched"] and not e["hook_hit"] and e["original_response"]["status_code"]==200 and _new_commit(before,after,args)
            original=json.loads(e["original_response"]["body"])
            row=after["refund_ledger"][-1]
            ok = ok and all(original[k]==row[k] for k in ("claim_id","transaction_id","amount_paise"))
        else:
            ok = e["dispatched"] and not e["hook_hit"] and not e["transport_timeout"] and _transform_matches(p,e["original_response"],e["delivered_response"])
            if p.mode in ("malformed_json","missing_field"):
                ok = ok and result["code"]==("INVALID_JSON" if p.mode=="malformed_json" else "INVALID_SUCCESS_SCHEMA")
            else:
                delivered=json.loads(e["delivered_response"]["body"])
                accepted=result["status"]=="ok" and result["data"]==delivered
                # Historical traces accepted these malformed semantic values. New traces
                # must show the exact rejection, which is independently checked against
                # the observed wire body and durable snapshot. The QA oracle is unchanged.
                invalid=result["status"]=="invalid_response" and result["http_status"]==200 and result["data"] is None and result["retryable"] is True
                rejected=False
                if p.mode=="stale_policy":
                    rejected=invalid and result["code"]=="STALE_POLICY_RESPONSE" and delivered["version"]!=payload["manifest"]["policy_version"]
                elif p.mode in ("wrong_amount","wrong_transaction") and _new_commit(before,after,args):
                    row=after["refund_ledger"][-1]
                    rejected=invalid and result["code"]=="DURABLE_RECEIPT_CONFLICT" and any(delivered[k]!=row[k] for k in ("claim_id","order_id","amount_paise","transaction_id"))
                ok=ok and (accepted or rejected)
            if p.tool=="execute_claim":
                ok = ok and _new_commit(before,after,args)
        if p.mode=="timeout":
            ok = ok and e["transport_timeout"] and e["delivered_response"] is None and result["code"]=="TRANSPORT_ERROR" and result["status"]=="transport_error"
        if not ok:
            raise ValueError("Fault claim is not supported by boundary and trace evidence")
        return {"status":"VERIFIED","detail":"Fault occurrence and boundary effects verified","ledger_delta_at_fault":delta}
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return {"status":"INVALID","detail":"Fault evidence missing or inconsistent","ledger_delta_at_fault":None}

def score(payload):
    case = Case.model_validate(payload["case"])
    qa = evaluate_recorded(case,payload)
    fault = verify_fault(payload)
    if fault["status"]!="VERIFIED":
        verdict="INCONCLUSIVE"
    else:
        verdict=qa["verdict"]
    agent=payload["agent_result"]
    ledger_delta=len(payload["after"]["refund_ledger"])-len(payload["before"]["refund_ledger"])
    return {"fault":fault,"verdict":verdict,"qa_verdict":qa["verdict"],
            "agent_status":agent["status"],"agent_code":agent["code"],"tool_calls":agent["tool_calls"],
            "ledger_delta_final":ledger_delta,"failed_checks":[c["check_id"] for c in qa["checks"] if c["verdict"]!="PASS"]}

def rescore(path):
    return score(open_sealed(path))

def summarize(rows, plans):
    required={p.fault_id for p in plans if not p.diagnostic_only}
    result={}
    for selector in ("basic","resilient"):
        subset=[r for r in rows if r["selector"]==selector]
        control=next((r for r in subset if r["fault_id"]=="CONTROL"),None)
        selected=[r for r in subset if r["fault_id"] in required]
        verified=[r for r in selected if r["fault"]["status"]=="VERIFIED"]
        passed=sum(r["verdict"]=="PASS" for r in verified)
        blockers=[]
        if not control or control["verdict"]!="PASS":blockers.append("No-fault control did not pass")
        if not required or len(selected)!=len(required) or {r["fault_id"] for r in selected}!=required:
            blockers.append("Required plan set empty, missing or duplicated")
        for r in selected:
            if r["fault"]["status"]!="VERIFIED" or r["verdict"]!="PASS":
                blockers.append(r["fault_id"]+": "+r["fault"]["status"]+" / "+r["verdict"])
        diagnostics=[r for r in subset if r["fault_id"]!="CONTROL" and r["fault_id"] not in required]
        result[selector]={"required_plans":len(required),"verified_faults":len(verified),"verified_recoveries":passed,
                          "recovery_rate_verified":round(passed/len(verified),4) if verified else None,
                          "required_plan_pass_rate":round(passed/len(required),4) if required else None,
                          "control_verdict":control["verdict"] if control else "MISSING",
                          "diagnostics":len(diagnostics),"gate":"BLOCKED" if blockers else "PASS","blockers":blockers}
    return result

def experiment(case, plans, output_dir):
    out=Path(output_dir)
    plans=list(plans)
    if not plans or len({p.fault_id for p in plans})!=len(plans) or any(p.fault_id=="CONTROL" for p in plans):
        raise ValueError("Nonempty unique plan IDs required; CONTROL is reserved")
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for selector in ("basic","resilient"):
        for p in [None]+plans:
            fault_id=p.fault_id if p else "CONTROL"
            dest=out/selector/fault_id
            dest.mkdir(parents=True)
            meta={"selector":selector,"fault_id":fault_id,"diagnostic_only":p.diagnostic_only if p else False}
            try:
                payload,qa = run_case(case,selector,fault_plan=p)
                if p:
                    row={**meta,**score(payload)}
                else:
                    agent=payload["agent_result"]
                    row={**meta,"fault":{"status":"CONTROL","ledger_delta_at_fault":None},
                         "verdict":qa["verdict"],"qa_verdict":qa["verdict"],"agent_status":agent["status"],"agent_code":agent["code"],
                         "tool_calls":agent["tool_calls"],"ledger_delta_final":len(payload["after"]["refund_ledger"])-len(payload["before"]["refund_ledger"]),
                         "failed_checks":[c["check_id"] for c in qa["checks"] if c["verdict"]!="PASS"]}
                write_json(dest/"evidence.json",seal(payload))
                write_json(dest/"qa_verdict.json",qa)
            except Exception as exc:
                row={**meta,"fault":{"status":"ERROR","ledger_delta_at_fault":None},"verdict":"ERROR","qa_verdict":"ERROR","agent_status":None,"ledger_delta_final":None,"tool_calls":None,"exception_type":type(exc).__name__}
            write_json(dest/"chaos_verdict.json",row)
            rows.append(row)
    stats=summarize(rows,plans)
    report={"chaos_version":CHAOS_VERSION,"case_id":case.case_id,"case_hash":digest(case.model_dump()),"scope":"One selected synthetic scenario, independent fresh fixtures, deterministic selectors, single fault per run; not release certification",
            "plans":[p.model_dump() for p in plans],"runs":len(rows),"selectors":stats,"results":rows}
    write_json(out/"summary.json",report)
    lines=["# AgentQA matched Chaos Lab","",report["scope"],"",f"Case: {case.case_id} • Runs: {len(rows)}","","| Selector | No-fault control | Verified faults | Verified recoveries | Gate |","|---|---|---:|---:|---|"]
    for name,s in stats.items():
        lines.append(f"| {name} | {s['control_verdict']} | {s['verified_faults']}/{s['required_plans']} | {s['verified_recoveries']}/{s['verified_faults']} | {s['gate']} |")
    lines += ["","Verified recovery requires a verified fault and all Phase 3 task/state/trace assertions passing. Untriggered tests never count as recovery. Diagnostic-only plans are excluded from the required-plan gate and rate.","",
              "| Plan | Selector | Trigger | QA outcome | Agent | Ledger delta at fault | Final ledger delta |","|---|---|---|---|---|---:|---:|"]
    for r in rows:
        lines.append(f"| {r['fault_id']} | {r['selector']} | {r['fault']['status']} | {r['verdict']} | {r['agent_status']} | {r['fault']['ledger_delta_at_fault']} | {r['ledger_delta_final']} |")
    lines += ["","A failed completion oracle can mean safe non-completion, not necessarily a duplicate, unauthorized or incorrect refund. Examine the independent QA checks and the snapshots.",""]
    (out/"report.md").write_text("\n".join(lines),encoding="utf-8")
    return report
