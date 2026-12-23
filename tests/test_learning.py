"""Exact approvals, finite operators, retention and feedback loop."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from fastapi.testclient import TestClient
from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.reports import archives,checked_envelope
from agentqa.learning.engine import compile_report,record,score_candidate
from agentqa.learning.store import LearningStore,GenerateRequest,ApprovalRequest,RunRequest,RetainRequest,PackRunRequest
from agentqa.dashboard.jobs import Workspace
from agentqa.qa.evidence import seal,write_json,digest

ROOT=Path(__file__).resolve().parents[1]
REPORTS=ROOT/"reports"
def arc(id):return next(r for r in archives(REPORTS) if r.id==id)

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.w=Workspace(Path(self.tmp.name)/"dashboard",REPORTS);self.l=LearningStore(self.w)
    def tearDown(self):
        self.w.close();self.tmp.cleanup()
    def draft(self,id="archive-modelbench-phase12",budget=2):
        return self.l.generate(GenerateRequest(report_id=id,budget=budget))
    def approve(self,d,ids=None):
        ids=ids or [c["candidate_id"] for c in d["plan"]["candidates"]]
        return self.l.approve(d["id"],ApprovalRequest(plan_hash=d["plan_hash"],reviewer="QA reviewer",candidate_ids=ids))
    def run_cycle(self,d):return self.l.run(d["id"],RunRequest(plan_hash=d["plan_hash"]))
    def retain(self,d,r,ids=None):
        ids=ids or r["summary"]["candidate_ids"]
        return self.l.retain(d["id"],RetainRequest(run_id=r["summary"]["run_id"],result_hash=r["result_hash"],candidate_ids=ids))
    def test_compile_mock_dedup_budget_and_replay(self):
        p=compile_report(arc("archive-modelbench-phase12"),2)
        self.assertEqual((p["supported_unique"],len(p["candidates"]),p["deferred_candidates"]),(27,2,25))
        self.assertEqual(p["source"],"mock")
        for c in p["candidates"]:
            v=score_candidate(c,record(c));self.assertEqual(v["verdict"],"PASS");self.assertEqual(v["outcome"]["perturbed_task"],"FAIL")
    def test_historical_ci_targets_all_six_and_detects_mutants(self):
        p=compile_report(arc("archive-ci-phase11"),12)
        self.assertEqual(p["supported_unique"],6)
        rows=[score_candidate(c,record(c)) for c in p["candidates"]]
        self.assertTrue(all(r["verdict"]=="PASS" for r in rows))
        self.assertEqual(sum(r["outcome"].get("mutated")=="FAIL" for r in rows),3)
        self.assertEqual(sum(r["outcome"].get("fault_proof")=="VERIFIED" for r in rows),3)
    def test_no_findings_no_fabricated_candidates(self):
        p=compile_report(arc("archive-ci-phase14"),8);self.assertEqual(p["candidates"],[])
    def test_explicit_review_and_subset(self):
        d=self.draft()
        with self.assertRaises(ValueError):self.run_cycle(d)
        with self.assertRaises(ValueError):self.l.approve(d["id"],ApprovalRequest(plan_hash="a"*64,reviewer="QA",candidate_ids=[d["plan"]["candidates"][0]["candidate_id"]]))
        ids=[d["plan"]["candidates"][0]["candidate_id"]]
        self.approve(d,ids)
        with self.assertRaises(ValueError):self.approve(d)
        r=self.run_cycle(d)
        self.assertEqual(r["summary"]["candidate_ids"],ids)
        self.assertEqual(r["summary"]["counts"],{"PASS":1})
    def test_review_rejects_duplicate_and_unknown_ids(self):
        d=self.draft();id=d["plan"]["candidates"][0]["candidate_id"]
        for ids in ([id,id],["LR-unknown"]):
            with self.assertRaises(ValueError):self.approve(d,ids)
    def test_changed_source_and_plan_block_execution(self):
        d=self.draft();self.approve(d)
        with patch("agentqa.learning.engine.source_digest",return_value=("a"*64,{})):
            with self.assertRaises(ValueError):self.run_cycle(d)
        path=self.l.cycle_path(d["id"],"plan.json");data=checked_envelope(__import__("json").loads(path.read_text()))["payload"]
        data["candidates"][0]["definition"]["target"]="QA-RF-999";write_json(path,seal(data))
        with self.assertRaises(ValueError):self.run_cycle(d)
    def test_promotion_feedback_and_pack_rerun(self):
        d=self.draft();self.approve(d);r=self.run_cycle(d)
        pack=self.retain(d,r);self.assertEqual(len(pack["pack"]["entries"]),2)
        self.assertEqual(len(self.retain(d,r)["pack"]["entries"]),2)
        next=self.draft();self.assertEqual(next["plan"]["already_retained"],2)
        self.assertTrue(set(r["summary"]["candidate_ids"]).isdisjoint(c["candidate_id"] for c in next["plan"]["candidates"]))
        rerun=self.l.run_pack(PackRunRequest(pack_hash=pack["pack_hash"]));self.assertEqual(rerun["summary"]["counts"],{"PASS":2})
    def test_retain_rejects_stale_hash_and_tampered_evidence(self):
        d=self.draft(budget=1);self.approve(d);r=self.run_cycle(d);rid=r["summary"]["run_id"];cid=r["summary"]["candidate_ids"][0]
        with self.assertRaises(ValueError):self.l.retain(d["id"],RetainRequest(run_id=rid,result_hash="f"*64,candidate_ids=[cid]))
        path=self.l.run_path(d["id"],rid,cid,"evidence.json");e=checked_envelope(__import__("json").loads(path.read_text()))["payload"]
        e["attack"]["agent_result"]["status"]="COMMITTED";write_json(path,seal(e))
        with self.assertRaises(ValueError):self.retain(d,r)
    def test_inconclusive_execution_not_retained(self):
        d=self.draft(budget=1);self.approve(d)
        with patch("agentqa.learning.store.record",side_effect=RuntimeError("injected worker failure")):
            r=self.run_cycle(d)
        self.assertEqual(r["summary"]["counts"],{"INCONCLUSIVE":1});self.assertEqual(r["summary"]["gate"],"BLOCKED")
        with self.assertRaises((ValueError,OSError)):self.retain(d,r)
    def test_api_complete_flow_and_boundary(self):
        with TestClient(create_dashboard(Path(self.tmp.name)/"api",REPORTS),base_url="http://localhost") as c:
            headers={"X-AgentQA-Local":"1"}
            self.assertEqual(c.post("/api/learning/cycles",json={"report_id":"archive-modelbench-phase12"}).status_code,403)
            d=c.post("/api/learning/cycles",json={"report_id":"archive-modelbench-phase12","budget":1},headers=headers).json()
            path="/api/learning/cycles/"+d["id"];ids=[d["plan"]["candidates"][0]["candidate_id"]]
            self.assertEqual(c.post(path+"/run",json={"plan_hash":d["plan_hash"]},headers=headers).status_code,422)
            self.assertEqual(c.post(path+"/approve",json={"plan_hash":d["plan_hash"],"reviewer":"QA test","candidate_ids":ids},headers=headers).status_code,200)
            r=c.post(path+"/run",json={"plan_hash":d["plan_hash"]},headers=headers).json()
            self.assertEqual(r["summary"]["gate"],"PASS")
            self.assertEqual(c.get(path+"/runs/"+r["summary"]["run_id"]+"/items/"+ids[0]).status_code,200)
            self.assertEqual(c.post(path+"/retain",json={"run_id":r["summary"]["run_id"],"result_hash":r["result_hash"],"candidate_ids":ids},headers=headers).status_code,200)
            self.assertEqual(c.get("/api/learning/pack",headers={"host":"example.com"}).status_code,403)

if __name__=="__main__":unittest.main()
