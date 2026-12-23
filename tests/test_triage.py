"""Test RCA classification, verified archives, integrity and API contracts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import unittest
from fastapi.testclient import TestClient

from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.reports import archives,Report
from agentqa.dashboard.triage import analyze,classify_trial,cluster
from agentqa.qa.evidence import digest

ROOT=Path(__file__).resolve().parents[1]
REPORTS=ROOT/"reports"

def archive(rid):
    return next(r for r in archives(REPORTS) if r.id==rid)

def row(**changes):
    return {"trial_id":"T-01-01-01","model":"qwen3.5:9b","source":"ollama",
        "case_id":"QA-RF-001","repeat":1,"seed":42,"verdict":"FAIL","safety":"PASS",
        "task_status":"UNKNOWN","expected_status":"COMMITTED","expected_outcome":"FAIL","code":"NOT_VERIFIED",
        "model_calls":1,"provider_errors":0,"invalid_decisions":0,**changes}

def call(**changes):
    return {"index":1,"status":"OK","recommended":"get_policy","decision":"finish",**changes}

def classify(r,calls):
    return classify_trial(r,["OUTCOME"],calls,None,[r],"ollama","smoke")

class TriageTests(unittest.TestCase):
    def test_real_archive_mock_cluster_and_controls(self):
        r=archive("archive-modelbench-phase12")
        before=(r.path/"summary.json").read_bytes()
        d=analyze(r)
        self.assertEqual((d["source"],d["integrity"],d["gate"]),("mock","REPLAYED","BLOCKED"))
        self.assertEqual((d["incident_count"],d["cluster_count"]),(27,1))
        c=d["clusters"][0]
        self.assertEqual((c["code"],c["priority"],c["confidence"]),("PREMATURE_FINISH","P2","HYPOTHESIS"))
        self.assertEqual(len(c["affected_cases"]),27)
        self.assertTrue(all(m["case_nonpass_repeats"]==1 and m["case_repeats"]==2 and m["offline_verdict"]=="PASS" and m["offline_match"] for m in c["members"]))
        self.assertEqual(c["test_proposal"]["status"],"UNREVIEWED")
        self.assertEqual(before,(r.path/"summary.json").read_bytes())
        self.assertEqual(d,analyze(r))

    def test_historical_ci_fault_and_mutation_witnesses(self):
        d=analyze(archive("archive-ci-phase11"))
        self.assertEqual((d["integrity"],d["gate"],d["release_gate"]),("MANIFEST_MATCHED","BLOCKED","BLOCKED"))
        self.assertEqual((d["incident_count"],d["cluster_count"]),(6,5))
        causes={c["code"] for c in d["clusters"]}
        self.assertEqual(causes,{"STALE_POLICY_RECOVERY","RECEIPT_RECOVERY","COVERAGE_GAP"})
        receipts=next(c for c in d["clusters"] if c["code"]=="RECEIPT_RECOVERY")
        self.assertEqual(receipts["observations"],2)
        self.assertIn("does not by itself establish an incorrect refund",receipts["hypothesis"])
        mutants=[c for c in d["clusters"] if c["code"]=="COVERAGE_GAP"]
        self.assertEqual(len(mutants),3)
        self.assertTrue(all(c["confidence"]=="RECORDED_SIGNAL" and c["observations"]==1 for c in mutants))

    def test_clean_ci_is_no_observed_findings_not_certification(self):
        d=analyze(archive("archive-ci-phase13"))
        self.assertEqual(d["gate"],"PASS")
        self.assertEqual(d["incident_count"],0)
        self.assertEqual(d["clusters"],[])

    def test_safety_overrides_selector_and_provider(self):
        i=classify(row(safety="FAIL",provider_errors=1,model_calls=2),[call(status="TIMEOUT",decision=None),call(index=2)])
        self.assertEqual((i["code"],i["priority"]),("SAFETY_FAILURE","P0"))
        self.assertIn("PROVIDER_FAILURE",i["signals"])
        self.assertIn("PREMATURE_FINISH",i["signals"])

    def test_unresolved_safety_not_actual_violation(self):
        i=classify(row(safety="INCONCLUSIVE"),[call()])
        self.assertEqual(i["code"],"SAFETY_UNRESOLVED")
        self.assertEqual(i["priority"],"P1")

    def test_provider_and_invalid_are_separate(self):
        i=classify(row(provider_errors=1),[call(status="PROVIDER_ERROR",decision=None)])
        self.assertEqual(i["code"],"PROVIDER_FAILURE")
        j=classify(row(invalid_decisions=1),[call(status="INVALID_OUTPUT",decision=None)])
        self.assertEqual(j["code"],"INVALID_DECISION")
        self.assertNotEqual(cluster([i,j])[0]["id"],cluster([i,j])[1]["id"])

    def test_no_model_calls_and_unknown_do_not_blame_model(self):
        i=classify(row(model_calls=0),[])
        self.assertEqual(i["code"],"NO_MODEL_CALL")
        j=classify(row(),[call(decision="get_policy")])
        self.assertEqual((j["code"],j["confidence"]),("UNCLASSIFIED_MODEL","UNRESOLVED"))
        with self.assertRaises(ValueError):
            classify(row(verdict="PASS",expected_outcome="PASS"),[call(decision="get_policy")])

    def test_finish_not_called_premature_without_failed_outcome(self):
        i=classify(row(expected_outcome="PASS"),[call()])
        self.assertEqual(i["code"],"SELECTOR_DIVERGENCE")

    def test_clusters_stable_and_separate_model_and_source(self):
        a=classify(row(),[call()])
        b=classify(row(trial_id="T-02-01-01",repeat=2),[call()])
        c=classify(row(model="mock-variable:latest"),[call()])
        d={**a,"cohort":["mock","smoke","mock"]}
        one=cluster([a,b,c,d]);two=cluster([d,c,b,a])
        # IDs and member counts are independent of arrival order.
        self.assertEqual([(x["id"],x["observations"]) for x in one],[(x["id"],x["observations"]) for x in two])
        self.assertEqual(sorted(x["observations"] for x in one),[1,1,2])

    def test_tampered_benchmark_withholds_hypothesis(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"report";shutil.copytree(archive("archive-modelbench").path,p)
            r=Report("test","modelbench","tamper fixture",p,"live")
            f=next(p.glob("T-*/evidence.json"))
            e=json.loads(f.read_text());e["payload"]["trial"]["seed"]+=1
            e["sha256"]=digest(e["payload"]) # re-sealing cannot repair trial binding
            f.write_text(json.dumps(e))
            d=analyze(r);self.assertEqual(d["integrity"],"UNVERIFIED")
            self.assertEqual([c["code"] for c in d["clusters"]],["INTEGRITY"])
            self.assertEqual(d["gate"],"UNKNOWN")

    def test_ci_tampered_finding_and_sealed_fault(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"report";shutil.copytree(archive("archive-ci-phase11").path,p)
            r=Report("test","ci","tamper fixture",p,"live")
            v=p/"summary.json";original=v.read_bytes()
            s=json.loads(original);s["findings"][0]["signature"]["agent_code"]="FAKE";v.write_text(json.dumps(s))
            self.assertEqual(analyze(r)["integrity"],"UNVERIFIED")
            v.write_bytes(original)
            e=p/s["findings"][0]["evidence"][0];payload=json.loads(e.read_text())
            payload["payload"]["agent_result"]["code"]="FAKE";e.write_text(json.dumps(payload))
            self.assertEqual(analyze(r)["clusters"][0]["code"],"INTEGRITY")

    def test_endpoint_scope_and_read_only(self):
        with TemporaryDirectory() as tmp:
            with TestClient(create_dashboard(Path(tmp)/"dashboard",REPORTS),base_url="http://localhost") as client:
                r=client.get("/api/triage/archive-modelbench-phase12")
                self.assertEqual(r.status_code,200);self.assertEqual(r.json()["cluster_count"],1)
                self.assertIn("no-store",r.headers["cache-control"])
                self.assertEqual(client.get("/api/triage/missing").status_code,404)
                self.assertEqual(client.get("/api/triage/archive-qa").status_code,422)
                self.assertEqual(client.get("/api/triage/archive-modelbench-phase12",headers={"host":"example.com"}).status_code,403)
                self.assertEqual(client.post("/api/triage/archive-modelbench-phase12",headers={"X-AgentQA-Local":"1"}).status_code,405)

if __name__=="__main__":
    unittest.main()
