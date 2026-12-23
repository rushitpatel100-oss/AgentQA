from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from agentqa.mutation.lifecycle import IDS,execute,score
from agentqa.mutation.benchmark import source_benchmark
from agentqa.mutation.catalog import CATALOG
from agentqa.qa.evidence import open_sealed

class LifecycleTests(unittest.TestCase):
    def test_all_controls_and_independent_replay(self):
        for name in IDS:
            with self.subTest(name=name):
                row,envelope=execute(name)
                self.assertEqual(row["verdict"],"PASS")
                self.assertEqual(row,score(envelope["payload"]))
                envelope["payload"]["after"]["approvals"].append({"unexpected":True})
                self.assertEqual(score(envelope["payload"])["verdict"],"FAIL")
    def test_isolated_mutations_detected_with_specific_followups(self):
        roster=[m for m in CATALOG if m.mutant_id in ("M-14","M-15","M-16")]
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"test"
            s=source_benchmark(p,roster)
            self.assertTrue(s["control_passed"])
            self.assertEqual(s["current"]["survived"],3)
            self.assertEqual(s["integrated"]["killed"],3)
            for m,name in zip(roster,IDS):
                r=score(open_sealed(p/(m.mutant_id+"_"+name+".json")))
                self.assertEqual(r["verdict"],"FAIL")
    def test_unknown_case_rejected(self):
        with self.assertRaises(ValueError):execute("arbitrary")
