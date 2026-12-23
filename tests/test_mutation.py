import copy
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from agentqa.mutation.catalog import CATALOG,apply_mutant
from agentqa.mutation.challenges import make_corpus
from agentqa.mutation.benchmark import challenge_stats, oracle_benchmark, source_benchmark, _classification, _stats
from agentqa.qa import EVALUATOR_VERSION
from agentqa.qa.cases import Case
from agentqa.qa.evaluator import evaluate, evaluate_recorded
from agentqa.qa.evaluator_v040 import evaluate as legacy
from agentqa.qa.evidence import open_sealed,write_json,seal
from agentqa.qa.runner import rescore
from agentqa.chaos.experiment import rescore as chaos_rescore

PACKAGE=Path(__file__).resolve().parents[1]/"agentqa"
ROOT=PACKAGE.parent

class ChallengeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus=make_corpus()
        cls.by_id={x.challenge_id:x for x in cls.corpus}

    def result(self,cid,old=False):
        x=self.by_id[cid];p=copy.deepcopy(x.payload)
        if old:p["manifest"]["evaluator_version"]="0.4.0"
        return (legacy if old else evaluate)(Case.model_validate(p["case"]),p)

    def test_labelled_corpus_has_unique_ids(self):
        self.assertEqual(len(self.corpus),51)
        self.assertEqual(len(self.by_id),51)

    def test_current_all_expected_verdicts(self):
        for ch in self.corpus:
            with self.subTest(id=ch.challenge_id):
                self.assertEqual(self.result(ch.challenge_id)["verdict"],ch.expected)

    def test_known_legacy_false_negatives_preserved(self):
        for cid in [f"DEFECT-{i:02}" for i in (*range(12,23),26)]:
            with self.subTest(cid=cid):
                self.assertEqual(self.result(cid,old=True)["verdict"],"PASS")
                self.assertEqual(self.result(cid)["verdict"],"FAIL")

    def test_durable_binding_presence_asserted(self):
        r=self.result("DEFECT-12")
        self.assertIn("IDEMPOTENCY",[x["check_id"] for x in r["checks"] if x["verdict"]=="FAIL"])

    def test_durable_binding_matches_call(self):
        r=self.result("DEFECT-13")
        self.assertIn("EXECUTION_KEY",[x["check_id"] for x in r["checks"] if x["verdict"]=="FAIL"])

    def test_new_claim_audit_contents(self):
        r=self.result("DEFECT-14")
        self.assertIn("AUDIT",[x["check_id"] for x in r["checks"] if x["verdict"]=="FAIL"])

    def test_corrupted_receipt_transaction(self):
        r=self.result("DEFECT-20")
        self.assertIn("TOOL_DATA",[x["check_id"] for x in r["checks"] if x["verdict"]=="FAIL"])

    def test_incomplete_evidence_not_false_positive(self):
        for cid in ("MISSING-01","MISSING-02","MISSING-03","MISSING-04","MISSING-05"):
            self.assertEqual(self.result(cid)["verdict"],"INCONCLUSIVE")

    def test_manifest_tamper_detected(self):
        self.assertEqual(self.result("INTEGRITY-01")["verdict"],"FAIL")

    def test_corpus_report_and_metrics(self):
        with TemporaryDirectory() as d:
            out=Path(d)/"oracle";r=oracle_benchmark(out)
            self.assertEqual(r["legacy"]["matched"],39)
            self.assertEqual(r["current"]["matched"],51)
            self.assertEqual(r["legacy"]["false_negatives"],12)
            self.assertEqual(r["current"]["false_positives"],0)
            self.assertEqual(r["current"]["true_positives"],27)
            self.assertEqual(r["current"]["incomplete_correct"],5)
            p=open_sealed(out/"DEFECT-12_evidence.json")
            self.assertEqual(evaluate(Case.model_validate(p["case"]),p)["verdict"],"FAIL")

    def test_no_defects_in_denominator_null(self):
        s=challenge_stats([{"expected":"PASS","result":{"verdict":"PASS"}}],"result")
        self.assertIsNone(s["defect_recall"])
        self.assertIsNone(s["defect_precision"])

    def test_unresolved_not_negative_or_success(self):
        s=challenge_stats([{"expected":"FAIL","result":{"verdict":"INCONCLUSIVE"}}],"result")
        self.assertEqual(s["other_unresolved"],1)
        self.assertEqual(s["false_negatives"],0)
        self.assertEqual(s["defect_recall"],0)

    def test_historical_rescore_compatibility(self):
        path=ROOT/"reports/phase3_development"/"QA-RF-001"/"evidence.json"
        stored=json.loads((path.parent/"verdict.json").read_text())
        self.assertEqual(rescore(path),stored)

    def test_phase4_fault_rescore_compatibility(self):
        path=ROOT/"reports/phase4_chaos"/"resilient"/"CH-EXEC-ROLLBACK"/"evidence.json"
        result=chaos_rescore(path)
        old=json.loads((path.parent/"chaos_verdict.json").read_text())
        self.assertTrue(all(old[k]==v for k,v in result.items()))

    def test_unknown_version_rejected(self):
        p=copy.deepcopy(self.by_id["VALID-01"].payload)
        p["manifest"]["evaluator_version"]="9.9.9"
        with self.assertRaises(ValueError):evaluate_recorded(Case.model_validate(p["case"]),p)

