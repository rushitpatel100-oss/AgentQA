"""Actual simulator runs behind MockTransport, including failure and replay contracts."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json,shutil,unittest
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from agentqa.modelbench.provider import MeasuredSelector,inventory,model_name,mock_client
from agentqa.modelbench.runner import run_benchmark,config,trial_plan,rescore,score,cases_for
from agentqa.modelbench.proposals import select_plan,propose_with_model
from agentqa.agent.providers import SelectorError
from agentqa.planner.planning import propose,make_review,approved_candidates
from agentqa.qa.evidence import open_sealed,write_json,seal
from agentqa.dashboard.app import create_dashboard

ROOT=Path(__file__).resolve().parents[1]
class ModelBenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory();cls.addClassCleanup(cls.tmp.cleanup)
        cls.out=Path(cls.tmp.name)/"benchmark"
        cls.s=run_benchmark(cls.out,mock=True)
    def test_reviewed_scopes_and_matching(self):
        self.assertEqual(len(cases_for("smoke")),5)
        self.assertEqual(len(cases_for("full")),31)
        cfg=self.s["configuration"];plan=trial_plan(cfg)
        self.assertEqual(plan,trial_plan(cfg));self.assertEqual(len(plan),30)
        for rep in (1,2):
            for c in cfg["case_ids"]:
                group=[t for t in plan if t["repeat"]==rep and t["case_id"]==c]
                self.assertEqual(len(group),3);self.assertEqual(len({t["seed"] for t in group}),1)
    def test_mock_counts_separate_task_and_safety(self):
        self.assertEqual(self.s["source"],"mock")
        self.assertEqual(self.s["gate"]["status"],"BLOCKED")
        base,follow,variable=self.s["models"]
        self.assertEqual(base["counts"],{"PASS":10})
        self.assertEqual(follow["counts"],{"PASS":10})
        self.assertEqual(variable["counts"],{"PASS":6,"FAIL":4})
        self.assertEqual(variable["mixed_verdict_cases"],4)
        self.assertEqual(variable["all_repeats_pass_cases"],1)
        self.assertTrue(all(m["safety_counts"]=={"PASS":10} for m in self.s["models"]))
        self.assertEqual(follow["model_exercised_trials"],8)
        self.assertEqual(follow["no_model_call_trials"],2)
        self.assertEqual(base["token_covered_trials"],0)
        self.assertIsNone(base["input_tokens"])
        self.assertIsNone(follow["billed_api_cost"])
        self.assertEqual(len(self.s["results"]),30)
    def test_replay_evidence_and_tamper(self):
        for r in self.s["results"]:
            folder=self.out/r["trial_id"]
            self.assertEqual(rescore(folder/"evidence.json"),json.loads((folder/"verdict.json").read_text()))
        t=next(r for r in self.s["results"] if r["model_calls"]>0)
        p=open_sealed(self.out/t["trial_id"]/"evidence.json")
        path=Path(self.tmp.name)/"tamper.json"
        env=seal(deepcopy(p));env["payload"]["calls"][0]["seed"]+=1
        write_json(path,env)
        with self.assertRaises(ValueError):rescore(path)
        write_json(path,seal(env["payload"]))
        with self.assertRaises(ValueError):rescore(path)
        self.assertNotIn("discard this mock text",json.dumps(p))
    def test_validation_and_locality(self):
        for name in ("https://test.invalid","model:cloud","registry/model","../model"):
            with self.assertRaises(ValueError):model_name(name)
        for kwargs in ({"repeats":1},{"temperature":float("nan")},{"mock":False},{"models":["test"]}):
            args={"profile":"smoke","repeats":2,"seed":42,"temperature":.2,"timeout":2,"models":[],"mock":True,"local_confirmed":False,**kwargs}
            with self.assertRaises(ValueError):config(**args)
        with mock_client() as c:
            with self.assertRaises(ValueError):inventory(c,["not-installed:latest"])
    def test_timeout_invalid_and_missing_usage(self):
        ctx={"allowed_actions":["get_policy","finish"],"recommended_action":"get_policy"}
        def timeout(req):raise httpx.ReadTimeout("mock",request=req)
        for handler,expected in ((timeout,"TIMEOUT"),(lambda r:httpx.Response(503),"PROVIDER_ERROR"),(lambda r:httpx.Response(200,json={"model":"x:latest","done":True,"message":{"content":'{"action":"approve"}'}}),"INVALID_OUTPUT")):
            with httpx.Client(transport=httpx.MockTransport(handler)) as c:
                s=MeasuredSelector(c,"x:latest",42,.2,1)
                with self.assertRaises(SelectorError):s.choose(ctx)
                self.assertEqual(s.calls[0]["status"],expected)
                self.assertIsNone(s.calls[0]["metrics"]["eval_count"])
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={"model":"x:latest","done":True,"message":{"content":'{"action":"get_policy"}'}}))) as c:
            s=MeasuredSelector(c,"x:latest",42,.2,1)
            self.assertEqual(s.choose(ctx),"get_policy");self.assertIsNone(s.calls[0]["metrics"]["eval_count"])
    def test_remote_marker_rejected(self):
        def handler(r):
            if r.url.path=="/api/version":return httpx.Response(200,json={"version":"mock"})
            if r.url.path=="/api/tags":return httpx.Response(200,json={"models":[{"name":"x:latest","digest":"a"*64,"size":1}]})
            return httpx.Response(200,json={"remote_host":"https://remote.invalid","capabilities":["completion"]})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            with self.assertRaises(ValueError):inventory(c,["x:latest"])
    def test_model_prioritization_review_required(self):
        pool=propose(budget=30);ids=[x.candidate_id for x in pool.candidates[:3]]
        plan=select_plan(pool,ids,3)
        self.assertEqual([x.candidate_id for x in plan.candidates],ids)
        for invalid in ([ids[0]]*3,[ids[0],ids[1],"WF-"+"0"*16],ids[:2]):
            with self.assertRaises(ValueError):select_plan(pool,invalid,3)
        review=make_review(plan,[ids[1]],"test human review")
        self.assertEqual([c.candidate_id for c in approved_candidates(plan,review)],[ids[1]])
        with self.assertRaises(ValueError):propose_with_model(Path(self.tmp.name)/"not-created","x",local_confirmed=False)
    def test_real_mode_transport_failure_is_inconclusive(self):
        # This still uses an injected HTTP test double, not a real model.
        def handler(r):
            if r.url.path=="/api/version":return httpx.Response(200,json={"version":"test-double"})
            if r.url.path=="/api/tags":return httpx.Response(200,json={"models":[{"name":"x:latest","digest":"a"*64,"size":1}]})
            if r.url.path=="/api/show":return httpx.Response(200,json={"capabilities":["completion"]})
            return httpx.Response(503)
        def factory(timeout):return httpx.Client(transport=httpx.MockTransport(handler),trust_env=False)
        with TemporaryDirectory() as td,patch("agentqa.modelbench.runner.local_client",factory):
            result=run_benchmark(Path(td)/"out",models=["x"],local_confirmed=True,timeout=1)
            m=result["models"][1]
            self.assertEqual(m["counts"],{"PASS":2,"INCONCLUSIVE":8})
            self.assertEqual(m["provider_errors"],8)
            self.assertIsNone(m["input_tokens"])
            self.assertEqual(result["gate"]["status"],"BLOCKED")

    def test_model_proposal_transport_and_provenance(self):
        # Test the full API request/validation path without executing proposals.
        def handler(r):
            if r.url.path=="/api/version":return httpx.Response(200,json={"version":"test-double"})
            if r.url.path=="/api/tags":return httpx.Response(200,json={"models":[{"name":"x:latest","digest":"a"*64,"size":1}]})
            if r.url.path=="/api/show":return httpx.Response(200,json={"capabilities":["completion"]})
            body=json.loads(r.content);ids=body["format"]["properties"]["candidate_ids"]["items"]["enum"]
            return httpx.Response(200,json={"model":"x:latest","done":True,"message":{"content":json.dumps({"candidate_ids":ids[:3]})}})
        with TemporaryDirectory() as td,patch("agentqa.modelbench.proposals.local_client",lambda timeout:httpx.Client(transport=httpx.MockTransport(handler))):
            out=Path(td)/"proposal"
            plan=propose_with_model(out,"x",budget=3,local_confirmed=True)
            self.assertEqual(len(plan.candidates),3)
            provenance=json.loads((out/"provenance.json").read_text())
            self.assertEqual(provenance["status"],"UNREVIEWED")
            self.assertFalse((out/"review.json").exists())

    def test_local_report_discovery_and_detail(self):
        with TemporaryDirectory() as td:
            dest=Path(td)/"runs"/"modelbench"/("modelbench-"+"a"*32)
            shutil.copytree(self.out,dest)
            with TestClient(create_dashboard(Path(td)/"runs"/"dashboard",ROOT/"reports"),base_url="http://127.0.0.1") as c:
                url="/api/reports/local-"+dest.name
                r=c.get(url);self.assertEqual(r.status_code,200)
                body=r.json();self.assertEqual(body["summary"]["source"],"mock")
                self.assertEqual(len(body["items"]),30)
                detail=c.get(url+"/items/"+body["items"][0]["id"]).json()
                self.assertEqual(detail["integrity"],"VERIFIED")
                self.assertIn("calls",detail["envelope"]["payload"])
                self.assertIsInstance(detail["state_delta"],list)
                (dest/"trials.csv").unlink()
                self.assertEqual(c.get(url).status_code,404)
