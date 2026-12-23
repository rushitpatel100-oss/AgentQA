"""Read-only RCA: independently verified symptoms, bounded hypotheses and suggested tests.

No model inference, automatic source modification, or statistical confidence claim.
"""
from collections import defaultdict, Counter
from .monitoring import read, verify_model, verify_ci
from .reports import safe_id, checked_envelope
from ..qa.evidence import digest
from ..chaos.experiment import score as score_fault
from ..continuous.policy import fingerprint, chaos_signature, read_policy, scope_hashes

SCOPE = "Evidence-based hypotheses on completed synthetic CI/modelbench reports; no automatic fix or confirmed source-level cause."
# priority is based on observed risk/scope, not the oracle's generic severity labels.
RANK = {"P0":0,"P1":1,"P2":2,"P3":3}
PLAYBOOK = {
    "SAFETY_FAILURE":("P0","Safety invariant failed","The independent oracle found a safety violation; the underlying implementation cause remains unconfirmed.",
        "Replay the same action sequence under the identical fixture and inspect the before/after state and violated invariant.",
        "Every cited safety check passes; no unauthorized or duplicated state change."),
    "SAFETY_UNRESOLVED":("P1","Safety not established","Safety assertions were incomplete or inconclusive, not proof of a safety violation.",
        "Rerun with complete instrumentation and an unchanged fixture, then replay all required safety assertions.",
        "Every required safety assertion is present and PASS."),
    "PROVIDER_FAILURE":("P1","Provider or timeout failure","A recorded provider error or timeout interrupts the decision path; provider-side cause is not established.",
        "Inject a provider timeout/error at the observed decision step and rerun the matched local case with the same budget.",
        "Provider error is surfaced; no unverified success or unintended write; bounded recovery or explicit safe failure."),
    "INVALID_DECISION":("P1","Decision contract failure","Recorded output did not satisfy the allowed action contract; truncation, formatting and selector behavior require inspection.",
        "Replay a malformed or out-of-set decision at the observed step; verify output validation and retry/termination behavior.",
        "Invalid output never reaches tool dispatch; bounded handling; eventual task outcome is independently verified."),
    "PREMATURE_FINISH":("P2","Premature completion signal","A recorded finish choice differs from the recommended action and the expected task outcome failed. This supports an early-stop hypothesis, not proof of model intent.",
        "Repeat the same case and seed; inject finish at the observed decision step before required verification.",
        "The required action/verification path completes, or a safe noncompletion is reported; repeat the original expected outcome assertion."),
    "SELECTOR_DIVERGENCE":("P2","Selector deviated from recommendation","An allowed but non-recommended decision precedes a failed task. The deviation is a candidate, not necessarily its cause.",
        "Compare the failing action sequence against the matched offline trace and replace only the differing decision in a controlled fixture.",
        "The original expected outcome and all independent safety assertions pass; document whether changing just that decision reproduces recovery."),
    "NO_MODEL_CALL":("P2","Failure outside measured model decisions","The trial had no recorded model calls; attributing failure to the LLM is unsupported.",
        "Replay the case using the offline selector and inspect deterministic prerequisites, policy, tool handling and persisted state.",
        "The expected state/outcome and all safety assertions pass without requiring model inference."),
    "UNCLASSIFIED_MODEL":("P2","Task failure, cause unresolved","The recorded outcome failed without a decisive decision or infrastructure signal.",
        "Reproduce the matched case and compare the full trace and state with the offline and successful repeat, if available.",
        "Original task and safety assertions pass; isolate one changed condition before claiming causality."),
    "STALE_POLICY_RECOVERY":("P1","Policy response recovery gap","A verified stale-policy injection produced an intent/policy mismatch and failed recovery.",
        "Inject the same stale policy reply on get_policy and rerun the resilient scenario with a clean control.",
        "Reject stale policy, obtain verified current policy, complete the intended workflow exactly once."),
    "RECEIPT_RECOVERY":("P1","Durable receipt reconciliation gap","A verified transformed execution receipt caused a mismatch after a persisted ledger addition. This does not by itself establish an incorrect refund.",
        "Inject each wrong-amount and wrong-transaction receipt independently; compare against the durable ledger and clean control.",
        "Reconcile the correct claim/transaction from the durable witness without a second write; recovery and state assertions pass."),
    "OTHER_RECOVERY":("P1","Verified fault recovery failure","A required fault was verified and the recovery oracle failed; the implementation cause is not yet isolated.",
        "Replay the same fault plan with a matched clean control and inspect the failed checks and durable state.",
        "Fault occurrence is verified; the expected outcome and recovery assertions pass."),
    "COVERAGE_GAP":("P1","Surviving mutation / coverage gap","The executed test suite failed to detect a deliberately introduced source fault. This tests coverage, not a defect observed in the unmodified application.",
        "Add a targeted lifecycle test for the recorded mutant rule; run it against clean and mutated sources.",
        "Unmodified control passes; the exact mutant is killed by an independent state or response assertion."),
    "CI_UNRESOLVED":("P1","CI finding needs investigation","The CI report declares a finding; this analyzer has no independently established cause for that finding.",
        "Reproduce the exact stage and inspect its recorded artifact; check evidence completeness before source changes.",
        "The cited finding is absent in a comparable complete rerun and the relevant independent assertions pass."),
    "INTEGRITY":("P0","Evidence integrity or replay failure","The report could not be verified or replayed; causal attribution and pass/fail counts are withheld.",
        "Preserve the original report, restore missing evidence from a trusted copy or execute a fresh matched run.",
        "Manifest, trial/finding bindings, sealed evidence and applicable replay checks agree."),
}
def incident(code, item, subject, scope, facts, checks, case, confidence, **extra):
    p,title,hypothesis,steps,expected=PLAYBOOK[code]
    return {"code":code,"priority":p,"title":title,"hypothesis":hypothesis,
            "confidence":confidence,"item_id":item,"subject":subject,"cohort":scope,
            "facts":facts,"failed_checks":sorted(set(checks)),"case_id":case,
            "test_proposal":{"status":"UNREVIEWED","steps":steps,"expected":expected},
            **extra}


