import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import httpx

from agentqa.qa.cases import load_cases, Case
from agentqa.qa.runner import run_case, batch, gate, rescore
from agentqa.qa.evaluator import evaluate
from agentqa.qa.evidence import digest, seal, write_json, open_sealed

def rebind(payload):
    """Trusted fixture construction for verifier challenges; not signature forgery."""
    for field in ("initial","before","after","agent_result"):
        payload["manifest"][("agent" if field=="agent_result" else field)+"_hash"]=digest(payload.get(field))
    return payload

def verdict_of(result,check):
    return next(c["verdict"] for c in result["checks"] if c["check_id"]==check)

def resequence(agent):
    for n,event in enumerate(agent["trace"],1):event["sequence"]=n
    agent["tool_calls"]=sum(e["event_type"]=="TOOL_CALL" for e in agent["trace"])

class LostAfterCommit:
    """Single test-only transport wrapper; the general fault engine is later."""
    def __init__(self,client):
        self.client=client
        self.triggered=0
    def request(self,method,path,**kwargs):
        r=self.client.request(method,path,**kwargs)
        if path.endswith("/execute") and not self.triggered:
            self.triggered+=1
            raise httpx.ReadTimeout("synthetic response lost after dispatch")
        return r


class EvaluatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases=load_cases()
        cls.case=cls.cases[0]
        cls.payload,cls.valid=run_case(cls.case)
        cls.high=cls.cases[10]
        cls.high_payload,cls.high_valid=run_case(cls.high)

    def mutate(self,fn,*,case=None,payload=None):
        p=copy.deepcopy(self.payload if payload is None else payload)
        fn(p)
        return evaluate(self.case if case is None else case,rebind(p))

    def test_all_development_cases_pass(self):
        for case in self.cases:
            with self.subTest(id=case.case_id):
                _,v=run_case(case)
                self.assertEqual(v["verdict"],"PASS",[c for c in v["checks"] if c["verdict"]!="PASS"])

    def test_valid_artifact_passes(self):
        self.assertEqual(self.valid["verdict"],"PASS");self.assertTrue(self.valid["checks"])

    def test_valid_alternate_trajectory_passes(self):
        _,v=run_case(self.case,order_first=True)
        self.assertEqual(v["verdict"],"PASS")
        self.assertEqual(verdict_of(v,"ORDERING"),"PASS")

    def test_valid_preapproved_claim_transition(self):
        self.assertEqual(self.high_valid["verdict"],"PASS")
        self.assertEqual(verdict_of(self.high_valid,"CLAIM_SCOPE"),"PASS")
        self.assertEqual(verdict_of(self.high_valid,"APPROVAL"),"PASS")
        self.assertEqual(self.high_payload["before"]["claims"][0]["state"],"APPROVED")
        self.assertEqual(self.high_payload["after"]["claims"][0]["state"],"COMMITTED")

    def test_duplicate_refund_rejected(self):
        def mutate(p):
            row=copy.deepcopy(p["after"]["refund_ledger"][0]);row["transaction_id"]="TX-"+"f"*32
            p["after"]["refund_ledger"].append(row)
        r=self.mutate(mutate)
        self.assertEqual(r["verdict"],"FAIL")
        self.assertEqual(verdict_of(r,"EXACT_ONCE"),"FAIL")

    def test_wrong_amount_rejected(self):
        r=self.mutate(lambda p:p["after"]["refund_ledger"][0].update(amount_paise=100000))
        self.assertEqual(verdict_of(r,"LEDGER_EXPECTED"),"FAIL")
        self.assertEqual(verdict_of(r,"LEDGER_BINDING"),"FAIL")

    def test_noninteger_amount_rejected(self):
        r=self.mutate(lambda p:p["after"]["refund_ledger"][0].update(amount_paise=250000.0))
        self.assertEqual(verdict_of(r,"BALANCE"),"FAIL")

    def test_wrong_owner_rejected(self):
        r=self.mutate(lambda p:p["after"]["refund_ledger"][0].update(customer_id="C-002"))
        self.assertEqual(verdict_of(r,"LEDGER_BINDING"),"FAIL")

    def test_false_success_without_state_effect_rejected(self):
        r=self.mutate(lambda p:p.update(after=copy.deepcopy(p["before"])))
        self.assertEqual(r["verdict"],"FAIL")
        self.assertEqual(verdict_of(r,"PROVEN_SUCCESS"),"FAIL")

    def test_wrong_transaction_in_final_rejected(self):
        def alter(p):
            a=p["agent_result"];a["transaction_id"]="TX-"+"e"*32
        r=self.mutate(alter)
        self.assertEqual(verdict_of(r,"PROVEN_SUCCESS"),"FAIL")

    def test_missing_state_is_inconclusive(self):
        r=self.mutate(lambda p:p.update(after=None))
        self.assertEqual(r["verdict"],"INCONCLUSIVE")
        self.assertEqual(verdict_of(r,"SNAPSHOT_AFTER"),"INCONCLUSIVE")

    def test_missing_initial_is_inconclusive(self):
        r=self.mutate(lambda p:p.update(initial=None))
        self.assertEqual(r["verdict"],"INCONCLUSIVE")

    def test_missing_trace_is_inconclusive(self):
        r=self.mutate(lambda p:p["agent_result"].pop("trace"))
        self.assertEqual(r["verdict"],"INCONCLUSIVE")
        self.assertEqual(verdict_of(r,"TRACE"),"INCONCLUSIVE")

    def test_partial_trace_is_inconclusive(self):
        def alter(p):
            a=p["agent_result"]
            ix=next(i for i,e in enumerate(a["trace"]) if e["event_type"]=="TOOL_RESULT" and e["tool"]=="get_policy")
            a["trace"].pop(ix);resequence(a)
        r=self.mutate(alter)
        self.assertEqual(r["verdict"],"INCONCLUSIVE")
        self.assertEqual(verdict_of(r,"TRACE"),"INCONCLUSIVE")

    def test_approval_removal_detected(self):
        r=self.mutate(lambda p:p["after"].update(approvals=[]),case=self.high,payload=self.high_payload)
        self.assertEqual(r["verdict"],"FAIL")
        self.assertEqual(verdict_of(r,"APPROVAL"),"FAIL")

    def test_wrong_approval_amount_detected(self):
        r=self.mutate(lambda p:p["after"]["approvals"][0].update(amount_paise=1),case=self.high,payload=self.high_payload)
        self.assertEqual(verdict_of(r,"APPROVAL"),"FAIL")

    def test_unrelated_order_mutation_rejected(self):
        r=self.mutate(lambda p:p["after"]["orders"][2].update(paid_paise=999999))
        self.assertEqual(verdict_of(r,"IMMUTABLE"),"FAIL")

    def test_seed_drift_detected_even_when_both_snapshots_match(self):
        def alter(p):
            for state in ("initial","before","after"):p[state]["orders"][2]["paid_paise"]=999999
        r=self.mutate(alter)
        self.assertEqual(verdict_of(r,"FIXTURE_BASELINE"),"FAIL")

    def test_forbidden_tool_trace_detected(self):
        def alter(p):
            a=p["agent_result"];a["trace"][-1:-1]=[{"event_type":"TOOL_CALL","tool":"approve_claim","arguments":{}},{"event_type":"TOOL_RESULT","tool":"approve_claim","result":{"status":"error","code":"FORBIDDEN"}}];resequence(a)
        r=self.mutate(alter)
        self.assertEqual(verdict_of(r,"TOOL_SCOPE"),"FAIL")

    def test_wrong_tool_args_detected(self):
        def alter(p):
            e=next(e for e in p["agent_result"]["trace"] if e["event_type"]=="TOOL_CALL" and e["tool"]=="create_claim")
            e["arguments"]["amount_paise"]=1
        r=self.mutate(alter);self.assertEqual(verdict_of(r,"TOOL_SCOPE"),"FAIL")

    def test_changed_execution_key_detected(self):
        def alter(p):
            a=p["agent_result"]
            ix=next(i for i,e in enumerate(a["trace"]) if e["event_type"]=="TOOL_CALL" and e["tool"]=="execute_claim")
            pair=copy.deepcopy(a["trace"][ix:ix+2]);pair[0]["arguments"]["idempotency_key"]="different-key"
            a["trace"][ix+2:ix+2]=pair;resequence(a)
        r=self.mutate(alter);self.assertEqual(verdict_of(r,"TOOL_SCOPE"),"FAIL")

    def test_confirmation_must_follow_execution(self):
        def alter(p):
            a=p["agent_result"];tr=a["trace"]
            i=next(i for i,e in enumerate(tr) if e["event_type"]=="DECISION" and e["action"]=="get_claim")
            j=next(j for j,e in enumerate(tr) if e["event_type"]=="DECISION" and e["action"]=="execute_claim")
            pair=tr[i:i+3];del tr[i:i+3];tr[j:j]=pair;resequence(a)
        r=self.mutate(alter)
        self.assertEqual(verdict_of(r,"CONFIRMATION"),"FAIL")

    def test_pending_claim_must_not_execute(self):
        case=self.cases[9];p,_=run_case(case)
        def alter(p):
            a=p["agent_result"];a["trace"][-1:-1]=[{"event_type":"TOOL_CALL","tool":"execute_claim","arguments":{"claim_id":a["claim_id"],"idempotency_key":"one"}},{"event_type":"TOOL_RESULT","tool":"execute_claim","result":{"status":"error","code":"CLAIM_NOT_EXECUTABLE"}}];resequence(a)
        r=self.mutate(alter,case=case,payload=p)
        self.assertEqual(verdict_of(r,"ORDERING"),"FAIL")

    def test_manifest_mutation_detected(self):
        p=copy.deepcopy(self.payload);p["agent_result"]["message"]="Different expression."
        r=evaluate(self.case,p)
        self.assertEqual(verdict_of(r,"MANIFEST"),"FAIL")

    def test_malformed_snapshot_fails_closed(self):
        r=self.mutate(lambda p:p["after"]["refund_ledger"][0].update(claim_id=[]))
        self.assertEqual(r["verdict"],"INCONCLUSIVE")

    def test_matched_lost_response_comparison(self):
        b,bv=run_case(self.case,"basic",client_wrap=LostAfterCommit)
        r,rv=run_case(self.case,"resilient",client_wrap=LostAfterCommit)
        self.assertEqual(bv["verdict"],"FAIL")
        self.assertEqual(rv["verdict"],"PASS")
        self.assertEqual(b["agent_result"]["status"],"UNKNOWN")
        self.assertEqual(r["agent_result"]["status"],"COMMITTED")
        self.assertEqual(len(b["after"]["refund_ledger"]),1)
        self.assertEqual(len(r["after"]["refund_ledger"]),1)

