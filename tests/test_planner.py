import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pydantic import ValidationError

from agentqa.mutation.catalog import CATALOG
from agentqa.planner.planning import (propose, make_review, approved_candidates, validate_candidate, validate_plan,
    DEFAULT_SOURCE, DEFAULT_REVIEW, Candidate, Review, Plan, identity, semantic, read_feedback)
from agentqa.planner.workflow import run_approved, compile_workflow, evaluate_workflow, rescore
from agentqa.planner.benchmark import run_workflows,paired_matrix
from agentqa.qa.evidence import seal,write_json

ROOT=Path(__file__).resolve().parents[1]

class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.p=propose()
        self.c=self.p.candidates[0]

    def test_deterministic_plan(self):
        self.assertEqual(self.p,propose())
        self.assertEqual(self.p.generated_count,120)
        self.assertEqual(len(self.p.candidates),12)
        self.assertEqual(len({c.candidate_id for c in self.p.candidates}),12)
        self.assertEqual(len({c.pattern for c in self.p.candidates}),7)

    def test_prioritize_live_mutants(self):
        self.assertEqual(set(self.p.feedback_survivors),{"M-14","M-15","M-16"})
        self.assertEqual({m for c in self.p.candidates[:3] for m in c.target_mutants},{"M-14","M-15","M-16"})

    def test_bundled_feedback_matches_prior_actual_report(self):
        report=ROOT/"reports/phase5_mutation/source/summary.json"
        self.assertEqual(read_feedback(DEFAULT_SOURCE),read_feedback(report))

    def test_budget_and_invalid_budget(self):
        self.assertEqual(len(propose(budget=3).candidates),3)
        for value in (0,31,True,1.0):
            with self.subTest(value=value),self.assertRaises(ValueError):propose(budget=value)

    def test_schema_rejects_code_expected_status_and_url(self):
        for k,v in (("code","print(1)"),("expected_status",200),("endpoint","https://example.org"),("actor","R-001")):
            with self.subTest(key=k),self.assertRaises(ValidationError):Candidate.model_validate({**self.c.model_dump(),k:v})

    def test_candidate_id_binds_semantics(self):
        with self.assertRaises(ValueError):validate_candidate(self.c.model_copy(update={"amount_paise":2}))

    def test_illegal_order_rejected_even_with_rehashed_id(self):
        fields={**semantic(self.c),"order_id":"O-104"}
        bad=self.c.model_copy(update={**fields,"candidate_id":identity(fields)})
        with self.assertRaises(ValueError):validate_candidate(bad)

    def test_amount_pattern_validation_even_with_rehashed_id(self):
        fields={**semantic(self.c),"amount_paise":500001}
        bad=self.c.model_copy(update={**fields,"candidate_id":identity(fields)})
        with self.assertRaises(ValueError):validate_candidate(bad)

    def test_rule_linkage_not_arbitrary(self):
        with self.assertRaises(ValueError):validate_candidate(self.c.model_copy(update={"rule":"BR-99"}))

    def test_duplicates_and_fixture_drift_rejected(self):
        with self.assertRaises(ValueError):validate_plan(self.p.model_copy(update={"candidates":[self.c,self.c]}))
        with self.assertRaises(ValueError):validate_plan(self.p.model_copy(update={"fixture_hash":"0"*64}))

    def test_duplicate_or_missing_feedback_rejected(self):
        data=json.loads(DEFAULT_SOURCE.read_text())
        data["mutants"][-1]=copy.deepcopy(data["mutants"][0])
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"bad.json";write_json(path,data)
            with self.assertRaises(ValueError):propose(path)

    def test_next_round_excludes_previously_executed(self):
        with TemporaryDirectory() as tmp:
            data=json.loads(DEFAULT_SOURCE.read_text())
            data["covered_candidate_ids"]=[c.candidate_id for c in self.p.candidates]
            for m in data["mutants"]:m["current_detection"]="KILLED"
            path=Path(tmp)/"feedback.json";write_json(path,data)
            n=propose(path)
            self.assertEqual(n.feedback_survivors,[])
            self.assertFalse({c.candidate_id for c in n.candidates}&set(data["covered_candidate_ids"]))

    def test_bundled_exact_review(self):
        r=Review.model_validate_json(DEFAULT_REVIEW.read_text())
        self.assertEqual(approved_candidates(self.p,r),self.p.candidates)
        self.assertEqual(r.review_scope,"bundled_development_review")

    def test_explicit_partial_review(self):
        r=make_review(self.p,[self.c.candidate_id],"Test reviewer")
        self.assertEqual(approved_candidates(self.p,r),[self.c])
        self.assertEqual(r.review_scope,"explicit_operator_review")

    def test_review_rejects_unknown_duplicate_empty(self):
        for ids in ([],["WF-"+"0"*16],[self.c.candidate_id]*2):
            with self.subTest(ids=ids),self.assertRaises(ValueError):make_review(self.p,ids,"Reviewer")
        with self.assertRaises(ValueError):make_review(self.p,[self.c.candidate_id],"  ")

    def test_plan_changes_invalidate_review(self):
        r=make_review(self.p,[self.c.candidate_id],"Reviewer")
        changed=self.c.model_copy(update={"rationale":"Altered after approval"})
        p=self.p.model_copy(update={"candidates":[changed,*self.p.candidates[1:]]})
        with self.assertRaises(ValueError):approved_candidates(p,r)

    def test_candidate_approval_hash_mismatch(self):
        r=make_review(self.p,[self.c.candidate_id],"Reviewer")
        bad=r.model_copy(update={"approved":[r.approved[0].model_copy(update={"candidate_hash":"0"*64})]})
        with self.assertRaises(ValueError):approved_candidates(self.p,bad)