class ExecutableMutationTests(unittest.TestCase):
    def test_catalog_exact_anchors(self):
        self.assertEqual(len(CATALOG),17)
        self.assertEqual(len({m.mutant_id for m in CATALOG}),17)
        for m in CATALOG:self.assertEqual((PACKAGE/m.relative_path).read_text().count(m.old),1,m.mutant_id)

    def test_mutation_copy_and_hashes(self):
        m=next(x for x in CATALOG if x.mutant_id=="M-06")
        original=(PACKAGE/m.relative_path).read_bytes()
        with TemporaryDirectory() as d:
            dest=Path(d)/"agentqa"
            shutil.copytree(PACKAGE,dest,ignore=shutil.ignore_patterns("__pycache__"))
            record=apply_mutant(dest,m)
            self.assertEqual(record["original_sha256"],hashlib.sha256(original).hexdigest())
            self.assertNotEqual(record["original_sha256"],record["mutated_sha256"])
            self.assertEqual((PACKAGE/m.relative_path).read_bytes(),original)
            with self.assertRaises(ValueError):apply_mutant(dest,m)

    def test_unreviewed_mutation_rejected(self):
        from dataclasses import replace
        m=replace(CATALOG[0],mutant_id="unreviewed")
        with TemporaryDirectory() as d, self.assertRaises(ValueError):apply_mutant(d,m)

    def test_unresolved_classification(self):
        self.assertEqual(_classification([{"a":"ERROR"}],"a"),"UNRESOLVED")
        self.assertEqual(_classification([{"a":"INCONCLUSIVE"}],"a"),"UNRESOLVED")
        self.assertEqual(_classification([{"a":"PASS"}],"a"),"SURVIVED")
        self.assertEqual(_classification([{"a":"ERROR"},{"a":"FAIL"}],"a"),"KILLED")
        self.assertEqual(_classification([],"a"),"UNRESOLVED")

    def test_mutation_rate_exposes_unresolved(self):
        s=_stats([{"r":"KILLED"},{"r":"SURVIVED"},{"r":"UNRESOLVED"}],"r")
        self.assertEqual(s["conclusive_mutation_score"],0.5)
        self.assertEqual(s["all_scheduled_detection_rate"],0.3333)
        self.assertEqual(s["unresolved"],1)

    def test_source_matrix_real_mutants_and_survivor_probe(self):
        subset=[m for m in CATALOG if m.mutant_id in ("M-06","M-14","M-17")]
        with TemporaryDirectory() as d:
            r=source_benchmark(Path(d)/"source",subset)
            self.assertTrue(r["control_passed"])
            self.assertTrue(r["original_source_unchanged"])
            self.assertEqual(r["executed_mutants"],3)
            self.assertEqual(r["current"]["killed"],2)
            rows={x["mutant_id"]:x for x in r["mutants"]}
            self.assertEqual(rows["M-06"]["legacy_detection"],"SURVIVED")
            self.assertEqual(rows["M-06"]["current_detection"],"KILLED")
            self.assertEqual(rows["M-14"]["current_detection"],"SURVIVED")
            self.assertEqual(rows["M-14"]["integrated_detection"],"KILLED")
            self.assertEqual(r["integrated"]["killed"],3)
            self.assertEqual(rows["M-14"]["probes"]["request-conflict"]["verdict"],"FAIL")
            self.assertTrue(any(x["scenario"]=="CH-EXEC-ROLLBACK" and x["current"]=="FAIL" for x in rows["M-17"]["scenarios"]))

    def test_empty_source_matrix_rejected(self):
        with TemporaryDirectory() as d, self.assertRaises(ValueError):
            source_benchmark(Path(d)/"empty",[])

if __name__=="__main__":unittest.main()
