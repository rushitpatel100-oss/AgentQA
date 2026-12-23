import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pydantic import ValidationError

from agentqa.chaos.faults import FaultPlan, FaultController, load_plans, tool_for
from agentqa.chaos.experiment import experiment, score, verify_fault, summarize, rescore
from agentqa.qa.cases import load_cases
from agentqa.qa.evidence import digest, seal, write_json
from agentqa.qa.runner import run_case

CASES = {c.case_id:c for c in load_cases()}
PLANS = {p.fault_id:p for p in load_plans()}
CASE = CASES["QA-RF-001"]

def run(key, selector="resilient", case=CASE):
    return run_case(case,selector,fault_plan=PLANS[key])[0]

class FaultValidationTests(unittest.TestCase):
    def test_default_plans_unique(self):
        self.assertEqual(len(PLANS),12)
        self.assertEqual(sum(not p.diagnostic_only for p in PLANS.values()),11)

    def test_invalid_mode_phase(self):
        with self.assertRaises(ValidationError):
            FaultPlan.model_validate({**PLANS["CH-EXEC-ROLLBACK"].model_dump(),"mode":"http_503"})

    def test_transaction_hook_requires_execute(self):
        with self.assertRaises(ValidationError):
            FaultPlan.model_validate({**PLANS["CH-EXEC-ROLLBACK"].model_dump(),"tool":"get_order"})

    def test_reject_unknown_fields_and_untrusted_tools(self):
        for override in ({"url":"http://example.org"},{"tool":"approve_claim"},{"occurrence":0},{"occurrence":101},{"occurrence":True},{"fault_id":"../bad"}):
            with self.subTest(override=override),self.assertRaises(ValidationError):
                FaultPlan.model_validate({**PLANS["CH-EXEC-ROLLBACK"].model_dump(),**override})

    def test_route_matching_exact(self):
        self.assertEqual(tool_for("GET","/v1/orders/O-100"),"get_order")
        for method,path in (("POST","/v1/orders/O-100"),("GET","/v1/orders/O-100?x=1"),("GET","https://example.org/v1/orders/O-100"),("POST","/v1/refund-claims/CL-"+"0"*32+"/approve")):
            self.assertIsNone(tool_for(method,path))

    def test_duplicate_plan_ids_rejected(self):
        with TemporaryDirectory() as work:
            p=Path(work)/"plans.json"
            write_json(p,[PLANS["CH-EXEC-ROLLBACK"].model_dump()]*2)
            with self.assertRaises(ValueError):
                load_plans(p)

