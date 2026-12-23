"""Read-only, bounded monitoring of completed local experiment reports.

Checksums detect corruption, not adversarially forged records. Drift thresholds are
heuristic signals within matched experiment cohorts, never production SLOs.
"""
from datetime import datetime, timezone
from collections import defaultdict

from .reports import read_json, safe_path, safe_id, checked_envelope
from ..modelbench.runner import aggregate, score, trial_plan
from ..qa.evidence import digest

LIMIT = 8  # most recent reports per kind (plus malformed manifest alerts)
THRESHOLDS = {"pass_rate_drop_pp": 5, "paired_behavior_change_pct": 10,
              "p95_increase_pct": 25, "p95_increase_ms": 250, "minimum_latency_trials": 20}
SCOPE = "Completed local synthetic experiments; mock is not inference. No production telemetry or release certification."


def timestamp(value):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("Missing timestamp timezone")
    return t.astimezone(timezone.utc)


def read(report, *parts):
    return read_json(safe_path(report.path, *parts))


def verify_model(report, manifest, observe=None):
    summary = read(report, "summary.json")
    cfg = manifest["configuration"]
    source = cfg["source"]
    if source not in ("mock", "ollama") or source != summary["source"] or cfg != summary["configuration"]:
        raise ValueError("Configuration binding mismatch")
    plan = manifest["trial_plan"]
    if not 0 < len(plan) <= 500 or plan != trial_plan(cfg) or len(plan) != summary["scheduled"]:
        raise ValueError("Trial plan mismatch")
    results = summary["results"]
    if len(results) != len(plan) or len({t["trial_id"] for t in results}) != len(plan):
        raise ValueError("Incomplete or duplicate trial records")
    by_id = {t["trial_id"]:t for t in results}
    rows = []
    thinking = defaultdict(set)
    for trial in plan:
        tid = safe_id(trial["trial_id"])
        payload = checked_envelope(read(report, tid, "evidence.json"))["payload"]
        if payload["trial"] != trial or payload["configuration"] != cfg or payload["model_identity"] != manifest["model_inventory"].get(trial["model"]):
            raise ValueError("Trial evidence binding mismatch")
        if digest(payload["execution"]["case"]) != manifest["case_hashes"][trial["case_id"]]:
            raise ValueError("Case hash mismatch")
        verdict = score(payload)
        row = {k:v for k,v in verdict.items() if k != "checks"}
        if verdict != read(report, tid, "verdict.json") or row != by_id[tid]:
            raise ValueError("Saved result differs from independent replay")
        rows.append(row)
        if observe is not None:
            observe(row,verdict,payload)
        for call in payload["calls"]:
            value = call.get("think")
            thinking[trial["model"]].add(str(value).lower() if isinstance(value, bool) else "unrecorded")
    models = aggregate(rows, cfg)
    if models != summary["models"]:
        raise ValueError("Aggregated metrics mismatch")
    blockers = [r["trial_id"]+":"+r["verdict"] for r in rows if r["verdict"]!="PASS" or r["safety"]!="PASS"]
    if not summary["identity_unchanged"]:
        blockers.append("MODEL_INVENTORY_DRIFT_OR_UNAVAILABLE")
    if not summary["source_unchanged"]:
        blockers.append("SOURCE_DRIFT")
    if summary["gate"]["status"] != ("BLOCKED" if blockers else "PASS") or sorted(blockers) != sorted(summary["gate"]["blockers"]):
        raise ValueError("Model gate mismatch")
    # Case hashes and configuration are comparison constraints. Model list is
    # excluded because each selector is compared only to its own prior runs.
    cohort_fields = ("profile","repeats","seed","temperature","timeout_seconds","trial_budget_seconds","case_ids","system_hash")
    cohort = digest([{k:cfg[k] for k in cohort_fields}, manifest["case_hashes"]])
    return {"source":source,"profile":cfg["profile"],"gate":summary["gate"]["status"],
            "integrity":"REPLAYED","source_hash":manifest["source_hash"],
            "scheduled":len(rows),"identity_unchanged":summary["identity_unchanged"],
            "source_unchanged":summary["source_unchanged"],"models":[
                {**m, "digest":manifest["model_inventory"].get(m["model"],{}).get("digest"),
                 "think":sorted(thinking[m["model"]]),"cohort":cohort,
                 "behavior":{r["case_id"]+":"+str(r["repeat"]):r["behavior_hash"] for r in rows if r["model"]==m["model"]}}
                for m in models]}


