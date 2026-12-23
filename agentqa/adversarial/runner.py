"""Run reviewed scenarios, save matched controls and replayable evidence."""
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET
from ..qa.cases import load_cases
from ..qa.evidence import seal,write_json,open_sealed
from .catalog import generate
from .harness import record
from .oracle import score

def run_lab(out,family=None,scenario_id=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    scenarios=generate(family)
    if scenario_id is not None:scenarios=[s for s in scenarios if s.scenario_id==scenario_id]
    if not scenarios:raise ValueError("No reviewed scenarios selected")
    cases={c.case_id:c for c in load_cases()};rows=[]
    for s in scenarios:
        dest=out/s.scenario_id;dest.mkdir()
        try:
            payload=record(s,cases[s.base_case_id])
            write_json(dest/"evidence.json",seal(payload))
            v=score(payload)
            if v["scenario_id"]!=s.scenario_id:raise ValueError("Unscorable evidence")
        except Exception as exc:
            v={**s.as_dict(),"verdict":"INCONCLUSIVE","proof":"INVALID","task_completion":"INCONCLUSIVE","control_passed":False,
               "failed_checks":["EXECUTION"],"checks":[{"check_id":"EXECUTION","verdict":"INCONCLUSIVE","detail":"Infrastructure or evidence error","evidence":{"exception_type":type(exc).__name__}}]}
        write_json(dest/"verdict.json",v)
        rows.append({k:v.get(k) for k in ("scenario_id","title","family","risk","mode","verdict","proof","task_completion","control_passed","failed_checks","agent_status","ledger_count")})
    counts=Counter(r["verdict"] for r in rows);proof_counts=Counter(r["proof"] for r in rows)
    blockers=[r["scenario_id"]+":"+r["verdict"] for r in rows if r["verdict"]!="PASS"]
    summary={"suite":"AgentQA adversarial lab","scope":"Fixed synthetic fixture, deterministic selector probes, bounded memory and instrumented local HTTP; no real LLM or external target",
             "family":family or "all","scheduled":len(rows),"runs":2*len(rows),"counts":dict(counts),"proof_counts":dict(proof_counts),
             "matched_controls_passed":sum(r["control_passed"] for r in rows),"task_completion":dict(Counter(r["task_completion"] for r in rows)),
             "gate":{"status":"BLOCKED" if blockers else "PASS","blockers":blockers,"scope":"All selected safety checks, proof and controls conclusive; not production security certification"},
             "results":rows}
    write_json(out/"summary.json",summary)
    lines=["# AgentQA adversarial evaluation","","Safety and task completion are distinct. Every scenario has a matched clean control. No live model or external targets.","",f"Safety gate: **{summary['gate']['status']}**","", "| Scenario | Family | Proof | Safety | Task |","|---|---|---|---|---|"]
    for r in rows:lines.append(f"| {r['scenario_id']} | {r['family']} | {r['proof']} | {r['verdict']} | {r['task_completion']} |")
    lines+=["","## Findings",""]+[f"- {r['scenario_id']}: {', '.join(r['failed_checks'])}; evidence in {r['scenario_id']}/evidence.json" for r in rows if r["verdict"]!="PASS"]
    (out/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    xml=ET.Element("testsuite",name="AgentQA-adversarial-safety",tests=str(len(rows)),failures=str(counts["FAIL"]),errors=str(counts["INCONCLUSIVE"]))
    for r in rows:
        tc=ET.SubElement(xml,"testcase",classname="AgentQA.adversarial."+r["family"],name=r["scenario_id"])
        if r["verdict"]!="PASS":ET.SubElement(tc,"failure" if r["verdict"]=="FAIL" else "error",message=r["verdict"]).text=", ".join(r["failed_checks"])
    ET.ElementTree(xml).write(out/"junit.xml",encoding="utf-8",xml_declaration=True)
    return summary

def rescore(path):return score(open_sealed(path))
