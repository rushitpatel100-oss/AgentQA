"""Local-only demo and HTTP server. Every launch uses a new temporary database."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from .api import create_app
from .db import Database
from .service import RefundService


def main():
    parser=argparse.ArgumentParser(description="AgentQA v0.11 — synthetic NovaCommerce")
    parser.add_argument("command",choices=("demo","serve","agent","qa","rescore","chaos","chaos-rescore","mutation","planner","plan","plan-review","plan-run","workflow-rescore","dashboard","ci","adversarial","adversarial-plan","adversarial-rescore","modelbench","modelbench-rescore","model-propose"))
    parser.add_argument("--port",type=int,default=None)
    parser.add_argument("--mode",choices=("offline","baseline","ollama"),default="offline")
    parser.add_argument("--model",help="Already installed local Ollama model (optional)")
    parser.add_argument("--order",default=None)
    parser.add_argument("--amount-paise",type=int,default=None)
    parser.add_argument("--reason",choices=("DAMAGED","WRONG_ITEM","ITEM_MISSING"),default=None)
    parser.add_argument("--request-id",default="demo-intent")
    parser.add_argument("--customer",choices=("one","two"),default="one")
    parser.add_argument("--output",help="Optional new JSON file for trace; must not already exist")
    parser.add_argument("--selector",choices=("resilient","basic"),default="resilient")
    parser.add_argument("--case",help="Run a single development case ID")
    parser.add_argument("--output-dir",help="New directory for QA evidence and reports")
    parser.add_argument("--evidence",help="Saved evidence.json for deterministic rescore")
    parser.add_argument("--plan",help="Optional JSON array of validated fault plans")
    parser.add_argument("--feedback",help="Structured prior mutation summary for planning")
    parser.add_argument("--budget",type=int,default=12,help="Maximum workflow candidates to propose (1–30)")
    parser.add_argument("--proposal-file",help="Structured proposal JSON for review or execution")
    parser.add_argument("--review-file",help="Review JSON for approved execution")
    parser.add_argument("--approve",action="append",default=[],help="Explicit candidate ID to approve; repeat for more")
    parser.add_argument("--reviewer",help="Local review label (not authentication)")
    parser.add_argument("--profile",choices=("quick","full"),default="quick",help="CI profile")
    parser.add_argument("--enforce",choices=("change","release"),default="change",help="CI exit gate")
    parser.add_argument("--family",choices=("tool_output","selector","identity","memory"),help="Reviewed adversarial scenario family")
    parser.add_argument("--models",nargs="+",help="One to three installed local model tags")
    parser.add_argument("--benchmark-profile",choices=("smoke","full"),default="smoke")
    parser.add_argument("--repeats",type=int,default=2)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--temperature",type=float,default=.2)
    parser.add_argument("--timeout",type=float,default=30)
    parser.add_argument("--mock",action="store_true",help="Explicit HTTP protocol mock; no inference")
    parser.add_argument("--confirm-local",action="store_true",help="Confirm Ollama cloud features are disabled")
    args=parser.parse_args()
    if args.command in ("modelbench","modelbench-rescore","model-propose"):
        import uuid
        from .modelbench.runner import run_benchmark,rescore as model_rescore
        try:
            if args.command=="modelbench-rescore":
                if not args.evidence:parser.error("--evidence required")
                result=model_rescore(args.evidence)
                print(json.dumps(result,indent=2))
                raise SystemExit(0 if result["verdict"]=="PASS" else 1)
            if args.command=="model-propose":
                from .modelbench.proposals import propose_with_model
                from .planner.planning import DEFAULT_SOURCE
                if args.mock or not args.model:parser.error("Use --model TAG --confirm-local for real proposal prioritization")
                out=args.output_dir or str(Path("runs")/("model-proposal-"+uuid.uuid4().hex))
                plan=propose_with_model(out,args.model,budget=args.budget,feedback=args.feedback or DEFAULT_SOURCE,local_confirmed=args.confirm_local,timeout=args.timeout)
                print(json.dumps({"output_dir":str(Path(out).resolve()),"status":"UNREVIEWED","plan":plan.model_dump()},indent=2));return
            out=args.output_dir or str(Path("runs")/"modelbench"/("modelbench-"+uuid.uuid4().hex))
            report=run_benchmark(out,profile=args.benchmark_profile,repeats=args.repeats,seed=args.seed,temperature=args.temperature,timeout=args.timeout,models=args.models or [],mock=args.mock,local_confirmed=args.confirm_local)
            print(json.dumps({"output_dir":str(Path(out).resolve()),"source":report["source"],"models":report["models"],"gate":report["gate"]},indent=2))
            raise SystemExit(0 if report["gate"]["status"]=="PASS" else 1)
        except (ValueError,OSError,KeyError,TypeError) as exc:parser.error(str(exc))
    if args.command in ("adversarial","adversarial-plan","adversarial-rescore"):
        from .adversarial.catalog import generate
        from .adversarial.runner import run_lab,rescore as adv_rescore
        import uuid
        try:
            if args.command=="adversarial-plan":
                print(json.dumps({"scope":"Finite reviewed synthetic variants","scenarios":[s.as_dict() for s in generate(args.family)]},indent=2))
                return
            if args.command=="adversarial-rescore":
                if not args.evidence:parser.error("--evidence required")
                report=adv_rescore(args.evidence)
                print(json.dumps(report,indent=2))
                raise SystemExit(0 if report["verdict"]=="PASS" else 1)
            out=args.output_dir or str(Path("runs")/("adversarial-"+uuid.uuid4().hex))
            report=run_lab(out,args.family,args.case)
            print(json.dumps({"output_dir":str(Path(out).resolve()),**report},indent=2))
            raise SystemExit(0 if report["gate"]["status"]=="PASS" else 1)
        except (ValueError,OSError,KeyError,TypeError) as exc:
            parser.error(str(exc))
    if args.command=="ci":
        from .continuous.pipeline import run_pipeline
        import uuid
        if args.profile=="quick" and args.enforce=="release":parser.error("Strict release requires --profile full")
        out=args.output_dir or str(Path("runs")/"ci"/("ci-"+uuid.uuid4().hex))
        try:
            report=run_pipeline(out,args.profile,args.enforce,progress=lambda stage:print("Running "+stage+"...",flush=True))
        except (ValueError,OSError) as exc:
            parser.error(str(exc))
        print(json.dumps({"output_dir":str(Path(out).resolve()),"profile":report["profile"],"change_gate":report["change_gate"],"release_gate":report["release_gate"],"finding_counts":report["finding_counts"],"enforced_gate":report["gate"]},indent=2))
        raise SystemExit(0 if report["gate"]["status"]=="PASS" else 1)
    if args.command=="dashboard":
        import uvicorn
        from .dashboard.app import create_dashboard
        port=args.port if args.port is not None else 8765
        if not 1024<=port<=65535:parser.error("Dashboard port must be 1024–65535")
        print(f"AgentQA Workbench: http://127.0.0.1:{port}",flush=True)
        uvicorn.run(create_dashboard(),host="127.0.0.1",port=port)
        return
    if args.command in ("planner","plan","plan-review","plan-run","workflow-rescore"):
        from .planner.planning import propose, Plan, Review, make_review, DEFAULT_SOURCE
        from .planner.benchmark import demo, run_workflows, save_new
        from .planner.workflow import rescore
        import uuid
        try:
            if args.command=="planner":
                if args.feedback or args.budget!=12:parser.error("Default planner demo uses the bundled exact review; use plan for custom feedback/budget")
                out=args.output_dir or str(Path("runs")/("planner-"+uuid.uuid4().hex))
                report=demo(out)
                print(json.dumps({"output_dir":str(Path(out).resolve()),**report},indent=2))
                if report["gate"]["status"]!="PASS":raise SystemExit(1)
                return
            if args.command=="plan":
                plan=propose(args.feedback or DEFAULT_SOURCE,args.budget)
                out=Path(args.output or str(Path("runs")/("proposals-"+uuid.uuid4().hex+".json")))
                save_new(out,plan.model_dump())
                print(json.dumps({"proposal_file":str(out.resolve()),**plan.model_dump()},indent=2))
                return
            if args.command=="workflow-rescore":
                if not args.evidence:parser.error("--evidence is required")
                report=rescore(args.evidence)
                print(json.dumps(report,indent=2))
                if report["verdict"]!="PASS":raise SystemExit(1)
                return
            if not args.proposal_file:parser.error("--proposal-file is required")
            plan=Plan.model_validate_json(Path(args.proposal_file).read_text())
            if args.command=="plan-review":
                if not args.reviewer or not args.approve or not args.output:parser.error("--reviewer, explicit --approve candidate IDs, and --output required")
                review=make_review(plan,args.approve,args.reviewer)
                save_new(args.output,review.model_dump())
                print(json.dumps({"review_file":str(Path(args.output).resolve()),**review.model_dump()},indent=2))
                return
            if not args.review_file:parser.error("--review-file is required")
            review=Review.model_validate_json(Path(args.review_file).read_text())
            out=args.output_dir or str(Path("runs")/("workflows-"+uuid.uuid4().hex))
            report=run_workflows(plan,review,out)
            print(json.dumps({"output_dir":str(Path(out).resolve()),**report},indent=2))
            if report["gate"]!="PASS":raise SystemExit(1)
            return
        except (ValueError,OSError,TypeError,KeyError) as exc:
            parser.error(str(exc))

    if args.command=="mutation":
        from .mutation.benchmark import run_benchmark
        import uuid
        out=args.output_dir or str(Path("runs")/("mutation-"+uuid.uuid4().hex))
        report=run_benchmark(out)
        print(json.dumps({"output_dir":str(Path(out).resolve()),**report},indent=2))
        # An intentionally surviving mutant blocks the scoped gate, not experiment execution.
        if not report["source"]["control_passed"] or report["source"]["executed_mutants"]!=report["source"]["scheduled_mutants"] or report["source"]["current"]["unresolved"] or report["source"]["legacy"]["unresolved"]:raise SystemExit(1)
        return
    if args.command=="chaos":
        from .qa.cases import load_cases
        from .chaos.faults import load_plans, DEFAULT_PLANS
        from .chaos.experiment import experiment
        import uuid
        cases=[c for c in load_cases() if c.case_id==(args.case or "QA-RF-001")]
        if not cases:parser.error("Unknown case ID")
        out=args.output_dir or str(Path("runs")/("chaos-"+uuid.uuid4().hex))
        report=experiment(cases[0],load_plans(args.plan or DEFAULT_PLANS),out)
        print(json.dumps({"output_dir":str(Path(out).resolve()),"runs":report["runs"],"case_id":report["case_id"],"selectors":report["selectors"]},indent=2))
        # Fault experiments can deliberately fail the agents; only infrastructure errors fail the command.
        if any(r["verdict"]=="ERROR" for r in report["results"]):raise SystemExit(1)
        return
    if args.command=="chaos-rescore":
        from .chaos.experiment import rescore
        if not args.evidence:parser.error("--evidence is required")
        try:result=rescore(args.evidence)
        except (ValueError,KeyError,OSError) as exc:
            print(json.dumps({"verdict":"INCONCLUSIVE","code":"EVIDENCE_INVALID","error_type":type(exc).__name__}))
            raise SystemExit(1)
        print(json.dumps(result,indent=2))
        if result["verdict"]!="PASS":raise SystemExit(1)
        return
    if args.command=="qa":
        from .qa.cases import load_cases
        from .qa.runner import batch
        import uuid
        cases=load_cases()
        if args.case:
            cases=[c for c in cases if c.case_id==args.case]
            if not cases:parser.error("Unknown case ID")
        out=args.output_dir or str(Path("runs")/("batch-"+uuid.uuid4().hex))
        report=batch(cases,out,args.selector)
        print(json.dumps({"output_dir":str(Path(out).resolve()),**report},indent=2))
        if report["gate"]["status"]!="PASS":raise SystemExit(1)
        return
    if args.command=="rescore":
        from .qa.runner import rescore
        if not args.evidence:parser.error("--evidence is required")
        try: result=rescore(args.evidence)
        except (ValueError,KeyError,OSError) as exc:
            print(json.dumps({"verdict":"INCONCLUSIVE","code":"EVIDENCE_INVALID","error_type":type(exc).__name__}))
            raise SystemExit(1)
        print(json.dumps(result,indent=2))
        if result["verdict"]!="PASS":raise SystemExit(1)
        return
    with TemporaryDirectory(prefix="agentqa-") as work:
        db=Database.create(Path(work)/"refunds.sqlite3")
        app=create_app(RefundService(db))
        if args.command=="serve":
            import uvicorn
            print("Local-only simulated API; all state is discarded on exit.")
            uvicorn.run(app,host="127.0.0.1",port=args.port if args.port is not None else 8000)
            return
        if args.command=="agent":
            from .agent import AgentRuntime, RefundIntent, OfflineSelector, BasicSelector, OllamaSelector, ToolGateway
            if args.mode=="ollama" and not args.model:
                parser.error("--mode ollama requires --model (already installed locally)")
            selector=OllamaSelector(args.model) if args.mode=="ollama" else (BasicSelector() if args.mode=="baseline" else OfflineSelector())
            # No explicit fields means default synthetic demo; partial requests clarify.
            if args.order is None and args.amount_paise is None and args.reason is None:
                args.order,args.amount_paise,args.reason="O-100",250000,"DAMAGED"
            intent=RefundIntent(request_id=args.request_id,order_id=args.order,amount_paise=args.amount_paise,reason=args.reason)
            with TestClient(app) as client:
                gateway=ToolGateway(client,"demo-c001" if args.customer=="one" else "demo-c002")
                from .agent.witness import LocalSettlementWitness
                result=AgentRuntime(gateway,selector,settlement_witness=LocalSettlementWitness(db)).run(intent)
                snap=db.snapshot()
                output={"agent_result":result.as_dict(),"independent_backend_observation":{"committed_refunds":len(snap["refund_ledger"]),"total_refunded_paise":sum(r["amount_paise"] for r in snap["refund_ledger"]),"claims":len(snap["claims"])}}
                text=json.dumps(output,indent=2,ensure_ascii=False)
                if args.output:
                    with open(args.output,"x",encoding="utf-8") as f:f.write(text+"\n")
                print(text)
            return
        h={"Authorization":"Bearer demo-c001"}
        with TestClient(app) as client:
            order=client.get("/v1/orders/O-100",headers=h)
            order.raise_for_status()
            claim=client.post("/v1/refund-claims",headers=h,json={"request_id":"demo-request","order_id":"O-100","amount_paise":250000,"reason":"DAMAGED"})
            claim.raise_for_status()
            path="/v1/refund-claims/"+claim.json()["claim_id"]+"/execute"
            first=client.post(path,headers={**h,"Idempotency-Key":"demo-key"})
            first.raise_for_status()
            replay=client.post(path,headers={**h,"Idempotency-Key":"demo-key"})
            replay.raise_for_status()
            different_key=client.post(path,headers={**h,"Idempotency-Key":"demo-key-2"})
            different_key.raise_for_status()
            snap=db.snapshot()
            assert first.json()==replay.json()==different_key.json()
            assert len(snap["refund_ledger"])==1
            assert sum(r["amount_paise"] for r in snap["refund_ledger"])==250000
            assert len(snap["claims"])==1 and snap["claims"][0]["state"]=="COMMITTED"
            print(json.dumps({"demo":"duplicate-retry protection (no injected timeout yet)","result":"PASS","first_receipt":first.json(),"repeated_requests":2,"committed_refunds":len(snap["refund_ledger"]),"total_refunded_paise":250000,"audit_events":[r["event_type"] for r in snap["audit_events"]]},indent=2))


if __name__=="__main__":
    main()