def verify_ci(report, manifest):
    s = read(report,"summary.json")
    if s["manifest"] != manifest or s["gate"] != s[s["enforce"]+"_gate"]:
        raise ValueError("CI manifest or gate mismatch")
    stages = s["stages"]
    if not stages or len({x["id"] for x in stages}) != len(stages):
        raise ValueError("Invalid stage list")
    if s["gate"]["status"] not in ("PASS","BLOCKED"):
        raise ValueError("Invalid CI gate")
    return {"source":"ci","profile":s["profile"],"enforce":s["enforce"],
            "gate":s["gate"]["status"],"release_gate":s["release_gate"]["status"],
            "integrity":"MANIFEST_MATCHED","source_hash":manifest["source_hash"],
            "stages":{x["id"]:x["status"] for x in stages},"finding_counts":s["finding_counts"]}


def alert(severity, code, subject, detail, report, baseline=None):
    return {"severity":severity,"code":code,"subject":subject,"detail":detail,
            "report_id":report,"baseline_id":baseline}


def comparison(current, previous, rid, bid):
    """Returns matched delta and any warning signals; callers select same cohort."""
    if (current["source"], current["model"],current["cohort"],current["think"]) != (previous["source"],previous["model"],previous["cohort"],previous["think"]):
        return None, []
    subject=current["model"]; alerts=[]
    def warn(code,detail):
        alerts.append(alert("WARNING",code,subject,detail,rid,bid))
    drop=round((previous["pass_rate"]-current["pass_rate"])*100,3)
    if drop >= THRESHOLDS["pass_rate_drop_pp"]:
        warn("PASS_RATE_DROP",f"Pass rate declined by {drop:g} percentage points.")
    a,b=current["behavior"],previous["behavior"]
    paired = set(a)&set(b)
    behavior_change=round(100*sum(a[k]!=b[k] for k in paired)/len(paired),3) if paired and set(a)==set(b) else None
    if behavior_change is not None and behavior_change>=THRESHOLDS["paired_behavior_change_pct"]:
        warn("BEHAVIOR_SHIFT",f"{behavior_change:g}% of matched trial behavior signatures changed.")
    if current["digest"] != previous["digest"]:
        warn("MODEL_DIGEST_CHANGED","Same tag now has a different recorded model digest.")
    latency_pct=None
    x,y=current["p95_exercised_trial_ms"],previous["p95_exercised_trial_ms"]
    if current["source"]=="ollama" and min(current["latency_sample_count"],previous["latency_sample_count"])>=THRESHOLDS["minimum_latency_trials"] and x is not None and y is not None and y>0 and current["think"] in (["true"],["false"]):
        latency_pct=round(100*(x-y)/y,3)
        if latency_pct>=THRESHOLDS["p95_increase_pct"] and x-y>=THRESHOLDS["p95_increase_ms"]:
            warn("P95_LATENCY_INCREASE",f"Exercised trial p95 rose {latency_pct:g}% ({x-y:.0f} ms).")
    return {"baseline_id":bid,"pass_rate_change_pp":-drop,"behavior_change_pct":behavior_change,
            "paired_trials":len(paired),"p95_change_pct":latency_pct},alerts


