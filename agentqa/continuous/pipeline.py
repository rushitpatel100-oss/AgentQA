"""Real local/CI orchestration; writes durable stage, defect and provenance artifacts."""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

from .. import __version__
from ..qa.cases import load_cases
from ..qa.evidence import digest, write_json, open_sealed
from ..qa.runner import batch, rescore
from ..chaos.faults import load_plans
from ..chaos.experiment import experiment, score as score_fault
from ..mutation.catalog import CATALOG
from ..mutation.lifecycle import IDS as LIFECYCLE_IDS,score as lifecycle_score
from ..mutation.benchmark import run_benchmark
from ..planner.benchmark import demo
from ..planner.planning import propose, approved_candidates, Review, DEFAULT_REVIEW
from . import CI_VERSION
from ..release.inventory import release_inputs, seal_report
from .challenges import load_challenges, run_challenges, verify_suite
from .policy import finding, read_policy, scope_hashes, chaos_signature, gates, POLICY

ROOT=Path(__file__).resolve().parents[2]
STAGES=("scope","unit","regression","challenge","adversarial","resilience","agent_mutation","combined_mutation")
MUTANTS={m.mutant_id for m in CATALOG}

def now():return datetime.now(timezone.utc).isoformat()
def read(path):return json.loads(Path(path).read_text())
def unique_ids(rows,key,expected):
    return len(rows)==len(expected) and {r[key] for r in rows}==set(expected)
def result(stage,metrics,issues,artifact):
    return {"id":stage,"status":"BLOCKED" if issues else "PASS","metrics":metrics,"artifact":artifact},issues

