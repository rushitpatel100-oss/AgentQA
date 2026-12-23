"""Run two different quality measurements: labelled evidence and executable mutants."""
from collections import Counter
from copy import deepcopy
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import json
import shutil
import subprocess
import sys

from . import MUTATION_VERSION
from .catalog import CATALOG,apply_mutant
from .lifecycle import IDS as LIFECYCLE_IDS,score as lifecycle_score
from ..qa.evidence import open_sealed
from .challenges import make_corpus
from ..qa import EVALUATOR_VERSION
from ..qa.cases import Case
from ..qa.evaluator import evaluate
from ..qa.evaluator_v040 import evaluate as legacy_evaluate
from ..qa.evidence import write_json,seal

def challenge_stats(rows,key):
    matrix={x:{y:0 for y in ("PASS","FAIL","INCONCLUSIVE","ERROR")} for x in ("PASS","FAIL","INCONCLUSIVE")}
    for row in rows:matrix[row["expected"]][row[key]["verdict"]]+=1
    tp=matrix["FAIL"]["FAIL"];fn=matrix["FAIL"]["PASS"];fp=matrix["PASS"]["FAIL"];tn=matrix["PASS"]["PASS"]
    total=len(rows);matched=sum(matrix[x][x] for x in matrix)
    def rate(a,b):return round(a/b,4) if b else None
    return {"total":total,"matched":matched,"exact_verdict_accuracy":rate(matched,total),
            "true_positives":tp,"false_negatives":fn,"false_positives":fp,"true_negatives":tn,
            "defect_recall":rate(tp,sum(matrix["FAIL"].values())),"defect_precision":rate(tp,tp+fp),
            "valid_acceptance":rate(tn,sum(matrix["PASS"].values())),
            "incomplete_correct":matrix["INCONCLUSIVE"]["INCONCLUSIVE"],"confusion_matrix":matrix,
            "other_unresolved":sum(matrix[x][v] for x in ("PASS","FAIL") for v in ("INCONCLUSIVE","ERROR"))}