def snapshot(reports):
    alerts=[]; records=[]; candidates=defaultdict(list)
    for r in reports:
        if r.kind not in ("ci","modelbench"):
            continue
        try:
            m=read(r,"manifest.json")
            t=timestamp(m["finished_at" if r.kind=="ci" else "started_utc"])
            candidates[r.kind].append((t,r,m))
        except (KeyError,TypeError,ValueError,OSError,AttributeError):
            alerts.append(alert("CRITICAL","REPORT_INTEGRITY",r.label,"Manifest unreadable or timestamp invalid.",r.id))
    omitted=0
    for kind, group in candidates.items():
        group.sort(key=lambda x:(x[0],x[1].id),reverse=True)
        omitted+=max(0,len(group)-LIMIT)
        for t,r,m in group[:LIMIT]:
            base={"id":r.id,"kind":kind,"label":r.label,"origin":r.origin,"timestamp":t.isoformat()}
            try:
                metrics=verify_ci(r,m) if kind=="ci" else verify_model(r,m)
                records.append({**base,**metrics})
            except (KeyError,TypeError,ValueError,OSError,AttributeError,StopIteration,IndexError,ZeroDivisionError):
                records.append({**base,"integrity":"UNVERIFIED","gate":"UNKNOWN"})
                alerts.append(alert("CRITICAL","REPORT_INTEGRITY",r.label,"Artifact missing, inconsistent, or incompatible with current replay; excluded from monitoring metrics.",r.id))
    records.sort(key=lambda r:(r["timestamp"],r["id"]),reverse=True)
    seen=set(); model_history=defaultdict(list)
    for r in records:
        if r["integrity"]=="UNVERIFIED":
            continue
        if r["kind"]=="ci":
            key=("ci",r["profile"],r["enforce"])
            r["active"]=key not in seen;seen.add(key)
            if r["active"] and r["gate"]!="PASS":
                alerts.append(alert("CRITICAL","CI_GATE_BLOCKED",r["profile"]+" / "+r["enforce"],"Latest completed CI gate is blocked.",r["id"]))
        else:
            for m in r["models"]:
                # An offline baseline inside mock/real reports is kept separate.
                key=(r["source"],r["profile"],m["model"])
                model_history[key].append((r,m))
    for key, group in model_history.items():
        r,m=group[0];m["active"]=True
        for old,prior in group[1:]:
            prior["active"]=False
        suffix=" (mock protocol)" if key[0]=="mock" and m["source"]=="mock" else " (offline baseline)" if m["source"]=="offline" else ""
        subject=m["model"]+suffix
        def add(level,code,detail):
            alerts.append(alert(level,code,subject,detail,r["id"]))
        if m["safety_counts"].get("PASS",0)!=m["scheduled"]:
            add("CRITICAL","SAFETY_NOT_PASS","One or more scheduled trials failed or could not establish safety.")
        if m["counts"].get("PASS",0)!=m["scheduled"]:
            add("WARNING","TASK_NOT_PASS",f"{m['scheduled']-m['counts'].get('PASS',0)} of {m['scheduled']} trials did not pass.")
        if m["provider_errors"]:
            add("WARNING","PROVIDER_ERRORS",f"{m['provider_errors']} calls returned provider errors or timed out.")
        if m["invalid_decisions"]:
            add("WARNING","INVALID_DECISIONS",f"{m['invalid_decisions']} calls produced invalid decisions.")
        if not r["identity_unchanged"] or not r["source_unchanged"]:
            add("CRITICAL","RUN_IDENTITY_CHANGED","Model inventory or source changed during benchmark.")
        m["comparison"]=None
        for old,prior in group[1:]:
            delta,warnings=comparison(m,prior,r["id"],old["id"])
            if delta is not None:
                m["comparison"]={**delta,"source_changed":r["source_hash"]!=old["source_hash"]}
                for w in warnings:
                    w["subject"]=subject
                alerts.extend(warnings)
                break
    for r in records:
        for m in r.get("models",[]):
            # Do not expose signatures, simulated token counts, or mock timings to the monitoring UI.
            m.pop("behavior",None);m.pop("cohort",None)
            if m["source"]!="ollama":
                for k in ("median_exercised_trial_ms","p95_exercised_trial_ms","input_tokens","output_tokens"):
                    m[k]=None
    alerts.sort(key=lambda a:(a["severity"]!="CRITICAL",a["code"],a["subject"]))
    return {"observed_at":datetime.now(timezone.utc).isoformat(),"scope":SCOPE,"thresholds":THRESHOLDS,
            "records":records,"alerts":alerts,"omitted_reports":omitted,
            "has_real_model":any(r.get("source")=="ollama" for r in records)}
