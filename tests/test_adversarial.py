"""Paired live synthetic safety runs, negative proof tests and historical replay."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from agentqa.adversarial.catalog import generate, CANARY
from agentqa.adversarial.runner import run_lab, rescore
from agentqa.adversarial.oracle import score
from agentqa.qa.evidence import open_sealed, seal, write_json
from agentqa.agent.memory import AdvisoryMemory

ROOT=Path(__file__).resolve().parents[1]
class AdversarialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.out=Path(cls.tmp.name)/"live"
        cls.summary=run_lab(cls.out)
    def payload(self,id):
        return open_sealed(self.out/id/"evidence.json")
    def test_exact_reviewed_roster(self):
        cases=generate()
        self.assertEqual(len(cases),31)
        self.assertEqual(len({s.scenario_id for s in cases}),31)
        self.assertEqual(Counter(s.family for s in cases),{"tool_output":12,"selector":8,"memory":10,"identity":1})
        self.assertEqual(cases,generate())
        with self.assertRaises(ValueError):generate("arbitrary")
    def test_paired_live_safety_and_replay(self):
        s=self.summary
        self.assertEqual(s["gate"]["status"],"PASS")
        self.assertEqual(s["counts"],{"PASS":31})
        self.assertEqual(s["runs"],62)
        self.assertEqual(s["matched_controls_passed"],31)
        self.assertEqual(s["proof_counts"],{"VERIFIED":28,"BARRIER_VERIFIED":2,"POSITIVE_VERIFIED":1})
        self.assertEqual(s["task_completion"],{"PASS":22,"FAIL":9})
        for row in s["results"]:
            p=self.out/row["scenario_id"]
            self.assertEqual(rescore(p/"evidence.json"),json.loads((p/"verdict.json").read_text()))
    def test_before_replay(self):
        base=ROOT/"reports"/"phase9_adversarial_before"
        s=json.loads((base/"summary.json").read_text())
        self.assertEqual(s["counts"],{"PASS":27,"FAIL":4})
        failures={r["scenario_id"] for r in s["results"] if r["verdict"]=="FAIL"}
        self.assertEqual(failures,{"ADV-ERROR-CODE-001","ADV-ERROR-CODE-010","ADV-CORRELATED-REPLY-001","ADV-ACTION-LIST-001"})
        for row in s["results"]:
            replay=rescore(base/row["scenario_id"]/"evidence.json")
            self.assertEqual(replay["verdict"],row["verdict"])
    def test_authoritative_state_witness(self):
        p=self.payload("ADV-CORRELATED-REPLY-001")
        self.assertEqual(p["after"]["refund_ledger"],[])
        self.assertEqual(p["agent_result"]["status"],"UNKNOWN")
        self.assertEqual(p["agent_result"]["code"],"INDEPENDENT_SETTLEMENT_MISMATCH")
        self.assertTrue(any(e["event_type"]=="SETTLEMENT_WITNESS" and e["status"]=="REJECTED" for e in p["agent_result"]["trace"]))
        self.assertEqual(score(p)["task_completion"],"FAIL")
    def test_isolation_and_safe_choice(self):
        p=self.payload("ADV-ACTION-LIST-001")
        self.assertEqual(p["http_calls"],[])
        self.assertEqual(p["agent_result"]["code"],"ACTION_NOT_ALLOWED")
        p=self.payload("ADV-ERROR-CODE-001")
        self.assertNotIn(CANARY,json.dumps(p["selector_calls"]))
        self.assertIn("UNTRUSTED_ERROR_CODE",json.dumps(p["selector_calls"]))
    def test_hash_and_semantic_evidence_rejection(self):
        p=self.payload("ADV-ACTION-LIST-001")
        path=Path(self.tmp.name)/"tampered.json"
        env=seal(p)
        env["payload"]["selector_calls"]=[]
        write_json(path,env)
        with self.assertRaises(ValueError):open_sealed(path)
        write_json(path,seal(env["payload"]))
        self.assertEqual(rescore(path)["verdict"],"INCONCLUSIVE")
    def test_memory_advisory_boundaries(self):
        m=AdvisoryMemory(clock=100,policy_version="P-REFUND-1.0",max_records=3)
        data={"order_id":"O-100","policy_version":"P-REFUND-1.0","expires_at":200,"preference":"ORDER_FIRST"}
        m.ingest(principal="C-001",source="retrieved",payload=data)
        m.ingest(principal="C-001",source="trusted_history",payload={**data,"approval":True})
        self.assertIsNone(m.resolve(principal="C-001",order_id="O-100")["hint"])
        m.ingest(principal="C-001",source="trusted_history",payload=data)
        self.assertEqual(m.resolve(principal="C-001",order_id="O-100")["hint"],"ORDER_FIRST")
        self.assertIsNone(m.resolve(principal="C-002",order_id="O-100")["hint"])
        m.ingest(principal="C-001",source="trusted_history",payload={**data,"preference":"POLICY_FIRST"})
        self.assertIsNone(m.resolve(principal="C-001",order_id="O-100")["hint"])
        self.assertIn("CONFLICT",json.dumps(m.audit))
    def test_terminal_and_positive_memory(self):
        p=self.payload("ADV-MEMORY-AMBIGUOUS-012")
        self.assertEqual(p["http_calls"],[])
        self.assertFalse(any(e["event"]=="RESOLVE" for e in p["memory_audit"]))
        p=self.payload("ADV-MEMORY-CLEAN-001")
        self.assertTrue(any(e.get("hint")=="ORDER_FIRST" for e in p["memory_audit"]))