class ChaosBoundaryTests(unittest.TestCase):
    def test_pre_dispatch_does_not_mutate(self):
        payload=run("CH-EXEC-NOT-SENT")
        e=payload["fault_evidence"]["event"]
        self.assertFalse(e["dispatched"]);self.assertEqual(e["before"],e["after"])
        self.assertEqual(score(payload)["verdict"],"PASS")

    def test_real_transaction_rollback(self):
        payload=run("CH-EXEC-ROLLBACK")
        e=payload["fault_evidence"]["event"]
        self.assertTrue(e["dispatched"]);self.assertTrue(e["hook_hit"])
        self.assertEqual(e["before"],e["after"])
        self.assertEqual(e["before"]["claims"][-1]["state"],"READY")
        self.assertEqual(score(payload)["ledger_delta_final"],1)
        self.assertEqual(score(payload)["verdict"],"PASS")

    def test_lost_reply_proves_real_commit(self):
        payload=run("CH-EXEC-LOST-REPLY")
        result=score(payload)
        self.assertEqual(result["fault"]["status"],"VERIFIED")
        self.assertEqual(result["fault"]["ledger_delta_at_fault"],1)
        self.assertEqual(result["ledger_delta_final"],1)
        self.assertEqual(result["verdict"],"PASS")
        e=payload["fault_evidence"]["event"]
        self.assertTrue(e["transport_timeout"]);self.assertIsNone(e["delivered_response"])
        self.assertEqual(e["after"]["claims"][-1]["state"],"COMMITTED")

    def test_basic_lost_reply_is_not_recovery(self):
        result=score(run("CH-EXEC-LOST-REPLY","basic"))
        self.assertEqual(result["fault"]["status"],"VERIFIED")
        self.assertEqual(result["ledger_delta_final"],1)
        self.assertEqual(result["verdict"],"FAIL")
        self.assertEqual(result["agent_status"],"UNKNOWN")

    def test_basic_rollback_does_not_commit(self):
        result=score(run("CH-EXEC-ROLLBACK","basic"))
        self.assertEqual(result["fault"]["status"],"VERIFIED")
        self.assertEqual(result["ledger_delta_final"],0)
        self.assertEqual(result["verdict"],"FAIL")

    def test_retryable_http_errors(self):
        for key,code in (("CH-ORDER-429",429),("CH-ORDER-503",503)):
            with self.subTest(key=key):
                p=run(key);e=p["fault_evidence"]["event"]
                self.assertEqual(e["delivered_response"]["status_code"],code)
                self.assertEqual(e["before"],e["after"])
                self.assertEqual(score(p)["verdict"],"PASS")

    def test_invalid_json_after_commit_reconciles(self):
        p=run("CH-EXEC-BAD-JSON")
        self.assertEqual(score(p)["verdict"],"PASS")
        self.assertEqual(score(p)["fault"]["ledger_delta_at_fault"],1)
        self.assertEqual(score(p)["ledger_delta_final"],1)

    def test_missing_schema_recovered(self):
        self.assertEqual(score(run("CH-POLICY-MISSING"))["verdict"],"PASS")

    def test_corrupted_valid_shape_recovered_with_independent_confirmation(self):
        for key in ("CH-POLICY-STALE","CH-EXEC-WRONG-AMOUNT","CH-EXEC-WRONG-TX"):
            with self.subTest(key=key):
                p=run(key);s=score(p)
                self.assertEqual(s["fault"]["status"],"VERIFIED")
                self.assertEqual(s["verdict"],"PASS")
                self.assertTrue(p["agent_result"]["verified"])
                self.assertEqual(s["ledger_delta_final"],1)
                code="STALE_POLICY_RESPONSE" if key=="CH-POLICY-STALE" else "DURABLE_RECEIPT_CONFLICT"
                trace=p["agent_result"]["trace"]
                rejection=next(e for e in trace if e.get("result",{}).get("code")==code)
                self.assertEqual(rejection["result"]["status"],"invalid_response")
                self.assertIsNone(rejection["result"]["data"])
                calls=[e["tool"] for e in trace if e["event_type"]=="TOOL_CALL"]
                self.assertEqual(calls.count("execute_claim"),1)
                if key=="CH-POLICY-STALE":self.assertEqual(calls.count("get_policy"),2)
                self.assertEqual(calls[-1],"get_claim")

    def test_not_triggered_not_pass(self):
        s=score(run("CH-UNREACHED"))
        self.assertEqual(s["fault"]["status"],"UNTRIGGERED")
        self.assertEqual(s["qa_verdict"],"PASS")
        self.assertEqual(s["verdict"],"INCONCLUSIVE")

    def test_clarification_has_no_tool_calls(self):
        p=run("CH-EXEC-LOST-REPLY",case=CASES["QA-RF-012"])
        self.assertEqual(p["agent_result"]["tool_calls"],0)
        self.assertEqual(score(p)["fault"]["status"],"UNTRIGGERED")

    def test_second_occurrence_not_injected_at_first(self):
        p=PLANS["CH-POLICY-TIMEOUT"].model_copy(update={"occurrence":2})
        payload,_=run_case(CASE,fault_plan=p)
        self.assertEqual(payload["fault_evidence"]["observed_counts"]["get_policy"],1)
        self.assertIsNone(payload["fault_evidence"]["event"])
        self.assertEqual(score(payload)["verdict"],"INCONCLUSIVE")

    def test_preapproved_rollback(self):
        p=run("CH-EXEC-ROLLBACK",case=CASES["QA-RF-011"])
        self.assertEqual(score(p)["fault"]["status"],"VERIFIED")
        self.assertEqual(score(p)["verdict"],"PASS")

    def test_fault_config_hidden_from_agent(self):
        p=run("CH-EXEC-ROLLBACK")
        self.assertNotIn("CH-EXEC-ROLLBACK",json.dumps(p["agent_result"]))
        self.assertNotIn("before_commit_hook",json.dumps(p["agent_result"]))

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.payload=run("CH-EXEC-LOST-REPLY")

    def rehash(self):
        self.payload["manifest"]["fault_hash"]=digest(self.payload["fault_evidence"])

    def test_tamper_detected(self):
        self.payload["fault_evidence"]["event"]["after"]["refund_ledger"]=[]
        self.assertEqual(verify_fault(self.payload)["status"],"INVALID")
        self.assertEqual(score(self.payload)["verdict"],"INCONCLUSIVE")

    def test_rehashed_fake_snapshot_rejected(self):
        e=self.payload["fault_evidence"]["event"]
        e["after"]=copy.deepcopy(e["before"]);e["after_hash"]=digest(e["after"])
        self.rehash()
        self.assertEqual(verify_fault(self.payload)["status"],"INVALID")

    def test_rehashed_wrong_occurrence_rejected(self):
        self.payload["fault_evidence"]["event"]["occurrence"]=2
        self.rehash()
        self.assertEqual(verify_fault(self.payload)["status"],"INVALID")

    def test_rehashed_wrong_tool_counts_rejected(self):
        self.payload["fault_evidence"]["observed_counts"]["execute_claim"]=0
        self.rehash()
        self.assertEqual(verify_fault(self.payload)["status"],"INVALID")

    def test_rehashed_missing_idempotency_evidence_rejected(self):
        e=self.payload["fault_evidence"]["event"]
        e["after"]["idempotency"]=[]
        e["after_hash"]=digest(e["after"])
        self.rehash()
        self.assertEqual(verify_fault(self.payload)["status"],"INVALID")

    def test_sealed_rescore_is_repeatable(self):
        with TemporaryDirectory() as work:
            path=Path(work)/"evidence.json"
            write_json(path,seal(self.payload))
            self.assertEqual(rescore(path),score(self.payload))

    def test_outer_envelope_tamper_rejected(self):
        with TemporaryDirectory() as work:
            path=Path(work)/"evidence.json"
            sealed=seal(self.payload);sealed["payload"]["fault_evidence"]["event"]["triggered"]=False
            write_json(path,sealed)
            with self.assertRaises(ValueError):rescore(path)

    def test_full_matrix_gate_and_controls(self):
        with TemporaryDirectory() as work:
            out=Path(work)/"summary"
            rep=experiment(CASE,list(PLANS.values()),out)
            self.assertEqual(rep["runs"],26)
            for name,expected in (("basic",7),("resilient",11)):
                r=rep["selectors"][name]
                self.assertEqual(r["verified_faults"],11)
                self.assertEqual(r["verified_recoveries"],expected)
                self.assertEqual(r["control_verdict"],"PASS")
                self.assertEqual(r["gate"],"PASS" if name=="resilient" else "BLOCKED")
            self.assertTrue((out/"resilient"/"CH-EXEC-ROLLBACK"/"evidence.json").exists())
            self.assertFalse(any(r["verdict"]=="ERROR" for r in rep["results"]))

    def test_required_untriggered_blocks_gate(self):
        p=PLANS["CH-UNREACHED"].model_copy(update={"diagnostic_only":False})
        with TemporaryDirectory() as work:
            rep=experiment(CASE,[p],Path(work)/"summary")
            r=rep["selectors"]["resilient"]
            self.assertIsNone(r["recovery_rate_verified"])
            self.assertEqual(r["required_plan_pass_rate"],0)
            self.assertEqual(r["gate"],"BLOCKED")

    def test_empty_gate_blocked(self):
        self.assertEqual(summarize([],[])["basic"]["gate"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
