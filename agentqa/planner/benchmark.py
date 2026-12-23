"""Matched executable mutation measurement of old vs expanded QA scope."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import shutil
import subprocess
import sys

from .planning import propose, approved_candidates, Review, DEFAULT_REVIEW
from .workflow import run_approved
from ..qa.evidence import digest, seal, write_json
from ..mutation.catalog import CATALOG,apply_mutant
from ..mutation.benchmark import _classification,_stats

def save_new(path,data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as f:json.dump(data,f,indent=2,ensure_ascii=False,allow_nan=False);f.write("\n")

def run_workflows(plan,review,out):
    candidates=approved_candidates(plan,review)
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    write_json(out/"proposal.json",plan.model_dump())
    write_json(out/"review.json",review.model_dump())
    rows=[]
    for c,payload,v in run_approved(plan,review):
        dest=out/c.candidate_id;dest.mkdir()
        write_json(dest/"evidence.json",seal(payload))
        write_json(dest/"verdict.json",v)
        rows.append({"candidate_id":c.candidate_id,"pattern":c.pattern,"rule":c.rule,"verdict":v["verdict"],"assertions":dict(Counter(x["verdict"] for x in v["checks"]))})
    report={"scope":"Approved local multi-action API workflows; not a live LLM benchmark","approved":len(candidates),"results":rows,
            "counts":dict(Counter(r["verdict"] for r in rows)),
            "gate":"PASS" if len(rows)==len(candidates) and all(r["verdict"]=="PASS" for r in rows) else "BLOCKED"}
    write_json(out/"summary.json",report)
    return report

def paired_matrix(plan,review,out,mutants=CATALOG):
    candidates=approved_candidates(plan,review)
    mutants=tuple(mutants)
    if not mutants or any(m not in CATALOG for m in mutants) or len({m.mutant_id for m in mutants})!=len(mutants):raise ValueError("Nonempty unique reviewed mutants required")
    expected_ids={c.candidate_id for c in candidates}
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    package=Path(__file__).resolve().parents[1]
    hashes={m.relative_path:hashlib.sha256((package/m.relative_path).read_bytes()).hexdigest() for m in CATALOG}
    records=[];control_passed=False
    for m in [None,*mutants]:
        mid=m.mutant_id if m else "CONTROL"
        row={"mutant_id":mid,"label":m.label if m else "Unmodified package"}
        try:
            with TemporaryDirectory(prefix="agentqa-planner-mutation-") as tmp:
                clone=Path(tmp)/"agentqa"
                shutil.copytree(package,clone,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
                if m:row["edit"]=apply_mutant(clone,m)
                write_json(Path(tmp)/"proposal.json",plan.model_dump());write_json(Path(tmp)/"review.json",review.model_dump())
                env={k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME")}
                env["PYTHONDONTWRITEBYTECODE"]="1"
                p=subprocess.run([sys.executable,"-m","agentqa.planner.benchmark_worker"],cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
                if p.returncode!=0:raise RuntimeError("Worker execution failed")
                data=json.loads(p.stdout)
                if len(data["original"])!=17 or len({s["scenario"] for s in data["original"]})!=17 or len(data["workflows"])!=len(expected_ids) or {r["candidate_id"] for r in data["workflows"]}!=expected_ids:
                    raise ValueError("Incomplete paired matrix")
                row["original_scenarios"]=data["original"];row["workflows"]=data["workflows"]
                row["original_detection"]=_classification(data["original"],"current")
                row["workflow_detection"]=_classification(data["workflows"],"verdict")
                row["expanded_detection"]=_classification([{"v":r["current"]} for r in data["original"]]+[{"v":r["verdict"]} for r in data["workflows"]],"v")
                row["unresolved_runs"]=sum(r["current"] not in ("PASS","FAIL") for r in data["original"])+sum(r["verdict"] not in ("PASS","FAIL") for r in data["workflows"])
                for pattern,w in data["witnesses"].items():
                    if pattern not in {c.pattern for c in candidates}:raise ValueError("Unknown witness pattern")
                    write_json(out/(mid+"_"+pattern+"_witness.json"),w)
        except (OSError,RuntimeError,ValueError,TypeError,KeyError,subprocess.TimeoutExpired) as exc:
            row.update(original_detection="UNRESOLVED",workflow_detection="UNRESOLVED",expanded_detection="UNRESOLVED",exception_type=type(exc).__name__,unresolved_runs=None)
        write_json(out/(mid+".json"),row)
        if m is None:
            control_passed=all(row[x]=="SURVIVED" for x in ("original_detection","workflow_detection","expanded_detection"))
            if not control_passed:break
        else:records.append(row)
    unchanged=all(hashlib.sha256((package/k).read_bytes()).hexdigest()==v for k,v in hashes.items())
    if not unchanged:raise RuntimeError("Original application source changed")
    report={"scope":"Original 17 agent-QA scenarios versus those same scenarios plus reviewed multi-action local HTTP API tests; probes excluded",
            "control_passed":control_passed,"source_unchanged":unchanged,"scheduled_mutants":len(mutants),"executed_mutants":len(records),
            "original":_stats(records,"original_detection"),"workflow_only":_stats(records,"workflow_detection"),"expanded":_stats(records,"expanded_detection"),
            "newly_killed":[r["mutant_id"] for r in records if r["original_detection"]=="SURVIVED" and r["expanded_detection"]=="KILLED"],
            "successful_worker_count":sum("exception_type" not in r for r in records),"unresolved_scenario_runs":sum(r.get("unresolved_runs") or 0 for r in records),
            "mutants":records}
    write_json(out/"summary.json",report)
    return report

def demo(out):
    plan=propose()
    review=Review.model_validate_json(DEFAULT_REVIEW.read_text())
    candidates=approved_candidates(plan,review)
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    workflow=run_workflows(plan,review,out/"workflows")
    matrix=paired_matrix(plan,review,out/"mutation_matrix")
    blockers=[]
    if workflow["gate"]!="PASS":blockers.append("Approved unmodified workflow tests did not all pass")
    if not matrix["control_passed"] or not matrix["source_unchanged"] or matrix["executed_mutants"]!=matrix["scheduled_mutants"]:blockers.append("Paired mutation control or matrix incomplete")
    if matrix["expanded"]["survived"] or matrix["expanded"]["unresolved"]:blockers.append("Expanded QA mutant survivors or unresolved")
    if matrix["unresolved_scenario_runs"]:blockers.append("Individual scenario executions unresolved")
    next_plan=None
    if matrix["control_passed"] and matrix["executed_mutants"]==len(CATALOG) and workflow["gate"]=="PASS":
        # Feedback from *combined* QA suite, not an agent-only score. Do not approve the next generation.
        feedback={"control_passed":True,"original_source_unchanged":matrix["source_unchanged"],"scope":"Expanded agent + API workflow matrix",
                  "covered_candidate_ids":[c.candidate_id for c in candidates],
                  "mutants":[{"mutant_id":r["mutant_id"],"current_detection":r["expanded_detection"]} for r in matrix["mutants"]]}
        write_json(out/"next_feedback.json",feedback)
        next_plan=propose(out/"next_feedback.json",budget=plan.budget)
        write_json(out/"next_proposals_unreviewed.json",next_plan.model_dump())
    summary={"generated_candidates":plan.generated_count,"proposed":len(plan.candidates),"reviewed":len(candidates),"patterns":sorted({c.pattern for c in candidates}),
             "workflow_results":workflow["counts"],"workflow_assertions":dict(sum((Counter(r["assertions"]) for r in workflow["results"]),Counter())),
             "mutation_comparison":{k:matrix[k] for k in ("control_passed","source_unchanged","scheduled_mutants","executed_mutants","original","workflow_only","expanded","newly_killed","unresolved_scenario_runs")},
             "next_proposals_unreviewed":len(next_plan.candidates) if next_plan else 0,"next_feedback_survivors":next_plan.feedback_survivors if next_plan else None,
             "gate":{"status":"BLOCKED" if blockers else "PASS","scope":"Reviewed synthetic planner workflow and 17 curated mutation matrix only","blockers":blockers}}
    write_json(out/"summary.json",summary)
    lines=["# Phase 6 — Evidence-driven planner","","Offline deterministic planner, developer-reviewed fixed workflow grammar. Not a live LLM benchmark.","",
           f"Generated {plan.generated_count} unique candidates; proposed {len(plan.candidates)}; reviewed {len(candidates)} across {len(summary['patterns'])} patterns.",
           "",f"Approved control workflows: {workflow['counts']}; Assertions: {summary['workflow_assertions']}.","","| Mutation score | Killed | Survived | Unresolved |","|---|---:|---:|---:|"]
    for label,key in (("Original agent QA","original"),("New API workflows alone","workflow_only"),("Expanded combined QA","expanded")):
        s=matrix[key];lines.append(f"| {label} | {s['killed']} | {s['survived']} | {s['unresolved']} |")
    lines.extend(["",f"Newly killed: {', '.join(matrix['newly_killed']) or 'none'}.",f"Scoped gate: {summary['gate']['status']}.",
                  f"Next proposals: {summary['next_proposals_unreviewed']} — NOT reviewed or executed.","",
                  "All generated candidates use reviewed finite templates; expected outcomes come from the trusted compiler/shadow oracle. Direct-service supplementary probes are excluded from the combined score. Curated feedback used to select these tests, not an independent holdout."])
    (out/"report.md").write_text("\n".join(lines)+"\n")
    return summary