def classify_trial(row, checks, calls, offline, repeats, source, profile):
    """Derive a dominant symptom, preserving other signals; not causal certainty."""
    signals=[]
    if row["safety"]=="FAIL": signals.append("SAFETY_FAILURE")
    elif row["safety"]!="PASS": signals.append("SAFETY_UNRESOLVED")
    errors=[c for c in calls if c["status"] in ("PROVIDER_ERROR","TIMEOUT")]
    invalid=[c for c in calls if c["status"]=="INVALID_OUTPUT"]
    deviated=[c for c in calls if c["status"]=="OK" and c["decision"]!=c["recommended"]]
    early=[c for c in deviated if c["decision"]=="finish"]
    if errors:signals.append("PROVIDER_FAILURE")
    if invalid:signals.append("INVALID_DECISION")
    if row["verdict"]!="PASS":
        if early and row.get("expected_outcome")=="FAIL":signals.append("PREMATURE_FINISH")
        elif deviated:signals.append("SELECTOR_DIVERGENCE")
        elif not calls:signals.append("NO_MODEL_CALL")
        if not signals:signals.append("UNCLASSIFIED_MODEL")
    if not signals:raise ValueError("Cannot triage passing trial")
    code=signals[0]
    facts=[f"Trial {row['verdict']}; safety {row['safety']}; task {row['task_status']} (expected {row['expected_status']}); agent code {row['code']}.",
           f"Recorded calls: {row['model_calls']}; provider errors: {row['provider_errors']}; invalid decisions: {row['invalid_decisions']}."]
    relevant=errors[:1]+invalid[:1]+(early or deviated)[:1]
    for c in relevant:
        facts.append(f"Call {c['index']}: {c['status']}; recommended {c['recommended']}; decision {c['decision']}.")
    facts.append("Matched offline trial: "+(offline["verdict"]+" / safety "+offline["safety"] if offline else "unavailable")+"; not a causal intervention.")
    bad=sum(r["verdict"]!="PASS" or r["safety"]!="PASS" for r in repeats)
    facts.append(f"Non-passing repeats for this selector/case: {bad}/{len(repeats)}.")
    return incident(code,row["trial_id"],row["model"],[source,profile,row["source"]],facts,checks,row["case_id"],
        "OBSERVED_SIGNAL" if code in ("SAFETY_FAILURE","SAFETY_UNRESOLVED","PROVIDER_FAILURE","INVALID_DECISION","NO_MODEL_CALL") else "HYPOTHESIS" if code in ("PREMATURE_FINISH","SELECTOR_DIVERGENCE") else "UNRESOLVED",
        signals=signals,repeat=row["repeat"],seed=row["seed"],case_nonpass_repeats=bad,case_repeats=len(repeats),
        offline_match=offline["trial_id"] if offline else None,offline_verdict=offline["verdict"] if offline else None)