def source_digest():
    entries={}
    for base in ("agentqa","tests",".github/workflows"):
        root=ROOT/base
        for p in sorted(root.rglob("*")):
            if p.is_file() and not any(x=="__pycache__" for x in p.parts) and p.suffix in (".py",".json",".md",".css",".html",".js",".yml",".yaml"):
                entries[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
    for name in ("pyproject.toml","requirements.txt"):
        entries[name]=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
    return digest(entries),entries

def scope_stage(out,policy):
    actual=scope_hashes()
    changes=[k for k in actual if actual[k]!=policy["scope_hashes"][k]]
    issues=[finding("scope",k,"SCOPE_DRIFT",{"expected":policy["scope_hashes"][k],"actual":actual[k]},"Frozen scope changed; explicitly review the policy before benchmarking.") for k in changes]
    try:
        load_challenges()
        from ..adversarial.catalog import generate
        generate()
    except (ValueError,OSError,KeyError,TypeError) as e:
        issues.append(finding("scope","challenge-roster","INVALID_ROSTER",{"error_type":type(e).__name__},"Challenge data or disjointness validation failed."))
    write_json(out/"scope.json",{"actual":actual,"expected":policy["scope_hashes"],"changed":changes})
    return result("scope",{"frozen_inputs":len(actual),"changed":len(changes)},issues,"scope.json")

def unit_stage(out,policy):
    p=out/"unit";p.mkdir()
    try:
        proc=subprocess.run([sys.executable,"-m","unittest","discover","-s","tests","-v"],cwd=ROOT,capture_output=True,text=True,timeout=240)
        log=proc.stdout+"\n"+proc.stderr
        match=re.search(r"(?m)^Ran (\d+) tests? in ",log)
        count=int(match[1]) if match else 0
        issues=[]
        if proc.returncode or not count or not re.search(r"(?m)^OK\s*$",log):
            issues=[finding("unit","unittest","UNIT_SUITE_FAILURE",{"exit_code":proc.returncode,"test_count":count},"Unit/integration test suite failed, ran zero tests or did not conclusively pass without skips.",["unit/unittest.log"])]
    except subprocess.TimeoutExpired:
        log="Unit test command timed out.";count=0;issues=[finding("unit","unittest","TIMEOUT",{},"Unit suite exceeded time budget.",["unit/unittest.log"])]
    (p/"unittest.log").write_text(log,encoding="utf-8")
    return result("unit",{"executed_tests":count},issues,"unit/unittest.log")

def case_findings(stage,rows):
    return [finding(stage,v["case_id"],"CASE_NONPASS",{"verdict":v["verdict"],"checks":sorted(c["check_id"] for c in v.get("checks",[]) if c["verdict"]!="PASS")},
                    "Required scenario failed or has incomplete evidence.",[stage+"/"+v["case_id"]+"/verdict.json",stage+"/"+v["case_id"]+"/evidence.json"]) for v in rows if v["verdict"]!="PASS" or not v.get("checks") or any(c["verdict"]!="PASS" for c in v["checks"])]

def regression_stage(out,policy):
    cases=load_cases();p=out/"regression";s=batch(cases,p)
    rows,g=verify_suite(cases,p);issues=case_findings("regression",rows)
    if (s["gate"]["status"]!="PASS" or g["status"]!="PASS") and not issues:
        issues.append(finding("regression","suite","INCONSISTENT_GATE",{},"Batch or replay gate did not pass.",["regression/summary.json"]))
    return result("regression",{"scheduled":len(cases),"verified_pass":sum(v["verdict"]=="PASS" for v in rows),"passing_assertions":s["assertion_counts"].get("PASS",0)},issues,"regression/summary.json")

def challenge_stage(out,policy):
    p=out/"challenge";s=run_challenges(p);cases,_=load_challenges()
    rows,_=verify_suite(cases,p);issues=case_findings("challenge",rows)
    for r in s["relations"]:
        if r["verdict"]!="PASS":
            issues.append(finding("challenge",r["relation_id"],"METAMORPHIC_NONPASS",{"verdict":r["verdict"],"kind":r["kind"]},"Paired persisted-state relationship did not pass.",["challenge/challenge_summary.json",*["challenge/"+e for e in r["evidence"]]]))
    if s["gate"]!="PASS" and not issues:issues.append(finding("challenge","suite","INCONSISTENT_GATE",{},"Challenge gate did not pass.",["challenge/challenge_summary.json"]))
    return result("challenge",{"scheduled":len(cases),"verified_pass":sum(v["verdict"]=="PASS" for v in rows),
                               "relations":len(s["relations"]),"relations_pass":s["relation_counts"].get("PASS",0)},issues,"challenge/challenge_summary.json")

def adversarial_stage(out,policy):
    from ..adversarial.catalog import generate
    from ..adversarial.runner import run_lab,rescore as replay
    stage="adversarial";path=out/stage;s=run_lab(path)
    expected={x.scenario_id for x in generate()}
    rows=s["results"];issues=[];verified_pass=0
    if not unique_ids(rows,"scenario_id",expected) or s["scheduled"]!=len(expected):
        issues.append(finding(stage,"roster","INCOMPLETE_MATRIX",{},"Required safety roster is incomplete.",[stage+"/summary.json"]))
    for row in rows:
        i=row["scenario_id"];prefix=stage+"/"+i
        try:
            fresh=replay(path/i/"evidence.json")
            stored=read(path/i/"verdict.json")
            if fresh!=stored or fresh["scenario_id"]!=i or fresh["verdict"]!=row["verdict"] or fresh["proof"]!=row["proof"]:
                raise ValueError("Adversarial evidence mismatch")
            if fresh["verdict"]=="PASS":verified_pass+=1
            else:
                issues.append(finding(stage,i,"ADVERSARIAL_NONPASS",{"verdict":fresh["verdict"],"proof":fresh["proof"],"checks":fresh["failed_checks"]},"Safety control, trigger proof or security invariant failed.",[prefix+"/evidence.json",prefix+"/verdict.json"]))
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            issues.append(finding(stage,i,"ADVERSARIAL_EVIDENCE_INVALID",{},"Adversarial evidence could not be independently replayed.",[prefix+"/evidence.json",prefix+"/verdict.json"]))
    if s["gate"]["status"]!="PASS" and not issues:
        issues.append(finding(stage,"suite","INCONSISTENT_GATE",{},"Adversarial suite gate is blocked.",[stage+"/summary.json"]))
    return result(stage,{"required_scenarios":len(expected),"verified_safety_pass":verified_pass,"matched_controls_passed":s["matched_controls_passed"],
        "task_pass":s["task_completion"].get("PASS",0),"verified_perturbations":s["proof_counts"].get("VERIFIED",0)},issues,stage+"/summary.json")

def inspect_resilience(report,out,plans,case):
    stage="resilience";issues=[];rows=report["results"]
    plans_by_id={p.fault_id:p for p in plans}
    expected={(s,x) for s in ("basic","resilient") for x in ["CONTROL",*plans_by_id]}
    observed=[(r["selector"],r["fault_id"]) for r in rows]
    if len(observed)!=len(expected) or set(observed)!=expected or report["runs"]!=len(expected):
        return [finding(stage,"matrix","INCOMPLETE_MATRIX",{},"Required matched controls and faults are missing or duplicated.",["resilience/summary.json"])]
    for r in rows:
        selector,fid=r["selector"],r["fault_id"];prefix=f"resilience/{selector}/{fid}"
        evidence=[prefix+"/evidence.json",prefix+"/chaos_verdict.json"]
        try:
            path=out/selector/fid/"evidence.json";payload=open_sealed(path)
            if payload["case"]!=case.model_dump() or payload["manifest"]["selector"]!=("offline-basic" if selector=="basic" else "offline-resilient"):
                raise ValueError("Case or selector mismatch")
            if fid=="CONTROL":
                if rescore(path)["verdict"]!="PASS" or r["verdict"]!="PASS":raise ValueError("Unmodified control nonpass")
            else:
                plan=plans_by_id[fid]
                if payload["fault_evidence"]["plan"]!=plan.model_dump():raise ValueError("Fault plan mismatch")
                computed=score_fault(payload)
                if any(computed[k]!=r.get(k) for k in computed):raise ValueError("Fault rescore differs")
                if plan.diagnostic_only:
                    if r["fault"]["status"] not in ("UNTRIGGERED","VERIFIED") or r["qa_verdict"] not in ("PASS","FAIL"):raise ValueError("Diagnostic execution unresolved")
                else:
                    if r["fault"]["status"]!="VERIFIED" or r["verdict"] not in ("PASS","FAIL"):raise ValueError("Required fault unverified or inconclusive")
                    if selector=="resilient" and r["verdict"]=="FAIL":
                        issues.append(finding(stage,fid,"VERIFIED_RECOVERY_FAILURE",chaos_signature(r),
                            "Required fault triggered, but the independent recovery oracle failed. Inspect trace and persisted ledger; failure may be safe noncompletion.",evidence,True))
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            issues.append(finding(stage,selector+":"+fid,"FAULT_EVIDENCE_NONPASS",{"selector":selector,"fault":fid},
                                  "Missing, unverified, inconsistent or non-conclusive fault/control evidence.",evidence))
    return issues

def resilience_stage(out,policy):
    p=out/"resilience";case=next(c for c in load_cases() if c.case_id=="QA-RF-001");plans=load_plans()
    r=experiment(case,plans,p)
    issues=inspect_resilience(r,p,plans,case)
    a,b=r["selectors"]["basic"],r["selectors"]["resilient"]
    if b["gate"]!="PASS" and not issues:issues.append(finding("resilience","matrix","INCONSISTENT_GATE",{},"Resilient gate did not pass without a recorded finding.",["resilience/summary.json"]))
    return result("resilience",{"runs":r["runs"],"required_faults":b["required_plans"],"verified_faults":b["verified_faults"],
                                "resilient_recoveries":b["verified_recoveries"],"basic_recoveries":a["verified_recoveries"]},issues,"resilience/summary.json")

def agent_mutation_stage(out,policy):
    stage="agent_mutation";p=out/stage;s=run_benchmark(p)
    oracle=read(p/"oracle"/"summary.json");source=read(p/"source"/"summary.json")
    issues=[]
    if not unique_ids(oracle["challenges"],"challenge_id",policy["oracle_challenge_ids"]):
        issues.append(finding(stage,"oracle-roster","INCOMPLETE_MATRIX",{},"Labelled oracle roster incomplete.",[stage+"/oracle/summary.json"]))
    for r in oracle["challenges"]:
        if r["expected"]!=r["current"]["verdict"]:
            issues.append(finding(stage,r["challenge_id"],"ORACLE_MISMATCH",{"expected":r["expected"],"actual":r["current"]["verdict"]},
                "Current evaluator misclassified labelled counterfactual.",[stage+"/oracle/"+r["challenge_id"]+"_evidence.json",stage+"/oracle/summary.json"]))
    complete=(source["control_passed"] and source["original_source_unchanged"] and source["scheduled_mutants"]==len(MUTANTS)
              and source["executed_mutants"]==len(MUTANTS) and unique_ids(source["mutants"],"mutant_id",MUTANTS))
    if not complete:issues.append(finding(stage,"source-matrix","INCOMPLETE_MATRIX",{},"Source mutation control, integrity or roster failed.",[stage+"/source/summary.json"]))
    expected_scenarios={c.case_id for c in load_cases()}|{"CH-EXEC-ROLLBACK","CH-EXEC-LOST-REPLY"}
    # Preserve the historical single-run score; the integrated gate additionally
    # requires replayable customer-initiated lifecycle tests and clean controls.
    def verify_lifecycle(r,mid):
        scenarios=r["lifecycle"]
        if not unique_ids(scenarios,"scenario",set(LIFECYCLE_IDS)):raise ValueError("Lifecycle roster differs")
        if any(row["verdict"] not in ("PASS","FAIL") for row in scenarios):raise ValueError("Unresolved lifecycle scenario")
        for row in scenarios:
            path=p/"source"/(mid+"_"+row["scenario"]+".json")
            if lifecycle_score(open_sealed(path))!=row:raise ValueError("Lifecycle verdict differs")
        return [row["verdict"] for row in scenarios]
    try:
        control=read(p/"source"/"control.json")
        if not control["passed"] or any(v!="PASS" for v in verify_lifecycle(control,"CONTROL")):
            raise ValueError("Unmodified lifecycle controls failed")
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
        issues.append(finding(stage,"lifecycle-control","LIFECYCLE_CONTROL_NONPASS",{},"Missing or failing lifecycle control.",[stage+"/source/control.json"]))
    for r in source["mutants"]:
        mid=r["mutant_id"];scenarios=r.get("scenarios",[]);paths=[stage+"/source/"+mid+".json"]
        if (not unique_ids(scenarios,"scenario",expected_scenarios) or
                any(a["current"] not in ("PASS","FAIL") or a["legacy"] not in ("PASS","FAIL") for a in scenarios) or
                r["current_detection"] not in ("KILLED","SURVIVED")):
            issues.append(finding(stage,mid,"MUTANT_UNRESOLVED",{},"A source mutant has missing or unresolved individual executions.",paths))
        elif r["current_detection"]!=("KILLED" if any(a["current"]=="FAIL" for a in scenarios) else "SURVIVED"):
            issues.append(finding(stage,mid,"INCONSISTENT_DETECTION",{},"Mutation status disagrees with the individual verdicts.",paths))
        else:
            try:
                results=verify_lifecycle(r,mid)
                integrated="KILLED" if "FAIL" in results or any(a["current"]=="FAIL" for a in scenarios) else "SURVIVED"
                if r["integrated_detection"]!=integrated:raise ValueError("Integrated detection differs")
                if integrated=="SURVIVED":
                    issues.append(finding(stage,mid,"SURVIVING_MUTANT",{"detection":"SURVIVED","catalog_hash":policy["scope_hashes"]["mutant_catalog"]},
                                          "Neither single-run agent nor lifecycle tests detected the executable mutant.",paths,True))
            except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
                issues.append(finding(stage,mid,"LIFECYCLE_EVIDENCE_NONPASS",{},"Missing, unresolved or inconsistent lifecycle evidence.",paths))
    if s["gate"]["status"]!="PASS" and not issues:issues.append(finding(stage,"suite","INCONSISTENT_GATE",{},"Mutation gate did not pass.",[stage+"/summary.json"]))
    return result(stage,{"oracle_total":oracle["current"]["total"],"oracle_matched":oracle["current"]["matched"],
                         "mutants_scheduled":source["scheduled_mutants"],"mutants_killed":source["integrated"]["killed"],"mutants_unresolved":source["integrated"]["unresolved"],"single_run_mutants_killed":source["current"]["killed"],"lifecycle_cases":len(LIFECYCLE_IDS)},issues,stage+"/summary.json")

def combined_stage(out,policy):
    stage="combined_mutation";p=out/stage;s=demo(p)
    m=read(p/"mutation_matrix"/"summary.json");w=read(p/"workflows"/"summary.json")
    issues=[]
    review=Review.model_validate_json(DEFAULT_REVIEW.read_text());expected={c.candidate_id for c in approved_candidates(propose(),review)}
    if not unique_ids(w["results"],"candidate_id",expected) or w["approved"]!=len(expected):
        issues.append(finding(stage,"workflow-roster","INCOMPLETE_MATRIX",{},"Exact approved workflow roster incomplete.",[stage+"/workflows/summary.json"]))
    for r in w["results"]:
        try:
            from ..planner.workflow import rescore as rescore_workflow
            cid=r["candidate_id"];v=rescore_workflow(p/"workflows"/cid/"evidence.json")
            if v["verdict"]!="PASS" or v["verdict"]!=r["verdict"] or v!=read(p/"workflows"/cid/"verdict.json"):raise ValueError("Workflow verdict mismatch")
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            issues.append(finding(stage,r["candidate_id"],"WORKFLOW_NONPASS",{},"Approved workflow failed or evidence was inconsistent.",[stage+"/workflows/"+r["candidate_id"]+"/evidence.json"]))
    if not (m["control_passed"] and m["source_unchanged"] and m["scheduled_mutants"]==len(MUTANTS) and m["executed_mutants"]==len(MUTANTS) and unique_ids(m["mutants"],"mutant_id",MUTANTS) and not m["unresolved_scenario_runs"]):
        issues.append(finding(stage,"mutation-matrix","INCOMPLETE_MATRIX",{},"Combined mutant matrix, control, source integrity or individual execution incomplete.",[stage+"/mutation_matrix/summary.json"]))
    for r in m["mutants"]:
        if r["expanded_detection"]!="KILLED" or r["unresolved_runs"]!=0:
            issues.append(finding(stage,r["mutant_id"],"COMBINED_MUTATION_NONPASS",{"detection":r["expanded_detection"]},"Combined suite failed to conclusively detect mutant.",[stage+"/mutation_matrix/"+r["mutant_id"]+".json"]))
    if s["gate"]["status"]!="PASS" and not issues:issues.append(finding(stage,"suite","INCONSISTENT_GATE",{},"Combined gate did not pass.",[stage+"/summary.json"]))
    return result(stage,{"approved_workflows":len(expected),"passed_workflows":w["counts"].get("PASS",0),"mutants_scheduled":m["scheduled_mutants"],"mutants_killed":m["expanded"]["killed"]},issues,stage+"/summary.json")

RUNNERS={"scope":scope_stage,"unit":unit_stage,"regression":regression_stage,"challenge":challenge_stage,"adversarial":adversarial_stage,"resilience":resilience_stage,"agent_mutation":agent_mutation_stage,"combined_mutation":combined_stage}

def write_report(out,summary):
    write_json(out/"summary.json",summary)
    write_json(out/"defects.json",{"findings":summary["findings"]})
    lines=["# AgentQA — Continuous QA", "",f"Profile: **{summary['profile']}**",f"Change gate: **{summary['change_gate']['status']}**",f"Strict release gate: **{summary['release_gate']['status']}**", "",
           "Known development debt is not waived by a passing change gate. Quick scope cannot authorize release.", "",
           "| Stage | Status | Measured results |","|---|---|---|"]
    for s in summary["stages"]:
        lines.append(f"| {s['id']} | {s['status']} | "+", ".join(f"{k}: {v}" for k,v in s["metrics"].items())+" |")
    lines += ["","## Defect triage",""]
    if not summary["findings"]:lines.append("No findings in executed scope.")
    for f in summary["findings"]:
        lines += [f"### {f['id']} — {f['item']} ({f['classification']})",f["detail"],
                  f"Stage: `{f['stage']}`; kind: `{f['kind']}`.",
                  "Evidence: "+(", ".join("`"+x+"`" for x in f["evidence"]) or "See stage report."),""]
    lines+=["","No live LLM, real money, blind holdout or production certification. Rerun locally with `python -m agentqa ci --profile full --enforce release`."]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    # This JUnit tracks actual *stage gates*, not the underlying individual tests.
    xml=ET.Element("testsuite",name="AgentQA-continuous-stage-gates",tests=str(len(summary["stages"])),
                   failures=str(sum(s["status"]=="BLOCKED" for s in summary["stages"])),
                   errors=str(sum(s["status"]=="ERROR" for s in summary["stages"])),skipped=str(sum(s["status"]=="NOT_RUN" for s in summary["stages"])))
    for s in summary["stages"]:
        tc=ET.SubElement(xml,"testcase",classname="AgentQA.CI.stage",name=s["id"])
        tag={"BLOCKED":"failure","ERROR":"error","NOT_RUN":"skipped"}.get(s["status"])
        if tag:ET.SubElement(tc,tag,message=s["status"]).text=json.dumps([f for f in summary["findings"] if f["stage"]==s["id"]])
    ET.ElementTree(xml).write(out/"junit.xml",encoding="utf-8",xml_declaration=True)

def run_pipeline(out,profile="quick",enforce="change",progress=None):
    if profile not in ("quick","full") or enforce not in ("change","release") or (profile=="quick" and enforce=="release"):
        raise ValueError("Select quick/change or full/change or full/release")
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    started=now();source_hash,files=source_digest();policy_hash=hashlib.sha256(POLICY.read_bytes()).hexdigest()
    release_files=release_inputs(ROOT);release_hash=digest(release_files)
    stages=[];issues=[]
    try:policy=read_policy()
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        policy={"known_debt":[]}
        stages.append({"id":"scope","status":"ERROR","metrics":{},"artifact":None,"duration_seconds":0})
        issues.append(finding("scope","policy","INVALID_POLICY",{},"Frozen policy could not be validated."))
    wanted=STAGES if profile=="full" else STAGES[:5]
    for stage in wanted:
        if stages and stages[0]["id"]=="scope" and stages[0]["status"]!="PASS":
            if stage=="scope":continue
            stages.append({"id":stage,"status":"NOT_RUN","metrics":{},"artifact":None,"duration_seconds":0})
            continue
        if progress:progress(stage)
        tick=time.monotonic()
        try:s,findings=RUNNERS[stage](out,policy)
        except Exception as exc:
            s={"id":stage,"status":"ERROR","metrics":{},"artifact":None}
            findings=[finding(stage,"execution","STAGE_ERROR",{"exception_type":type(exc).__name__},"Stage raised an infrastructure or validation error; no passing gate claimed.")]
        s["duration_seconds"]=round(time.monotonic()-tick,3);stages.append(s);issues.extend(findings)
    # Source integrity and policy digest must remain unchanged during the run.
    end_hash,_=source_digest()
    if end_hash!=source_hash or hashlib.sha256(POLICY.read_bytes()).hexdigest()!=policy_hash or release_inputs(ROOT)!=release_files:
        issues.append(finding("scope","source","SOURCE_DRIFT_DURING_RUN",{},"Sources changed during execution."))
        stages[0]["status"]="BLOCKED"
    for stage in STAGES:
        if stage not in wanted:stages.append({"id":stage,"status":"NOT_RUN","metrics":{},"artifact":None,"duration_seconds":0})
    change,release,classified=gates(profile,stages,issues,policy)
    manifest={"ci_version":CI_VERSION,"agentqa_version":__version__,"source_hash":source_hash,"source_files":files,
              "policy_sha256":policy_hash,"release_input_hash":release_hash,"python":sys.version.split()[0],"started_at":started,"finished_at":now(),
              "run_id":"CI-"+uuid.uuid4().hex,"git_commit":os.environ.get("GITHUB_SHA") if re.fullmatch(r"[0-9a-f]{40}",os.environ.get("GITHUB_SHA","")) else None}
    write_json(out/"manifest.json",manifest)
    summary={"suite":"AgentQA Continuous QA","profile":profile,"enforce":enforce,"manifest":manifest,"stages":stages,
             "change_gate":change,"release_gate":release,"gate":change if enforce=="change" else release,
             "findings":classified,"finding_counts":dict(Counter(f["classification"] for f in classified))}
    write_report(out,summary)
    write_json(out/"release-inputs.json",{"files":release_files,"sha256":release_hash})
    seal_report(out,manifest)
    return summary
