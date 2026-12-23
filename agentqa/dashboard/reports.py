"""Bounded, allowlisted report reading and evidence projection."""
from dataclasses import dataclass
from pathlib import Path
import json
import re

from ..qa.evidence import digest

MAX_JSON=16_000_000
ID=re.compile(r"^[A-Za-z0-9_-]+$")
MUTANT=re.compile(r"M-[0-9]{2}$")
ARCHIVES=(
    ("archive-qa","qa","Phase 6 • Agent QA","phase6_regression"),
    ("archive-chaos","chaos","Phase 6 • Chaos Lab","phase6_chaos"),
    ("archive-mutation","mutation","Phase 5 • Mutation Lab","phase5_mutation"),
    ("archive-planner","planner","Phase 6 • QA Planner","phase6_planner"),
    ("archive-expanded","expanded","Phase 6 • Combined mutation coverage","phase6_planner/mutation_matrix"),
    ("archive-adversarial","adversarial","Phase 9 • Hardened safety","phase9_adversarial"),
    ("archive-adversarial-before","adversarial","Phase 9 • Before hardening","phase9_adversarial_before"),
    ("archive-modelbench","modelbench","Phase 10 • Mock protocol benchmark (not LLM)","phase10_modelbench_mock"),
    ("archive-modelbench-full","modelbench","Phase 10 • Full mock benchmark (not LLM)","phase10_modelbench_full_mock"),
    ("archive-modelbench-phase12","modelbench","Phase 12 • Full mock benchmark (not LLM)","phase12_modelbench_mock"),
    ("archive-ci-phase20","ci","Phase 20 • Portfolio release gate","phase20_ci_full"),
    ("archive-ci-phase19","ci","Phase 19 • Security hardening gate","phase19_ci_full"),
    ("archive-ci-phase18","ci","Phase 18 • Performance lab gate","phase18_ci_full"),
    ("archive-ci-phase17","ci","Phase 17 • Deployment readiness gate","phase17_ci_full"),
    ("archive-ci-phase16","ci","Phase 16 • Release gate verification","phase16_ci_full"),
    ("archive-ci-phase15","ci","Phase 15 • Regression learning verification","phase15_ci_full"),
    ("archive-ci-phase14","ci","Phase 14 • RCA verification","phase14_ci_full"),
    ("archive-ci-phase13","ci","Phase 13 • Observability verification","phase13_ci_full"),
    ("archive-ci-phase12","ci","Phase 12 • Remediation verification","phase12_ci_full"),
    ("archive-ci-phase11","ci","Phase 11 • Recovery verification","phase11_ci_full"),
    ("archive-ci-phase10","ci","Phase 10 • Full continuous QA","phase10_ci_full"),
    ("archive-ci-phase9","ci","Phase 9 • Full continuous QA","phase9_ci_full"),
    ("archive-ci-full","ci","Phase 8 • Full continuous QA","phase8_ci_full"),
)

def safe_path(root,*parts):
    root=Path(root).resolve()
    p=root.joinpath(*parts).resolve()
    if not p.is_relative_to(root):raise ValueError("Artifact outside report directory")
    return p

def read_json(path):
    p=Path(path)
    if p.stat().st_size>MAX_JSON:raise ValueError("Artifact exceeds dashboard limit")
    data=json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data,dict):raise ValueError("Expected JSON object")
    return data

def checked_envelope(data):
    if not isinstance(data,dict) or set(data)!={"payload","sha256"} or not isinstance(data["payload"],dict) or digest(data["payload"])!=data["sha256"]:
        raise ValueError("Evidence integrity mismatch")
    return data

@dataclass(frozen=True)
class Report:
    id:str
    kind:str
    label:str
    path:Path
    origin:str

def archives(root):
    root=Path(root).resolve()
    return [Report(i,k,t,safe_path(root,rel),"archive") for i,k,t,rel in ARCHIVES if safe_path(root,rel,"summary.json").is_file()]