class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=propose();cls.review=Review.model_validate_json(DEFAULT_REVIEW.read_text())
        cls.examples=run_approved(cls.p,cls.review)
        cls.by_pattern={c.pattern:(c,e,v) for c,e,v in cls.examples}

    def test_all_approved_workflows_pass(self):
        self.assertEqual(len(self.examples),12)
        self.assertTrue(all(v["verdict"]=="PASS" for c,e,v in self.examples))
        self.assertEqual(sum(len(v["checks"]) for c,e,v in self.examples),186)

    def test_reviewed_workflows_bound_and_fixed_actions(self):
        for c,ev,v in self.examples:
            steps=compile_workflow(c)
            self.assertLessEqual(len(steps),6)
            self.assertEqual(len(steps),len(ev["records"]))
            self.assertTrue(all(s.operation in {"create","get","execute","approve"} for s in steps))

    def test_response_evidence_has_no_tokens(self):
        for c,e,v in self.examples:
            for token in ("demo-c001","demo-c002","demo-reviewer"):self.assertNotIn(token,json.dumps(e))

    def test_conflict_wrong_http_status_detected(self):
        c,e,v=self.by_pattern["request_conflict"]
        e=copy.deepcopy(e);e["records"][2]["status"]=200
        self.assertEqual(evaluate_workflow(e)["verdict"],"FAIL")

    def test_forbidden_mutation_detected_with_correct_status(self):
        c,e,v=self.by_pattern["customer_approval"]
        e=copy.deepcopy(e);e["records"][1]["after"]["claims"][0]["state"]="APPROVED"
        self.assertEqual(evaluate_workflow(e)["verdict"],"FAIL")

    def test_replay_receipt_tamper_detected(self):
        c,e,v=self.by_pattern["same_key_replay"]
        e=copy.deepcopy(e);e["records"][2]["body"]["transaction_id"]="TX-"+"a"*32
        self.assertEqual(evaluate_workflow(e)["verdict"],"FAIL")

    def test_missing_step_is_not_pass(self):
        c,e,v=self.by_pattern["same_key_replay"]
        e=copy.deepcopy(e);e["records"].pop()
        self.assertEqual(evaluate_workflow(e)["verdict"],"INCONCLUSIVE")

    def test_infrastructure_failure_not_defect_kill(self):
        c,e,v=self.by_pattern["same_key_replay"]
        e=copy.deepcopy(e);e["records"][1]["status"]=503
        self.assertEqual(evaluate_workflow(e)["verdict"],"INCONCLUSIVE")

    def test_snapshot_chain_invalid_is_inconclusive(self):
        c,e,v=self.by_pattern["same_key_replay"]
        e=copy.deepcopy(e);e["records"][1]["before"]["claims"]=[]
        self.assertEqual(evaluate_workflow(e)["verdict"],"INCONCLUSIVE")

    def test_cross_account_error_does_not_leak(self):
        c,e,v=self.by_pattern["cross_account"]
        e=copy.deepcopy(e);e["records"][1]["body"]["message"]="Owner is C-001"
        self.assertEqual(evaluate_workflow(e)["verdict"],"FAIL")

    def test_sealed_rescore_and_tamper(self):
        c,e,v=self.by_pattern["reviewer_flow"]
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"proof.json";write_json(path,seal(e));self.assertEqual(rescore(path),v)
            bad=seal(e);bad["payload"]["oracle_version"]="9.9"
            write_json(path,bad)
            with self.assertRaises(ValueError):rescore(path)

    def test_partial_workflow_execution_review_enforced(self):
        r=make_review(self.p,[self.p.candidates[0].candidate_id],"test")
        with TemporaryDirectory() as tmp:
            report=run_workflows(self.p,r,Path(tmp)/"workflow")
            self.assertEqual(report["counts"],{"PASS":1})
            with self.assertRaises(FileExistsError):run_workflows(self.p,r,Path(tmp)/"workflow")

    def test_actual_surviving_mutants_detected_by_approved_http_tests(self):
        subset=[m for m in CATALOG if m.mutant_id in ("M-14","M-15","M-16")]
        with TemporaryDirectory() as tmp:
            r=paired_matrix(self.p,self.review,Path(tmp)/"matrix",subset)
            self.assertTrue(r["control_passed"])
            self.assertTrue(r["source_unchanged"])
            self.assertEqual(r["original"]["survived"],3)
            self.assertEqual(r["expanded"]["killed"],3)
            self.assertEqual(r["newly_killed"],["M-14","M-15","M-16"])

if __name__=="__main__":unittest.main()
