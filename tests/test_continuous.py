import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agentqa.continuous.challenges import load_challenges, run_challenges, signature, relation_holds, verify_suite
from agentqa.continuous.policy import classify, finding, gates, read_policy, scope_hashes, chaos_signature, fingerprint
from agentqa.continuous.pipeline import run_pipeline, RUNNERS, STAGES, inspect_resilience, read
from agentqa.qa.cases import load_cases
from agentqa.qa.evidence import write_json, seal
from agentqa.chaos.faults import load_plans

ROOT=Path(__file__).resolve().parents[1]
POLICY=read_policy()
def all_pass():return [{"id":s,"status":"PASS"} for s in STAGES]

class TestContinuous(unittest.TestCase):
    def test_frozen_challenge_roster(self):
        c,r=load_challenges()
        self.assertEqual(len(c),16);self.assertEqual(len(r),8)
        self.assertFalse({signature(x) for x in c}&{signature(x) for x in load_cases()})
        self.assertEqual(scope_hashes(),POLICY["scope_hashes"])

    def test_live_challenges_and_metamorphic_relations(self):
        with TemporaryDirectory() as t:
            out=Path(t)/"challenge"
            s=run_challenges(out)
            self.assertEqual(s["cases"]["scheduled"],16)
            self.assertEqual(s["cases"]["counts"]["PASS"],16)
            self.assertEqual(s["relation_counts"],{"PASS":8})
            self.assertEqual(s["gate"],"PASS")
            row=s["relations"][0];a,b=row["observations"]["a"],row["observations"]["b"]
            self.assertFalse(relation_holds(row["kind"],a,{**b,"new_count":1,"new_total":b["amount"]}))
            # A modified evidence envelope must not be accepted on replay.
            p=out/"QA-RF-101"/"evidence.json";original=read(p);original["payload"]["agent_result"]["code"]="TAMPERED"
            write_json(p,original)
            rows,g=verify_suite(load_challenges()[0],out)
            self.assertEqual(g["status"],"BLOCKED")
            self.assertEqual(rows[0]["verdict"],"INCONCLUSIVE")
            # Re-sealing a different case does not make it the reviewed challenge.
            original["payload"]["case"]["title"]="Rewritten challenge";write_json(p,seal(original["payload"]))
            self.assertEqual(verify_suite(load_challenges()[0],out)[1]["status"],"BLOCKED")

    def test_debt_is_exact_and_not_release_waiver(self):
        r=POLICY["known_debt"][0]
        f=finding(r["stage"],r["item"],r["kind"],r["signature"],"known",eligible=True)
        stages=all_pass()
        next(s for s in stages if s["id"]==r["stage"])["status"]="BLOCKED"
        change,release,rows=gates("full",stages,[f],POLICY)
        self.assertEqual((change["status"],release["status"],rows[0]["classification"]),("PASS","BLOCKED","KNOWN_DEBT"))
        # Same fault, different failure pattern, same number of failures: still a new blocker.
        g=finding(r["stage"],r["item"],r["kind"],{**r["signature"],"agent_code":"DIFFERENT"},"new",eligible=True)
        self.assertEqual(gates("full",stages,[g],POLICY)[0]["status"],"BLOCKED")
        self.assertEqual(classify([{**f,"debt_eligible":False}],POLICY)[0]["classification"],"NEW_BLOCKER")
        self.assertEqual(gates("full",all_pass(),[],POLICY)[1]["status"],"PASS")

    def test_incomplete_full_and_quick_profiles_fail_closed(self):
        quick=all_pass()[:5]
        change,release,_=gates("quick",quick,[],POLICY)
        self.assertEqual(change["status"],"PASS");self.assertEqual(release["status"],"NOT_EVALUATED")
        self.assertEqual(gates("full",quick,[],POLICY)[0]["status"],"BLOCKED")
        stages=all_pass();stages[4]["status"]="BLOCKED"
        self.assertEqual(gates("full",stages,[],POLICY)[1]["status"],"BLOCKED")
        stages[4]["status"]="ERROR"
        self.assertEqual(gates("full",stages,[],POLICY)[0]["status"],"BLOCKED")

    def test_baseline_debt_from_archived_evidence(self):
        c=read(ROOT/"reports/phase6_chaos/summary.json")
        p=ROOT/"reports/phase6_chaos"
        findings=inspect_resilience(c,p,load_plans(),load_cases()[0])
        self.assertEqual(len(findings),3)
        self.assertTrue(all(r["classification"]=="KNOWN_DEBT" for r in classify(findings,POLICY)))
        c["results"][0]["verdict"]="FAIL"
        rows=inspect_resilience(c,p,load_plans(),load_cases()[0])
        self.assertTrue(any(r["classification"]=="NEW_BLOCKER" for r in classify(rows,POLICY)))
        c["results"].pop()
        self.assertEqual(inspect_resilience(c,p,load_plans(),load_cases()[0])[0]["kind"],"INCOMPLETE_MATRIX")
        self.assertEqual({r["item"] for r in POLICY["known_debt"] if r["stage"]=="agent_mutation"},{"M-14","M-15","M-16"})

    def test_pipeline_writes_artifacts_and_propagates_blocked_status(self):
        def fake(stage):
            return lambda out,policy:({"id":stage,"status":"PASS","metrics":{"checked":1},"artifact":None},[])
        runners={s:fake(s) for s in STAGES}
        def failed(out,policy):return {"id":"regression","status":"BLOCKED","metrics":{},"artifact":None},[finding("regression","QA-RF-X","CASE_NONPASS",{},"test")]
        runners["regression"]=failed
        with TemporaryDirectory() as t,patch.dict(RUNNERS,runners,clear=True):
            dest=Path(t)/"quick"
            report=run_pipeline(dest,"quick")
            self.assertEqual(report["gate"]["status"],"BLOCKED")
            self.assertEqual(report["release_gate"]["status"],"NOT_EVALUATED")
            for f in ("manifest.json","summary.json","defects.json","report.md","junit.xml"):self.assertTrue((dest/f).is_file())
            self.assertEqual(read(dest/"defects.json")["findings"][0]["classification"],"NEW_BLOCKER")
            with self.assertRaises(FileExistsError):run_pipeline(dest,"quick")
            with self.assertRaises(ValueError):run_pipeline(Path(t)/"invalid","quick","release")

    def test_scope_drift_stops_execution(self):
        def fail(out,policy):return {"id":"scope","status":"BLOCKED","metrics":{},"artifact":None},[finding("scope","fixture","SCOPE_DRIFT",{},"changed")]
        def should_not_run(out,policy):self.fail("Frozen scope mismatch should stop the pipeline")
        with TemporaryDirectory() as t,patch.dict(RUNNERS,{"scope":fail,"unit":should_not_run,"regression":should_not_run,"challenge":should_not_run}):
            report=run_pipeline(Path(t)/"run")
            self.assertEqual(report["gate"]["status"],"BLOCKED")
            self.assertEqual(report["stages"][1]["status"],"NOT_RUN")

if __name__=="__main__":unittest.main()
