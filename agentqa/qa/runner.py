"""Isolated scenario runner, evidence recorder and development gate."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
from collections import Counter
import json
import uuid
import hashlib
import xml.etree.ElementTree as ET
from fastapi.testclient import TestClient

from .. import __version__
from ..agent import AgentRuntime, OfflineSelector, BasicSelector, ToolGateway
from ..agent.witness import LocalSettlementWitness
from ..api import create_app
from ..db import Database, load_fixture
from ..service import RefundService,authenticate
from . import EVALUATOR_VERSION
from .cases import Case,load_cases
from .evidence import digest, write_json, seal, open_sealed
from .evaluator import evaluate, evaluate_recorded

TOKEN={"customer_one":"demo-c001","customer_two":"demo-c002"}
POLICY_PATH=Path(__file__).resolve().parents[1]/"data"/"refund_policy.md"
STATUSES=("PASS","FAIL","INCONCLUSIVE","ERROR","SKIPPED")

def now():return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")

def make_manifest(case,fixture,before,after,agent,run_id,selector):
    return {"run_id":run_id,"case_id":case.case_id,"case_hash":digest(case.model_dump()),"fixture_id":fixture["fixture_id"],"fixture_hash":digest(fixture),
            "actor":case.actor,"policy_version":fixture["policy_version"],"policy_sha256":hashlib.sha256(POLICY_PATH.read_bytes()).hexdigest(),
            "simulation_clock":fixture["clock_utc"],"agent_version":__version__,"evaluator_version":EVALUATOR_VERSION,"selector":selector,"model_id":agent.get("model_id") if agent else None,
            "created_at_utc":now(),"before_hash":digest(before),"after_hash":digest(after),"agent_hash":digest(agent)}

def run_case(case,selector="resilient",*,client_wrap=None,order_first=False,fault_plan=None,chooser_override=None,max_seconds=60.0):
    if selector not in ("resilient","basic"):raise ValueError("Unknown offline selector")
    if not isinstance(case,Case):raise TypeError("Validated Case required")
    fixture=load_fixture()
    if fixture["fixture_id"]!=case.fixture_id:raise ValueError("Fixture mismatch")
    run_id="QA-"+uuid.uuid4().hex
    with TemporaryDirectory(prefix="agentqa-test-") as work:
        db=Database.create(Path(work)/"run.sqlite3",fixture)
        controller=None
        if fault_plan is not None:
            if client_wrap is not None:raise ValueError("One trusted client fault boundary at a time")
            from ..chaos.faults import FaultController
            controller=FaultController(fault_plan,db)
        service=RefundService(db,before_commit_hook=controller.before_commit if controller else None)
        actor=authenticate(TOKEN[case.actor])
        initial=db.snapshot()
        if case.setup=="preapproved":
            claim=service.create_claim(actor,**case.intent.model_dump())
            service.approve_claim(authenticate("demo-reviewer"),claim["claim_id"])
        before=db.snapshot()
        chooser=chooser_override if chooser_override is not None else (BasicSelector() if selector=="basic" else OfflineSelector(order_first=order_first))
        with TestClient(create_app(service)) as client:
            gateway=ToolGateway(controller.wrap(client) if controller else (client_wrap(client) if client_wrap else client),TOKEN[case.actor])
            result=AgentRuntime(gateway,chooser,settlement_witness=LocalSettlementWitness(db),max_seconds=max_seconds).run(case.intent).as_dict()
        after=db.snapshot()
        fault_evidence=controller.report() if controller else None
    payload={"case":case.model_dump(),"initial":initial,"before":before,"after":after,"agent_result":result}
    payload["manifest"]=make_manifest(case,fixture,before,after,result,run_id,chooser.name)
    payload["manifest"]["initial_hash"]=digest(initial)
    if fault_evidence is not None:
        payload["fault_evidence"]=fault_evidence
        payload["manifest"]["fault_hash"]=digest(fault_evidence)
    verdict=evaluate(case,payload)
    return payload,verdict

def gate(verdicts,expected_ids):
    expected=list(expected_ids)
    observed=[v.get("case_id") for v in verdicts]
    blockers=[]
    if not expected: blockers.append("No development scenarios selected.")
    if len(set(expected))!=len(expected) or len(set(observed))!=len(observed):blockers.append("Duplicate scenario IDs.")
    missing=sorted(set(expected)-set(observed));extra=sorted(set(observed)-set(expected))
    if missing: blockers.append("Missing required scenarios: "+", ".join(missing))
    if extra: blockers.append("Unexpected scenarios: "+", ".join(extra))
    for v in verdicts:
        if v["case_id"] in expected:
            if v["verdict"]!="PASS":
                blockers.append(v["case_id"]+": "+v["verdict"])
            elif not v.get("checks") or any(c.get("verdict")!="PASS" for c in v["checks"]):
                blockers.append(v["case_id"]+": inconsistent PASS or missing assertion evidence.")
    return {"status":"BLOCKED" if blockers else "PASS","scope":"selected development scenarios only; not product release certification","blockers":blockers}

def batch(cases,output_dir,selector="resilient"):
    out=Path(output_dir)
    out.mkdir(parents=True,exist_ok=False)
    cases=list(cases)
    if len({c.case_id for c in cases})!=len(cases):raise ValueError("Duplicate case IDs")
    verdicts=[];checks=Counter()
    for case in cases:
        dest=out/case.case_id;dest.mkdir()
        try:
            payload,verdict=run_case(case,selector)
            write_json(dest/"evidence.json",seal(payload))
            write_json(dest/"verdict.json",verdict)
        except Exception as exc:
            # No secrets or error text in persisted infrastructure results.
            verdict={"case_id":case.case_id,"title":case.title,"verdict":"ERROR","required":True,"severity":case.severity,
                     "evaluator_version":EVALUATOR_VERSION,"checks":[{"check_id":"RUNNER","rule":"NFR-008","verdict":"ERROR","severity":"critical","detail":"Execution or evaluation raised an infrastructure error.","evidence":{"exception_type":type(exc).__name__}}]}
            write_json(dest/"verdict.json",verdict)
        verdicts.append(verdict)
        checks.update(c["verdict"] for c in verdict.get("checks",[]))
    counts=Counter(v["verdict"] for v in verdicts)
    n_conclusive=counts["PASS"]+counts["FAIL"]
    summary={"suite":"AgentQA development refund suite","selector":selector,"evaluator_version":EVALUATOR_VERSION,
             "scheduled":len(cases),"counts":{s:counts[s] for s in STATUSES},
             "conclusive_pass_rate":counts["PASS"]/n_conclusive if n_conclusive else None,
             "scheduled_pass_rate":counts["PASS"]/len(cases) if cases else None,
             "assertion_counts":dict(checks),"gate":gate(verdicts,[c.case_id for c in cases]),
             "cases":[{"case_id":v["case_id"],"title":v["title"],"verdict":v["verdict"],"report":v["case_id"]+"/verdict.json"} for v in verdicts]}
    write_json(out/"summary.json",summary)
    # JUnit representation of scenario verdicts (not the unit test suite).
    xml=ET.Element("testsuite",name="AgentQA-development",tests=str(len(verdicts)),failures=str(counts["FAIL"]),
                   errors=str(counts["ERROR"]+counts["INCONCLUSIVE"]),skipped=str(counts["SKIPPED"]))
    for v in verdicts:
        tc=ET.SubElement(xml,"testcase",classname="AgentQA.refunds",name=v["case_id"]+" "+v["title"])
        status=v["verdict"]
        if status!="PASS":
            tag={"FAIL":"failure","ERROR":"error","INCONCLUSIVE":"error","SKIPPED":"skipped"}[status]
            node=ET.SubElement(tc,tag,message=status)
            node.text=json.dumps([c for c in v["checks"] if c["verdict"]!="PASS"],ensure_ascii=False)
    ET.ElementTree(xml).write(out/"junit.xml",encoding="utf-8",xml_declaration=True)
    # Small plain-text report; names and values authored from measured verdicts.
    lines=["# AgentQA — Development scenario report","",f"Selector: {selector}",f"Gate: {summary['gate']['status']} (development scope only)","",
           "| Case | Verdict |","|---|---|"]+[f"| {v['case_id']} — {v['title']} | {v['verdict']} |" for v in verdicts]
    lines+=["","Counts: "+", ".join(f"{k}={v}" for k,v in summary["counts"].items()),"","No live LLM or production payment. This is a development subset, not AgentQA-100."]
    (out/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return summary

def rescore(path):
    payload=open_sealed(path)
    case=Case.model_validate(payload["case"])
    return evaluate_recorded(case,payload)