def oracle_benchmark(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for ch in make_corpus():
        p=deepcopy(ch.payload)
        case=Case.model_validate(p["case"])
        results={}
        for key,version,fn in (("legacy","0.4.0",legacy_evaluate),("current",EVALUATOR_VERSION,evaluate)):
            q=deepcopy(p);q["manifest"]["evaluator_version"]=version
            try:
                verdict=fn(case,q)
                results[key]={"verdict":verdict["verdict"],"nonpass":[x["check_id"] for x in verdict["checks"] if x["verdict"]!="PASS"]}
                write_json(out/(ch.challenge_id+"_"+key+"_verdict.json"),verdict)
            except Exception as exc:
                results[key]={"verdict":"ERROR","exception_type":type(exc).__name__}
        p["manifest"]["evaluator_version"]=EVALUATOR_VERSION
        write_json(out/(ch.challenge_id+"_evidence.json"),seal(p))
        rows.append({"challenge_id":ch.challenge_id,"label":ch.label,"category":ch.category,"expected":ch.expected,"case_id":ch.case_id,**results})
    result={"scope":"Developer-authored labelled evidence challenge set; same corpus used for repair, not independent holdout.",
            "legacy_version":"0.4.0","current_version":EVALUATOR_VERSION,
            "legacy":challenge_stats(rows,"legacy"),"current":challenge_stats(rows,"current"),"challenges":rows}
    write_json(out/"summary.json",result)
    return result

def _classification(rows,key):
    verdicts=[x[key] for x in rows]
    if "FAIL" in verdicts:return "KILLED"
    if any(v!="PASS" for v in verdicts) or not verdicts:return "UNRESOLVED"
    return "SURVIVED"

def _stats(rows,key):
    counts=Counter(x[key] for x in rows)
    killed=counts["KILLED"];survived=counts["SURVIVED"];unresolved=counts["UNRESOLVED"]
    return {"total":len(rows),"killed":killed,"survived":survived,"unresolved":unresolved,
            "conclusive_mutation_score":round(killed/(killed+survived),4) if killed+survived else None,
            "all_scheduled_detection_rate":round(killed/len(rows),4) if rows else None}

def source_benchmark(out,mutants=CATALOG):
    mutants=tuple(mutants)
    if not mutants or any(m not in CATALOG for m in mutants) or len({m.mutant_id for m in mutants})!=len(mutants):
        raise ValueError("Nonempty unique reviewed source mutants required")
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    package=Path(__file__).resolve().parents[1]
    source_paths={m.relative_path:hashlib.sha256((package/m.relative_path).read_bytes()).hexdigest() for m in CATALOG}
    rows=[];baseline_ok=False
    for mutant in [None,*mutants]:
        mid=mutant.mutant_id if mutant else "CONTROL"
        record={"mutant_id":mid,"label":mutant.label if mutant else "Unmodified package","rule":mutant.rule if mutant else None}
        with TemporaryDirectory(prefix="agentqa-source-mutant-") as tmp:
            clone=Path(tmp)/"agentqa"
            shutil.copytree(package,clone,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
            try:
                if mutant:record["edit"]=apply_mutant(clone,mutant)
                env={k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME")}
                env["PYTHONDONTWRITEBYTECODE"]="1"
                run=subprocess.run([sys.executable,"-m","agentqa.mutation.worker"],cwd=tmp,env=env,capture_output=True,text=True,timeout=45)
                if run.returncode:raise RuntimeError("Worker failure")
                data=json.loads(run.stdout)
                if len(data["scenarios"])!=17 or len({x["scenario"] for x in data["scenarios"]})!=17 or len(data["probes"])!=3:
                    raise ValueError("Incomplete worker result")
                record["scenarios"]=data["scenarios"];record["probes"]=data["probes"]
                record["legacy_detection"]=_classification(data["scenarios"],"legacy")
                record["current_detection"]=_classification(data["scenarios"],"current")
                record["supplementary_probe_detection"]=_classification([{"v":p["verdict"]} for p in data["probes"].values()],"v")
                if len(data["lifecycle"])!=len(LIFECYCLE_IDS) or {r["scenario"] for r in data["lifecycle"]}!=set(LIFECYCLE_IDS) or len(data["lifecycle_evidence"])!=len(LIFECYCLE_IDS):
                    raise ValueError("Incomplete lifecycle evidence")
                record["lifecycle"]=data["lifecycle"]
                for env in data["lifecycle_evidence"]:
                    name=env["payload"]["scenario"]
                    if name not in LIFECYCLE_IDS:raise ValueError("Unknown lifecycle test")
                    path=out/(mid+"_"+name+".json")
                    write_json(path,env)
                    if lifecycle_score(open_sealed(path))!=next(r for r in record["lifecycle"] if r["scenario"]==name):
                        raise ValueError("Lifecycle rescore disagreement")
                lifecycle_rows=record["lifecycle"]
                record["lifecycle_detection"]=_classification(lifecycle_rows,"verdict")
                verdicts=[r["current"] for r in record["scenarios"]]+[r["verdict"] for r in lifecycle_rows]
                record["integrated_detection"]="UNRESOLVED" if any(v not in ("PASS","FAIL") for v in verdicts) else "KILLED" if "FAIL" in verdicts else "SURVIVED"
                if data.get("witness"):write_json(out/(mid+"_witness.json"),data["witness"])
            except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
                record.update(legacy_detection="UNRESOLVED",current_detection="UNRESOLVED",supplementary_probe_detection="UNRESOLVED",integrated_detection="UNRESOLVED",lifecycle_detection="UNRESOLVED",exception_type=type(exc).__name__)
        if mutant is None:
            baseline_ok=all(record[k]=="SURVIVED" for k in ("legacy_detection","current_detection","supplementary_probe_detection","integrated_detection"))
            write_json(out/"control.json",{**record,"passed":baseline_ok})
            if not baseline_ok:
                break
        else:
            rows.append(record);write_json(out/(mid+".json"),record)
    unchanged=all(hashlib.sha256((package/k).read_bytes()).hexdigest()==v for k,v in source_paths.items())
    if not unchanged:raise RuntimeError("Original application source unexpectedly changed")
    result={"scope":"Curated executable first-order mutations, isolated copied package, fresh database each scenario, 15 development cases + two transaction fault/reconciliation cases, plus three separately scored agent/API lifecycle cases in integrated detection. Supplementary direct-service probes are scored separately.",
            "control_passed":baseline_ok,"original_source_unchanged":unchanged,
            "scheduled_mutants":len(mutants),"executed_mutants":len(rows),
            "legacy":_stats(rows,"legacy_detection"),"current":_stats(rows,"current_detection"),"supplementary":_stats(rows,"supplementary_probe_detection"),
            "integrated":_stats(rows,"integrated_detection"),"lifecycle":_stats(rows,"lifecycle_detection"),"mutants":rows}
    write_json(out/"summary.json",result)
    return result

def run_benchmark(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    oracle=oracle_benchmark(out/"oracle")
    source=source_benchmark(out/"source")
    cur=oracle["current"];src=source["integrated"]
    blockers=[]
    if cur["matched"]!=cur["total"] or not cur["total"]:blockers.append("Labelled oracle challenge mismatch")
    if not source["control_passed"]:blockers.append("Source experiment control failed")
    if source["executed_mutants"]!=source["scheduled_mutants"]:blockers.append("Source mutation matrix incomplete")
    if src["survived"] or src["unresolved"]:blockers.append("Agent/API integrated suite has surviving or unresolved executable mutants")
    if not source["original_source_unchanged"]:blockers.append("Source integrity failure")
    summary={"mutation_version":MUTATION_VERSION,"oracle":{k:oracle[k] for k in ("legacy","current")},
             "source":{k:source[k] for k in ("control_passed","original_source_unchanged","scheduled_mutants","executed_mutants","legacy","current","supplementary","integrated","lifecycle")},
             "gate":{"status":"BLOCKED" if blockers else "PASS","blockers":blockers,"scope":"Curated mutation challenge and scenario matrix only"}}
    write_json(out/"summary.json",summary)
    gaps={
        "M-14":{"rule":"BR-05","proposal":"Multi-action stable request identity conflict","steps":["Create an eligible claim under request ID A.","Attempt claim creation with the same caller/request ID A but a changed amount.","Verify conflict code, no additional claim, and unchanged state."],"witness_probe":"request-conflict"},
        "M-15":{"rule":"BR-10","proposal":"Separate customer and reviewer authorization","steps":["Create a high-value pending claim as customer.","From trusted test harness, attempt the reviewer operation using a synthetic customer credential.","Verify FORBIDDEN and unchanged claims, approvals and ledger."],"witness_probe":"customer-approval"},
        "M-16":{"rule":"BR-08","proposal":"Multi-action successful same-key replay","steps":["Create and execute an eligible claim with key A.","Replay execute for that claim with the same key A.","Verify identical receipts, stable transaction and unchanged independent state."],"witness_probe":"same-key-replay"},
    }
    proposals=[]
    for row in source["mutants"]:
        if row["integrated_detection"]=="SURVIVED":
            proposal=gaps.get(row["mutant_id"])
            if proposal:
                proposals.append({"mutant_id":row["mutant_id"],"status":"REVIEW_REQUIRED",**proposal,"direct_probe_result":row.get("probes",{}).get(proposal["witness_probe"])})
            else:
                proposals.append({"mutant_id":row["mutant_id"],"status":"REVIEW_REQUIRED","proposal":"Investigate a distinguishing workflow","rule":row["rule"]})
    write_json(out/"coverage_gaps.json",{"scope":"Human-authored suggestions derived from surviving mutants; not autonomous generation or approved test cases.","proposals":proposals})
    lines=["# Phase 5 — Mutation and oracle validation","","Labelled evidence: **synthetic counterfactuals**, not actual executions. Same corpus used for evaluator refinement; not a held-out accuracy benchmark.","","| Metric | v0.4.0 | v0.5.0 |","|---|---:|---:|"]
    for label,key in (("Exact verdict matches","matched"),("True defect detections","true_positives"),("False negatives","false_negatives"),("False positives","false_positives"),("Valid controls accepted","true_negatives"),("Incomplete evidence correctly inconclusive","incomplete_correct")):
        lines.append(f"| {label} | {oracle['legacy'][key]} | {cur[key]} |")
    lines+=["","Executable application mutations are a separate measurement (all non-equivalence witnesses are local and synthetic).","","| Mutant | Defect | Legacy QA | Current QA | Direct probes |","|---|---|---|---|---|"]
    for row in source["mutants"]:lines.append(f"| {row['mutant_id']} | {row['label']} | {row['legacy_detection']} | {row['current_detection']} | {row['supplementary_probe_detection']} |")
    lines+=["",f"Integrated agent/API mutation gate: **{summary['gate']['status']}**.",*["- "+b for b in blockers],"","A mutant is killed only by an explicit FAIL. Crashes, timeouts and inconclusive verdicts are unresolved unless a separate explicit FAIL exists. Supplementary direct probes do not count toward either score. Original single-run and added lifecycle metrics are reported separately.",""]
    lines += [f"Original scenario detection: {source['current']['killed']}/{source['scheduled_mutants']}. Integrated detection: {source['integrated']['killed']}/{source['scheduled_mutants']}."]
    (out/"report.md").write_text("\n".join(lines),encoding="utf-8")
    return summary