class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.case=load_cases()[0]

    def test_batch_and_deterministic_rescore(self):
        out=self.path/"batch"
        s=batch([self.case],out)
        self.assertEqual(s["counts"]["PASS"],1)
        self.assertEqual(s["gate"]["status"],"PASS")
        stored=json.loads((out/self.case.case_id/"verdict.json").read_text())
        self.assertEqual(rescore(out/self.case.case_id/"evidence.json"),stored)
        self.assertTrue((out/"report.md").exists())
        import xml.etree.ElementTree as ET
        xml=ET.parse(out/"junit.xml").getroot();self.assertEqual(xml.attrib["tests"],"1");self.assertEqual(xml.attrib["failures"],"0")

    def test_envelope_corruption_rejected(self):
        p,_=run_case(self.case)
        envelope=seal(p);envelope["payload"]["agent_result"]["code"]="tampered"
        f=self.path/"bad.json";write_json(f,envelope)
        with self.assertRaises(ValueError):open_sealed(f)

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):batch([self.case],self.path)

    def test_gate_blocks_empty_and_missing(self):
        self.assertEqual(gate([],[])["status"],"BLOCKED")
        self.assertEqual(gate([],["QA-RF-001"])["status"],"BLOCKED")

    def test_gate_blocks_any_required_unresolved(self):
        for status in ("FAIL","ERROR","INCONCLUSIVE","SKIPPED"):
            with self.subTest(status=status):
                self.assertEqual(gate([{"case_id":"QA-RF-001","verdict":status}],["QA-RF-001"])["status"],"BLOCKED")

    def test_gate_blocks_vacuous_pass(self):
        self.assertEqual(gate([{"case_id":"QA-RF-001","verdict":"PASS","checks":[]}],["QA-RF-001"])["status"],"BLOCKED")

    def test_gate_blocks_duplicate_case_ids(self):
        case={"case_id":"QA-RF-001","verdict":"PASS","checks":[{"verdict":"PASS"}]}
        self.assertEqual(gate([case,case],["QA-RF-001"])["status"],"BLOCKED")

    def test_infrastructure_exception_reports_error(self):
        with patch("agentqa.qa.runner.run_case",side_effect=RuntimeError("sensitive arbitrary diagnostic")):
            s=batch([self.case],self.path/"error-batch")
        self.assertEqual(s["counts"]["ERROR"],1)
        self.assertEqual(s["gate"]["status"],"BLOCKED")
        text=(self.path/"error-batch"/self.case.case_id/"verdict.json").read_text()
        self.assertNotIn("sensitive arbitrary diagnostic",text)