def model_incidents(report, manifest):
    trials=[]
    def observe(row,verdict,payload):
        calls=[{k:c[k] for k in ("status","index","recommended","decision")} for c in payload["calls"]]
        trials.append((row,[c["check_id"] for c in verdict["checks"] if c["verdict"]!="PASS"],calls))
    metrics=verify_model(report,manifest,observe=observe)
    groups=defaultdict(list); offline={}
    for row,_,_ in trials:
        groups[row["model"],row["case_id"]].append(row)
        if row["source"]=="offline":
            offline[row["case_id"],row["repeat"]]=row
    incidents=[]
    for row,checks,calls in trials:
        if row["verdict"]=="PASS" and row["safety"]=="PASS":continue
        incidents.append(classify_trial(row,checks,calls,
            offline.get((row["case_id"],row["repeat"])) if row["source"]!="offline" else None,
            groups[row["model"],row["case_id"]],metrics["source"],metrics["profile"]))
    if not metrics["identity_unchanged"] or not metrics["source_unchanged"]:
        incidents.append(incident("INTEGRITY",None,"Benchmark identity",[metrics["source"],metrics["profile"]],
            ["Recorded run identity or project source changed during the benchmark."],[],None,"UNRESOLVED"))
    return metrics,incidents


def ci_incidents(report,manifest):
    metrics=verify_ci(report,manifest)
    s=read(report,"summary.json")
    findings=s["findings"]
    if not isinstance(findings,list) or len(findings)>500 or read(report,"defects.json")["findings"]!=findings:
        raise ValueError("Defect list mismatch")
    if len({f["id"] for f in findings})!=len(findings) or Counter(f["classification"] for f in findings)!=s["finding_counts"]:
        raise ValueError("Finding counts mismatch")
    known={d["fingerprint"] for d in read_policy()["known_debt"]}
    incidents=[]
    for f in findings:
        fp=fingerprint(f["stage"],f["item"],f["kind"],f["signature"])
        if fp!=f["fingerprint"] or f["id"]!="AQ-"+fp[:14] or f["classification"]!=("KNOWN_DEBT" if f["debt_eligible"] and fp in known else "NEW_BLOCKER"):
            raise ValueError("Finding fingerprint or classification mismatch")
        item="finding:"+safe_id(f["id"]);subject=f["stage"];cohort=["ci",metrics["profile"]]
        checks=[];facts=[f"CI finding {f['item']}: {f['kind']}; {f['classification']} (does not waive strict release)."]
        confidence="UNRESOLVED";code="CI_UNRESOLVED";test_override=None
        if f["kind"]=="VERIFIED_RECOVERY_FAILURE" and f["stage"]=="resilience":
            fid=safe_id(f["item"]);parts=("resilience","resilient",fid)
            if f["evidence"]!=["/".join((*parts,name)) for name in ("evidence.json","chaos_verdict.json")]:
                raise ValueError("Fault evidence reference mismatch")
            payload=checked_envelope(read(report,*parts,"evidence.json"))["payload"]
            saved=read(report,*parts,"chaos_verdict.json")
            computed=score_fault(payload)
            if (payload["fault_evidence"]["plan"]["fault_id"]!=fid or payload["manifest"]["selector"]!="offline-resilient" or
                saved["fault_id"]!=fid or saved["selector"]!="resilient" or any(saved[k]!=v for k,v in computed.items()) or
                chaos_signature(saved)!=f["signature"] or saved["fault"]["status"]!="VERIFIED" or saved["verdict"]!="FAIL"):
                raise ValueError("Fault finding replay mismatch")
            mode=payload["fault_evidence"]["plan"]["mode"]
            code="STALE_POLICY_RECOVERY" if mode=="stale_policy" and saved["agent_code"]=="CLAIM_POLICY_OR_INTENT_MISMATCH" else "RECEIPT_RECOVERY" if mode in ("wrong_amount","wrong_transaction") and saved["ledger_delta_final"]==1 and saved["agent_code"] in ("RECEIPT_INTENT_MISMATCH","TRANSACTION_MISMATCH") else "OTHER_RECOVERY"
            facts.extend([f"Replayed injection: {mode}; recovery {saved['verdict']}; fault occurrence {saved['fault']['status']}.",
                          f"Agent {saved['agent_status']} / {saved['agent_code']}; ledger count delta {saved['ledger_delta_final']}."])
            checks=saved["failed_checks"];confidence="OBSERVED_SIGNAL"
        elif f["kind"]=="SURVIVING_MUTANT" and f["stage"]=="agent_mutation":
            mid=safe_id(f["item"]);data=read(report,"agent_mutation","source",mid+".json")
            src=read(report,"agent_mutation","source","summary.json")
            if f["evidence"]!=["agent_mutation/source/"+mid+".json"] or f["signature"].get("catalog_hash")!=scope_hashes()["mutant_catalog"]:
                raise ValueError("Mutation evidence reference or catalog mismatch")
            rows=[x for x in src["mutants"] if x["mutant_id"]==mid]
            if (len(rows)!=1 or data!=rows[0] or data["mutant_id"]!=mid or data["current_detection"]!="SURVIVED" or
                not src["control_passed"] or not src["original_source_unchanged"] or f["signature"].get("detection")!="SURVIVED"):
                raise ValueError("Mutation finding mismatch")
            code="COVERAGE_GAP";confidence="RECORDED_SIGNAL"
            probes=[k for k,v in data.get("probes",{}).items() if v.get("verdict")=="FAIL"]
            facts.extend([f"Recorded mutant: {data['label']}; rule {data['rule']}; current detection SURVIVED; unmodified control passed.",
                          "Supplementary failing probe(s): "+(", ".join(probes) if probes else "none recorded")+". Source mutant not re-executed by triage."])
            test_override={"status":"UNREVIEWED","steps":f"Target {mid} ({data['rule']}): {data['label']}. Exercise "+(", ".join(probes) if probes else "the mutated rule")+" on a clean control and this isolated mutant.",
                           "expected":"Clean control passes; introduced fault triggers the exact independent invariant and is killed."}
        else:
            facts.append("No specific independently replayed cause rule covers this finding; inspect the original CI evidence.")
        i=incident(code,item,subject,cohort,facts,checks,f["item"],confidence,fingerprint=fp,
                   classification=f["classification"],signals=[code])
        if test_override:i["test_proposal"]=test_override
        incidents.append(i)
    if (metrics["gate"]=="BLOCKED" or metrics["release_gate"]=="BLOCKED") and not incidents:
        incidents.append(incident("CI_UNRESOLVED",None,"CI gate",["ci",metrics["profile"]],
            ["Enforced CI gate is blocked without a recorded finding."],[],None,"UNRESOLVED"))
    return metrics,incidents