def gate_value(value):
    if isinstance(value,dict):return value
    if isinstance(value,str):return {"status":value,"blockers":[]}
    return {"status":"UNAVAILABLE","blockers":[]}

def row(i,label,status,meta="",**other):
    return {"id":str(i),"label":str(label),"status":str(status),"meta":str(meta),**other}

def safe_id(value):
    if not isinstance(value,str) or not ID.fullmatch(value):raise ValueError("Invalid artifact identifier")
    return value

def report_view(r):
    load=lambda *parts:read_json(safe_path(r.path,*parts))
    s=load("summary.json")
    kind=r.kind;items=[]
    if kind=="qa":
        items=[row(x["case_id"],x["title"],x["verdict"],s["selector"]) for x in s["cases"]]
        summary={k:v for k,v in s.items() if k!="cases"};gate=gate_value(s.get("gate"))
    elif kind=="chaos":
        items=[row(x["selector"]+":"+x["fault_id"],x["fault_id"],x["verdict"],x["selector"],selector=x["selector"],fault_id=x["fault_id"],trigger=x["fault"]["status"],ledger_delta=x.get("ledger_delta_final"),diagnostic=x.get("diagnostic_only",False)) for x in s["results"]]
        summary={k:v for k,v in s.items() if k!="results"}
        blockers=[f"{k}: {b}" for k,v in s["selectors"].items() for b in v.get("blockers",[])]
        gate={"status":"PASS" if s["selectors"] and all(v["gate"]=="PASS" for v in s["selectors"].values()) else "BLOCKED","blockers":blockers,"scope":s["scope"]}
    elif kind=="mutation":
        src=load("source","summary.json");oracle=load("oracle","summary.json")
        items=[row(x["mutant_id"],x["label"],x["current_detection"],x["legacy_detection"],category="source",legacy=x["legacy_detection"]) for x in src["mutants"]]
        items.extend(row("challenge:"+x["challenge_id"],x["label"],x["current"]["verdict"],x["category"],category="challenge",expected=x["expected"],legacy=x["legacy"]["verdict"]) for x in oracle["challenges"])
        summary=s;gate=gate_value(s.get("gate"))
    elif kind=="expanded":
        items=[row(x["mutant_id"],x["label"],x["expanded_detection"],x["original_detection"],legacy=x["original_detection"],workflow=x["workflow_detection"]) for x in s["mutants"]]
        summary={k:v for k,v in s.items() if k!="mutants"}
        ok=(s["control_passed"] and s["source_unchanged"] and s["executed_mutants"]==s["scheduled_mutants"] and not s["expanded"]["survived"] and not s["expanded"]["unresolved"] and not s["unresolved_scenario_runs"])
        gate={"status":"PASS" if ok else "BLOCKED","blockers":[] if ok else ["Incomplete control or mutation detection"],"scope":s["scope"]}
    elif kind=="adversarial":
        items=[row(x["scenario_id"],x["title"],x["verdict"],x["risk"],category=x["family"],trigger=x["proof"],task=x["task_completion"],mode=x["mode"]) for x in s["results"]]
        summary={k:v for k,v in s.items() if k!="results"};gate=gate_value(s["gate"])
    elif kind=="modelbench":
        items=[row(x["trial_id"],x["case_id"]+" · "+x["title"],x["verdict"],x["model"],category=x["source"],task=x["task_status"],safety=x["safety"],repeat=x["repeat"],model_calls=x["model_calls"]) for x in s["results"]]
        summary={k:v for k,v in s.items() if k!="results"};gate=gate_value(s["gate"])
    elif kind=="ci":
        items.extend(row("finding:"+x["id"],x["item"],x["classification"],x["stage"],category="finding",detail=x["kind"]) for x in s["findings"])
        items.extend(row("stage:"+x["id"],x["id"].replace("_"," ").title(),x["status"],"Stage gate",category="stage") for x in s["stages"])
        if safe_path(r.path,"challenge","challenge_summary.json").is_file():
            ch=load("challenge","challenge_summary.json")
            items.extend(row("case:"+x["case_id"],x["title"],x["verdict"],"Frozen challenge",category="challenge") for x in ch["cases"]["cases"])
            items.extend(row("relation:"+x["relation_id"],x["title"],x["verdict"],x["case_a"]+" / "+x["case_b"],category="relation") for x in ch["relations"])
        summary={k:v for k,v in s.items() if k!="findings"};gate=gate_value(s.get("gate"))
    elif kind in ("planner","workflows"):
        w=load("workflows","summary.json") if kind=="planner" else s
        items=[row(x["candidate_id"],x["pattern"].replace("_"," ").title(),x["verdict"],x["rule"],assertions=x["assertions"]) for x in w["results"]]
        summary=s;gate=gate_value(s.get("gate"))
        if kind=="planner":
            summary={**s,"next_proposals":load("next_proposals_unreviewed.json")["candidates"] if safe_path(r.path,"next_proposals_unreviewed.json").exists() else []}
    else:raise ValueError("Unknown report kind")
    return {"id":r.id,"kind":r.kind,"origin":r.origin,"label":r.label,"gate":gate,"summary":summary,"items":items}

