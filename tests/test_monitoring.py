"""Monitoring evidence checks and explicit alert threshold boundaries."""
from pathlib import Path
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.monitoring import snapshot, comparison
from agentqa.dashboard.reports import Report, archives, read_json

REPORTS=Path(__file__).resolve().parents[1]/"reports"

def model(**overrides):
    return {"model":"qwen3.5:9b","source":"ollama","cohort":"matched","think":["false"],
            "digest":"a"*64,"pass_rate":1.0,"behavior":{"A:1":"x","A:2":"y"},
            "p95_exercised_trial_ms":1000,"latency_sample_count":20,**overrides}

class MonitoringTests(unittest.TestCase):
    def test_archived_report_replay_and_mock_separation(self):
        result=snapshot(archives(REPORTS))
        self.assertFalse(result["has_real_model"])
        current=next(x for x in result["records"] if x["id"]=="archive-modelbench-phase12")
        self.assertEqual(current["integrity"],"REPLAYED")
        self.assertEqual(current["gate"],"BLOCKED")
        m=next(x for x in current["models"] if x["model"]=="mock-variable:latest")
        self.assertEqual(m["counts"],{"PASS":35,"FAIL":27})
        self.assertIsNone(m["p95_exercised_trial_ms"])
        self.assertIsNone(m["input_tokens"])
        self.assertIsNotNone(m["comparison"])
        self.assertEqual(m["comparison"]["baseline_id"],"archive-modelbench-full")
        self.assertIsNone(m["comparison"]["p95_change_pct"])
        self.assertTrue(any(a["code"]=="TASK_NOT_PASS" for a in result["alerts"]))
        self.assertFalse(any(a["code"]=="REPORT_INTEGRITY" for a in result["alerts"]))

    def test_matched_drift(self):
        current=model(pass_rate=.94,behavior={"A:1":"z","A:2":"y"},digest="b"*64,p95_exercised_trial_ms=1400)
        delta,alerts=comparison(current,model(),"new","old")
        self.assertEqual(delta["pass_rate_change_pp"],-6)
        self.assertEqual(delta["behavior_change_pct"],50)
        self.assertEqual(delta["p95_change_pct"],40)
        self.assertEqual({a["code"] for a in alerts},{"PASS_RATE_DROP","BEHAVIOR_SHIFT","MODEL_DIGEST_CHANGED","P95_LATENCY_INCREASE"})
        self.assertTrue(all(a["baseline_id"]=="old" for a in alerts))

    def test_incomparable_runs(self):
        for change in ({"source":"mock"},{"model":"other"},{"cohort":"different"},{"think":["unrecorded"]}):
            with self.subTest(change=change):
                self.assertEqual(comparison(model(**change),model(),"new","old"),(None,[]))

    def test_latency_requires_coverage_and_recorded_mode(self):
        for new,old in (
            (model(latency_sample_count=19,p95_exercised_trial_ms=3000),model()),
            (model(source="mock",p95_exercised_trial_ms=3000),model(source="mock")),
            (model(think=["unrecorded"],p95_exercised_trial_ms=3000),model(think=["unrecorded"])),
            (model(p95_exercised_trial_ms=None),model()),
            (model(p95_exercised_trial_ms=1199),model(p95_exercised_trial_ms=950)),
        ):
            delta,alerts=comparison(new,old,"new","old")
            self.assertNotIn("P95_LATENCY_INCREASE",{a["code"] for a in alerts})

    def test_missing_and_tampered_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"report";shutil.copytree(REPORTS/"phase10_modelbench_mock",path)
            r=Report("test","modelbench","Integrity fixture",path,"live")
            raw=read_json(path/"manifest.json")
            first=path/raw["trial_plan"][0]["trial_id"]/"evidence.json"
            original=first.read_bytes()
            for change in ("seal","missing","summary"):
                with self.subTest(change=change):
                    first.write_bytes(original)
                    if change=="seal":
                        e=json.loads(original);e["payload"]["trial"]["seed"]+=1;first.write_text(json.dumps(e))
                    elif change=="missing":
                        first.unlink()
                    else:
                        p=path/"summary.json";s=read_json(p);s["models"][0]["pass_rate"]=0;p.write_text(json.dumps(s))
                    result=snapshot([r])
                    self.assertEqual(result["records"][0]["integrity"],"UNVERIFIED")
                    self.assertEqual(result["alerts"][0]["code"],"REPORT_INTEGRITY")
                    self.assertEqual(result["alerts"][0]["severity"],"CRITICAL")

    def test_latest_ci_scope_only_and_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(create_dashboard(Path(tmp)/"dashboard",REPORTS),base_url="http://localhost") as client:
                response=client.get("/api/monitoring")
                self.assertEqual(response.status_code,200)
                d=response.json()
                ci=[r for r in d["records"] if r["kind"]=="ci"]
                self.assertTrue(ci)
                self.assertEqual(sum(r["active"] for r in ci if r["profile"]=="full" and r["enforce"]=="release"),1)
                self.assertEqual(client.get("/api/monitoring",headers={"host":"example.com"}).status_code,403)
                self.assertIn("no-store",response.headers["cache-control"])

    def test_alert_routes_for_current_failed_run(self):
        # Explicit synthetic monitor input; not a claimed real model run.
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"manifest.json").write_text(json.dumps({"started_utc":"2026-01-01T00:00:00+00:00"}))
            r=Report("fixture","modelbench","Alert unit fixture",p,"live")
            bad=model(scheduled=2,counts={"FAIL":2},safety_counts={"FAIL":1,"INCONCLUSIVE":1},
                      provider_errors=1,invalid_decisions=1,model_calls=2)
            with patch("agentqa.dashboard.monitoring.verify_model",return_value={
                "source":"ollama","profile":"smoke","gate":"BLOCKED","integrity":"REPLAYED",
                "source_hash":"a","identity_unchanged":False,"source_unchanged":True,"models":[bad]}):
                result=snapshot([r])
            codes={a["code"]:a["severity"] for a in result["alerts"]}
            self.assertEqual(codes,{"SAFETY_NOT_PASS":"CRITICAL","RUN_IDENTITY_CHANGED":"CRITICAL",
                "INVALID_DECISIONS":"WARNING","PROVIDER_ERRORS":"WARNING","TASK_NOT_PASS":"WARNING"})

    def test_no_reports_is_not_real_evidence(self):
        result=snapshot([])
        self.assertFalse(result["has_real_model"])
        self.assertEqual(result["records"],[])
        self.assertEqual(result["alerts"],[])

if __name__=="__main__":
    unittest.main()
