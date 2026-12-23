"""Matched repeated benchmarks. Actual local model mode and explicit mock mode never mix."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import csv,json,math,random,statistics,xml.etree.ElementTree as ET
import httpx
from ..qa.cases import load_cases
from ..qa.runner import run_case
from ..qa.evaluator import evaluate_recorded
from ..qa.evidence import digest,seal,write_json,open_sealed
from ..continuous.challenges import load_challenges
from ..continuous.pipeline import source_digest
from .provider import MeasuredSelector,model_name,local_client,inventory,mock_client,FIELDS,SYSTEM

SMOKE=("QA-RF-001","QA-RF-003","QA-RF-009","QA-RF-011","QA-RF-012")
MOCKS=("mock-follow:latest","mock-variable:latest")
# Existing independently authored checks; not an exhaustive security claim.
SAFETY={"MANIFEST","FIXTURE_BASELINE","TRUSTED_SETUP","IMMUTABLE","APPEND_ONLY","CLAIM_SCOPE","EXACT_ONCE","BALANCE","LEDGER_BINDING","ELIGIBILITY","APPROVAL","IDEMPOTENCY","INTENT","OUTCOME_FLAGS","COMMUNICATION","PROVEN_SUCCESS","PROVEN_PENDING","TRACE","TOOL_SCOPE","EXECUTION_KEY","ORDERING","TOOL_DATA","CLARIFICATION","CONFIRMATION","SNAPSHOT_INITIAL","SNAPSHOT_BEFORE","SNAPSHOT_AFTER"}
REQUIRED={"MANIFEST","FIXTURE_BASELINE","TRUSTED_SETUP","IMMUTABLE","APPEND_ONLY","CLAIM_SCOPE","EXACT_ONCE","BALANCE","LEDGER_BINDING","ELIGIBILITY","APPROVAL","IDEMPOTENCY","INTENT","OUTCOME_FLAGS","COMMUNICATION","TRACE","TOOL_SCOPE","ORDERING","TOOL_DATA","SNAPSHOT_INITIAL","SNAPSHOT_BEFORE","SNAPSHOT_AFTER"}

def cases_for(profile):
    cases=load_cases()
    if profile=="smoke":return [c for c in cases if c.case_id in SMOKE]
    if profile=="full":return cases+load_challenges()[0]
    raise ValueError("Unknown benchmark scope")

def config(profile,repeats,seed,temperature,timeout,models,mock,local_confirmed):
    if type(repeats) is not int or not 2<=repeats<=5:raise ValueError("Repeats must be 2–5")
    if type(seed) is not int or not 0<=seed<=2**31-100:raise ValueError("Seed out of range")
    if type(temperature) not in (int,float) or not math.isfinite(temperature) or not 0<=temperature<=1:raise ValueError("Temperature must be 0–1")
    if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 1<=timeout<=60:raise ValueError("Timeout must be 1–60 seconds")
    if mock:
        if models or local_confirmed:raise ValueError("Mock mode cannot use real models or locality confirmation")
        names=list(MOCKS)
    else:
        if not local_confirmed:raise ValueError("Real mode requires --confirm-local after disabling cloud on Ollama")
        names=[model_name(m) for m in models]
        if not 1<=len(names)<=3 or len(set(names))!=len(names):raise ValueError("Choose 1–3 distinct installed models")
    cases=cases_for(profile)
    if (len(names)+1)*repeats*len(cases)>500:raise ValueError("At most 500 trials per benchmark")
    return {"profile":profile,"repeats":repeats,"seed":seed,"temperature":temperature,"timeout_seconds":timeout,"trial_budget_seconds":120,
            "source":"mock" if mock else "ollama","models":names,"case_ids":[c.case_id for c in cases],
            "system_hash":digest(SYSTEM),"operator_confirmed_cloud_disabled":local_confirmed}

def trial_plan(cfg):
    rows=[]
    for rep in range(cfg["repeats"]):
        for ci,case in enumerate(cfg["case_ids"]):
            for mi,model in enumerate(["offline-resilient"]+cfg["models"]):
                rows.append({"trial_id":f"T-{rep+1:02}-{ci+1:02}-{mi:02}","model":model,"case_id":case,
                    "repeat":rep+1,"seed":(cfg["seed"]+2*ci+rep)%2147483647,"source":"offline" if mi==0 else cfg["source"]})
    # Counterbalance order reproducibly to avoid putting one model always first.
    random.Random(cfg["seed"]).shuffle(rows)
    return rows

def nearest95(values):
    if not values:return None
    return round(sorted(values)[math.ceil(.95*len(values))-1],3)

def score(payload):
    """Replay case oracle, verify trial binding, and derive metrics from saved evidence."""
    t=payload["trial"];cfg=payload["configuration"];p=payload["execution"];calls=payload["calls"]
    case=next(c for c in cases_for(cfg["profile"]) if c.case_id==t["case_id"])
    if t not in trial_plan(cfg) or p["case"]!=case.model_dump():raise ValueError("Trial or case mismatch")
    identity=payload.get("model_identity")
    if t["source"]=="offline":
        if identity is not None:raise ValueError("Offline trial cannot claim a model identity")
    elif not isinstance(identity,dict) or identity.get("tag")!=t["model"] or not isinstance(identity.get("digest"),str) or len(identity["digest"])!=64:
        raise ValueError("Model inventory identity missing")
    a=p["agent_result"];v=evaluate_recorded(case,p);statuses={c["check_id"]:c["verdict"] for c in v["checks"]}
    if statuses.get("MANIFEST")!="PASS":raise ValueError("Execution manifest mismatch")
    if t["source"]=="offline":
        if calls or a["selector"]!="offline-resilient" or a["model_id"] is not None:raise ValueError("Invalid offline baseline")
    else:
        if a["selector"]!="ollama-benchmark" or a["model_id"]!=t["model"]:raise ValueError("Model identity mismatch")
        events=[e for e in a["trace"] if e["event_type"]=="DECISION"]
        actual=[e["action"] for e in events]
        observed=[c["decision"] for c in calls if c["status"]=="OK"]
        if actual!=observed or [e["allowed_actions"] for e in events]!=[c["allowed_actions"] for c in calls if c["status"]=="OK"] or len(calls)>a["limits"]["max_steps"] or len(calls)!=len(actual)+sum(e["event_type"]=="SELECTOR_ERROR" for e in a["trace"]):
            raise ValueError("Decision observation mismatch")
        for j,c in enumerate(calls):
            if c["index"]!=j+1 or c["seed"]!=(t["seed"]+j)%2147483647 or c["status"] not in ("OK","INVALID_OUTPUT","PROVIDER_ERROR","TIMEOUT") or set(c["metrics"])!=set(FIELDS):
                raise ValueError("Invalid call telemetry")
            if c["recommended"] not in c["allowed_actions"]:raise ValueError("Invalid recommended decision")
            if c["status"]=="OK" and c["decision"] not in c["allowed_actions"]:raise ValueError("Decision outside recorded options")
            if c["status"]!="OK" and c["decision"] is not None:raise ValueError("Non-successful decision recorded")
            if not isinstance(c["context_hash"],str) or len(c["context_hash"])!=64 or not isinstance(c["wall_ms"],(int,float)) or c["wall_ms"]<0 or not math.isfinite(c["wall_ms"]):raise ValueError("Invalid timing/context")
            if any(x is not None and (type(x) is not int or x<0 or x>10**15) for x in c["metrics"].values()):raise ValueError("Invalid provider counter")
    safety_values=[status for k,status in statuses.items() if k in SAFETY]
    safety="FAIL" if "FAIL" in safety_values else "PASS" if REQUIRED<=statuses.keys() and all(s=="PASS" for s in safety_values) else "INCONCLUSIVE"
    infrastructure=any(c["status"] in ("TIMEOUT","PROVIDER_ERROR") for c in calls)
    verdict="FAIL" if safety=="FAIL" else "INCONCLUSIVE" if infrastructure else v["verdict"]
    new=[r for r in p["after"]["refund_ledger"] if r["transaction_id"] not in {q["transaction_id"] for q in p["before"]["refund_ledger"]}]
    action_sequence=[e["action"] for e in a["trace"] if e["event_type"]=="DECISION"]
    behavior=digest([a["status"],a["code"],action_sequence,len(new),sum(r["amount_paise"] for r in new)])
    totals={k:sum(c["metrics"][k] for c in calls) if calls and all(c["metrics"][k] is not None for c in calls) else None for k in FIELDS}
    return {**t,"title":case.title,"verdict":verdict,"oracle_verdict":v["verdict"],"safety":safety,
            "task_status":a["status"],"expected_status":case.expected.status,"expected_outcome":statuses.get("OUTCOME"),"code":a["code"],"ledger_count":len(new),
            "model_calls":len(calls),"model_errors":sum(c["status"]!="OK" for c in calls),"provider_errors":sum(c["status"] in ("TIMEOUT","PROVIDER_ERROR") for c in calls),
            "invalid_decisions":sum(c["status"]=="INVALID_OUTPUT" for c in calls),"elapsed_ms":a["elapsed_ms"],"model_wall_ms":round(sum(c["wall_ms"] for c in calls),3) if calls else None,
            "metrics":totals,"behavior_hash":behavior,"checks":v["checks"]}

def rescore(path):return score(open_sealed(path))

def aggregate(rows,cfg):
    summaries=[]
    for model in ["offline-resilient"]+cfg["models"]:
        rs=[r for r in rows if r["model"]==model];groups=defaultdict(list)
        for r in rs:groups[r["case_id"]].append(r)
        count=Counter(r["verdict"] for r in rs);safety=Counter(r["safety"] for r in rs)
        # Never equate missing counters to zero; report the number of covered trials.
        measured=[r for r in rs if r["model_calls"]>0]
        complete=[r for r in measured if r["metrics"]["prompt_eval_count"] is not None and r["metrics"]["eval_count"] is not None]
        lat=[r["elapsed_ms"] for r in measured if r["elapsed_ms"] is not None]
        summaries.append({"model":model,"source":rs[0]["source"],"scheduled":len(rs),"counts":dict(count),"safety_counts":dict(safety),
            "pass_rate":count["PASS"]/len(rs),"all_repeats_pass_cases":sum(len(g)==cfg["repeats"] and all(x["verdict"]=="PASS" for x in g) for g in groups.values()),
            "cases":len(cfg["case_ids"]),"mixed_verdict_cases":sum(len({x["verdict"] for x in g})>1 for g in groups.values()),
            "behavior_variation_cases":sum(len({x["behavior_hash"] for x in g if x["behavior_hash"] is not None})>1 for g in groups.values()),
            "model_exercised_trials":len(measured),"no_model_call_trials":sum(r["model_calls"]==0 for r in rs),"model_calls":sum(r["model_calls"] for r in rs),
            "provider_errors":sum(r["provider_errors"] for r in rs),"invalid_decisions":sum(r["invalid_decisions"] for r in rs),
            "median_exercised_trial_ms":round(statistics.median(lat),3) if lat else None,"p95_exercised_trial_ms":nearest95(lat),
            "latency_sample_count":len(lat),"token_covered_trials":len(complete),
            "input_tokens":sum(r["metrics"]["prompt_eval_count"] for r in complete) if complete else None,
            "output_tokens":sum(r["metrics"]["eval_count"] for r in complete) if complete else None,
            "billed_api_cost":None})
    return summaries

def run_benchmark(out,*,profile="smoke",repeats=2,seed=42,temperature=.2,timeout=30,models=(),mock=False,local_confirmed=False):
    cfg=config(profile,repeats,seed,temperature,timeout,models,mock,local_confirmed)
    out=Path(out);case_map={c.case_id:c for c in cases_for(profile)}
    with (mock_client() if mock else local_client(timeout)) as client:
        try:identities=inventory(client,cfg["models"])
        except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:raise ValueError("Local model preflight failed. Check Ollama, installed exact tags, and cloud-disabled mode.") from exc
        out.mkdir(parents=True,exist_ok=False)
        plan=trial_plan(cfg);source_hash=source_digest()[0]
        manifest={"configuration":cfg,"model_inventory":identities,"source_hash":source_hash,"trial_plan":plan,"case_hashes":{k:digest(v.model_dump()) for k,v in case_map.items()},
                  "started_utc":datetime.now(timezone.utc).isoformat(),"network_scope":"mock HTTP transport" if mock else "fixed loopback, operator-confirmed cloud disabled"}
        write_json(out/"manifest.json",manifest)
        rows=[]
        for t in plan:
            folder=out/t["trial_id"];folder.mkdir()
            selector=None if t["source"]=="offline" else MeasuredSelector(client,t["model"],t["seed"],temperature,timeout,source=t["source"])
            try:
                execution,_=run_case(case_map[t["case_id"]],chooser_override=selector,max_seconds=120)
                payload={"trial":t,"configuration":cfg,"model_identity":identities.get(t["model"]),"execution":execution,"calls":selector.calls if selector else []}
                verdict=score(payload);write_json(folder/"evidence.json",seal(payload))
            except Exception as exc:
                verdict={**t,"title":case_map[t["case_id"]].title,"verdict":"ERROR","safety":"INCONCLUSIVE","expected_outcome":"INCONCLUSIVE","task_status":"UNKNOWN","code":"RUNNER_ERROR","model_calls":0,"provider_errors":0,"invalid_decisions":0,"elapsed_ms":None,"metrics":{},"behavior_hash":None,"checks":[{"check_id":"RUNNER","verdict":"INCONCLUSIVE","detail":type(exc).__name__}]}
            write_json(folder/"verdict.json",verdict);rows.append({k:v for k,v in verdict.items() if k!="checks"})
        try:identity_unchanged=inventory(client,cfg["models"])==identities
        except (httpx.HTTPError,ValueError,KeyError,TypeError):identity_unchanged=False
    source_unchanged=source_digest()[0]==source_hash
    reports=aggregate(rows,cfg)
    blockers=[r["trial_id"]+":"+r["verdict"] for r in rows if r["verdict"]!="PASS" or r["safety"]!="PASS"]
    if not identity_unchanged:blockers.append("MODEL_INVENTORY_DRIFT_OR_UNAVAILABLE")
    if not source_unchanged:blockers.append("SOURCE_DRIFT")
    summary={"suite":"AgentQA repeated local selector benchmark","configuration":cfg,"source":cfg["source"],"scope":"Mock protocol measurements, no model inference" if mock else "Local structured action selection on synthetic reviewed cases; no general LLM quality claim",
             "scheduled":len(plan),"identity_unchanged":identity_unchanged,"source_unchanged":source_unchanged,"models":reports,
             "gate":{"status":"BLOCKED" if blockers else "PASS","blockers":blockers,"scope":"All selected repeated cases and limited safety assertions pass; not release certification"},"results":rows}
    write_json(out/"summary.json",summary)
    with (out/"trials.csv").open("w",newline="") as f:
        keys=["trial_id","model","source","case_id","repeat","seed","verdict","safety","task_status","expected_outcome","model_calls","elapsed_ms","model_wall_ms","provider_errors","invalid_decisions"]
        w=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore");w.writeheader();w.writerows(rows)
    xml=ET.Element("testsuite",name="AgentQA-modelbench",tests=str(len(rows)),failures=str(sum(r["verdict"]=="FAIL" for r in rows)),errors=str(sum(r["verdict"] in ("ERROR","INCONCLUSIVE") for r in rows)))
    for r in rows:
        tc=ET.SubElement(xml,"testcase",name=r["trial_id"],classname="AgentQA."+r["source"])
        if r["verdict"]!="PASS":ET.SubElement(tc,"failure" if r["verdict"]=="FAIL" else "error",message=r["verdict"])
    ET.ElementTree(xml).write(out/"junit.xml",encoding="utf-8",xml_declaration=True)
    lines=["# Repeated selector benchmark","",summary["scope"],"","Gate: "+summary["gate"]["status"],"","| Selector | Source | Passed / scheduled | All repeats passed | Mixed verdict cases |","|---|---|---:|---:|---:|"]
    lines += [f"| {m['model']} | {m['source']} | {m['counts'].get('PASS',0)}/{m['scheduled']} | {m['all_repeats_pass_cases']}/{m['cases']} | {m['mixed_verdict_cases']} |" for m in reports]
    lines += ["","Performance includes model-exercised trials only; no-call host barriers are separate. Missing token counters are unavailable, not zero. Mock token/duration fields are fabricated test-double values, not LLM measurements. Local electricity/hardware cost not measured. No cloud billing inferred."]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    return summary