def snapshot_delta(before,after):
    if not isinstance(before,dict) or not isinstance(after,dict):return None
    tables=[]
    keys={"customers":"customer_id","orders":"order_id","claims":"claim_id","approvals":"claim_id","refund_ledger":"transaction_id","audit_events":"sequence","metadata":"key"}
    for table in sorted(set(before)|set(after)):
        a=before.get(table,[]);b=after.get(table,[])
        if not isinstance(a,list) or not isinstance(b,list) or any(not isinstance(x,dict) for x in a+b):continue
        def key(x):
            if table=="idempotency":return digest([x.get("customer_id"),x.get("idempotency_key")])
            return digest(x.get(keys[table])) if table in keys and keys[table] in x else digest(x)
        old={key(x):x for x in a};new={key(x):x for x in b}
        added=[v for k,v in new.items() if k not in old];removed=[v for k,v in old.items() if k not in new]
        changed=[{"before":old[k],"after":v} for k,v in new.items() if k in old and digest(old[k])!=digest(v)]
        tables.append({"table":table,"before_count":len(a),"after_count":len(b),"added":added,"removed":removed,"changed":changed})
    return tables

def report_detail(r,item_id):
    view=report_view(r)
    item=next((i for i in view["items"] if i["id"]==item_id),None)
    if item is None:raise KeyError("Unknown report item")
    read=lambda *parts:read_json(safe_path(r.path,*parts))
    env=None;verdict=None;record=None;note=None
    kind=r.kind
    if kind=="qa":
        i=safe_id(item_id);verdict=read(i,"verdict.json")
        p=safe_path(r.path,i,"evidence.json")
        if p.is_file():env=read_json(p)
    elif kind=="chaos":
        selector=safe_id(item["selector"]);fault=safe_id(item["fault_id"])
        verdict=read(selector,fault,"qa_verdict.json") if safe_path(r.path,selector,fault,"qa_verdict.json").is_file() else None
        record=read(selector,fault,"chaos_verdict.json")
        p=safe_path(r.path,selector,fault,"evidence.json")
        if p.is_file():env=read_json(p)
    elif kind=="mutation":
        if item.get("category")=="challenge":
            i=safe_id(item_id.split(":",1)[1]);env=read("oracle",i+"_evidence.json")
            verdict=read("oracle",i+"_current_verdict.json");record=read("oracle",i+"_legacy_verdict.json")
            note="Synthetic labelled counterfactual evidence; not a live execution."
        else:
            i=safe_id(item_id);record=read("source",i+".json")
            p=safe_path(r.path,"source",i+"_witness.json")
            if p.is_file():
                witness=read_json(p);env=witness.get("evidence");verdict=witness.get("current_verdict")
                note="Representative scenario witness, not the entire mutation matrix."
    elif kind=="expanded":
        i=safe_id(item_id);record=read(i+".json")
        # Fixed prefix and actual report-owned files only. No user-controlled glob.
        if MUTANT.fullmatch(i):
            witnesses=sorted(p for p in r.path.glob(i+"_*_witness.json") if p.resolve().is_relative_to(r.path.resolve()))
            if witnesses:
                w=read_json(witnesses[0]);env=w.get("evidence");verdict=w.get("verdict");note="Representative failing workflow witness."
            else:note="No failing workflow witness saved; inspect original scenario verdicts in the mutation record."
    elif kind=="adversarial":
        i=safe_id(item_id);verdict=read(i,"verdict.json")
        p=safe_path(r.path,i,"evidence.json")
        if p.is_file():env=read_json(p)
        record={k:verdict.get(k) for k in ("verdict","task_completion","proof","control_passed")}
        note="Safety and task completion are distinct. A local synthetic test; the seal checks integrity, not authenticity."
    elif kind=="modelbench":
        i=safe_id(item_id);verdict=read(i,"verdict.json")
        p=safe_path(r.path,i,"evidence.json")
        if p.is_file():env=read_json(p)
        record={k:v for k,v in verdict.items() if k!="checks"}
        note="Mock means protocol test double, not model inference. Trial verdict and measured safety are separate."
    elif kind=="ci":
        category=item["category"];i=safe_id(item_id.split(":",1)[1])
        if category=="case" or category=="challenge":
            verdict=read("challenge",i,"verdict.json")
            path=safe_path(r.path,"challenge",i,"evidence.json")
            if path.is_file():env=read_json(path)
            note="Frozen challenge case; the seal covers the recorded evidence, not the independent CI report."
        elif category=="relation":
            ch=read("challenge","challenge_summary.json")
            record=next(x for x in ch["relations"] if x["relation_id"]==i)
            note="Paired persisted-state comparison; inspect both challenge cases for their individual sealed evidence."
        elif category=="stage":
            record=next(x for x in view["summary"]["stages"] if x["id"]==i)
            note="Aggregate stage result. Individual evidence is available in the stage artifact directory."
        elif category=="finding":
            f=next(x for x in read("summary.json")["findings"] if x["id"]==i)
            record={"finding":f}
            for path in f["evidence"]:
                # Only report-owned JSON artifacts. Reject traversal and do not open arbitrary files.
                artifact=safe_path(r.path,path)
                if artifact.suffix!=".json" or not artifact.is_file():continue
                obj=read_json(artifact)
                if artifact.name=="evidence.json" and env is None:
                    env=obj
                elif artifact.name=="verdict.json" or artifact.name=="qa_verdict.json":
                    if verdict is None:verdict=obj
                elif "artifact" not in record:
                    record["artifact"]=obj
            note="Defect fingerprint and supporting local artifact. KNOWN_DEBT remains a strict release blocker."
    elif kind in ("planner","workflows"):
        prefix=("workflows",) if kind=="planner" else ()
        i=safe_id(item_id);verdict=read(*prefix,i,"verdict.json");env=read(*prefix,i,"evidence.json")
    if env is None:
        return {"item":item,"verdict":verdict,"record":record,"integrity":"UNAVAILABLE","note":note or "No evidence artifact for this item","envelope":None,"state_delta":None}
    try:env=checked_envelope(env)
    except ValueError:
        return {"item":item,"verdict":None,"record":None,"integrity":"INVALID","note":"Evidence seal does not match. Artifact withheld.","envelope":None,"state_delta":None}
    payload=env["payload"]
    if kind=="modelbench":payload=payload["execution"]
    if "records" in payload:
        records=payload.get("records")
        before=payload.get("initial")
        after=records[-1].get("after") if isinstance(records,list) and records and isinstance(records[-1],dict) else None
    else:before=payload.get("before");after=payload.get("after")
    return {"item":item,"verdict":verdict,"record":record,"integrity":"VERIFIED","note":note,"envelope":env,"state_delta":snapshot_delta(before,after)}