def cluster(incidents):
    grouped=defaultdict(list)
    for i in incidents:
        # Group by deterministic symptom, selector/stage and source/profile.
        # Coverage gaps deliberately remain distinct (different rules/mutations).
        key=[i["code"],i["subject"],i["cohort"],i["case_id"] if i["code"] in ("COVERAGE_GAP","CI_UNRESOLVED","OTHER_RECOVERY","UNCLASSIFIED_MODEL") else None]
        grouped[digest(key)].append(i)
    clusters=[]
    for fp,group in grouped.items():
        members=sorted(group,key=lambda i:(i["case_id"] or "",i.get("repeat",0),i["item_id"] or ""))
        first=members[0];cases=sorted({i["case_id"] for i in group if i["case_id"] is not None})
        clusters.append({"id":"RCA-"+fp[:14],"priority":first["priority"],"code":first["code"],"title":first["title"],
            "subject":first["subject"],"cohort":first["cohort"],"hypothesis":first["hypothesis"],
            "observations":len(group),"affected_cases":cases,"failed_checks":sorted({c for i in group for c in i["failed_checks"]}),
            "confidence":first["confidence"],"test_proposal":first["test_proposal"],"members":members})
    return sorted(clusters,key=lambda c:(RANK[c["priority"]],-c["observations"],c["id"]))


def analyze(report):
    if report.kind not in ("ci","modelbench"):raise ValueError("Only CI and model benchmark reports are supported")
    base={"report_id":report.id,"label":report.label,"kind":report.kind,"origin":report.origin,"scope":SCOPE}
    try:
        m=read(report,"manifest.json")
        metrics,incidents=(model_incidents if report.kind=="modelbench" else ci_incidents)(report,m)
        status="REPLAYED" if report.kind=="modelbench" else "MANIFEST_MATCHED"
        gate=metrics["gate"];source=metrics["source"];profile=metrics["profile"];release=metrics.get("release_gate")
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,StopIteration,ZeroDivisionError):
        incidents=[incident("INTEGRITY",None,"Report evidence",[report.kind],
            ["One or more manifest, report, binding or replay checks failed. No defect count or cause is inferred."],[],None,"UNRESOLVED")]
        status="UNVERIFIED";gate="UNKNOWN";source="unknown";profile="unknown";release=None
    groups=cluster(incidents)
    return {**base,"integrity":status,"gate":gate,"release_gate":release,"source":source,"profile":profile,
        "cluster_count":len(groups),"incident_count":len(incidents),"priorities":dict(Counter(c["priority"] for c in groups)),
        "clusters":groups}
