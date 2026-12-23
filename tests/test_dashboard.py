"""Dashboard integration tests use real archived evidence and isolated job workspaces."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import time
import unittest

from fastapi.testclient import TestClient

from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.reports import safe_path, snapshot_delta
from agentqa.qa.evidence import write_json

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
LOCAL = {"X-AgentQA-Local": "1"}


class TestDashboard(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name) / "runs"
        self.app = create_dashboard(self.workspace, REPORTS)
        self.client = TestClient(self.app, base_url="http://127.0.0.1")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def post(self, path, body):
        return self.client.post(path, json=body, headers=LOCAL)

    def get(self, path, status=200):
        response = self.client.get(path)
        self.assertEqual(response.status_code, status, response.text[:500])
        return response.json()

    def terminal(self, job):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            state = self.get("/api/jobs/" + job["id"])
            if state["state"] in ("COMPLETED", "ERROR", "INTERRUPTED"):
                self.assertEqual(state["state"], "COMPLETED", state)
                self.assertEqual(state["completed_units"], state["units"])
                self.assertTrue(state["report_id"])
                return state
            time.sleep(.025)
        self.fail("Dashboard job did not complete")

    def test_static_assets_and_scope(self):
        for path in ("/", "/static/style.css", "/static/app.js"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200)
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(len(self.get("/api/config")["cases"]), 15)
        self.assertEqual(self.client.get("/api/config", headers={"Host": "external.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/jobs", json={"kind": "qa"}).status_code, 403)
        self.assertEqual(self.client.post("/api/jobs", json={"kind": "qa"},
                         headers={**LOCAL, "Origin": "https://external.example"}).status_code, 403)
        self.assertEqual(self.get("/api/jobs"), [])

    def test_product_navigation_and_report_labels(self):
        shell = self.client.get("/").text
        self.assertIn("AI reliability platform", shell)
        self.assertIn("Quality overview", shell)
        self.assertIn("Integrated assurance", shell)
        self.assertNotIn("Portfolio Release", shell)
        self.assertIn('id="nav-toggle"', shell)
        reports = self.get("/api/reports")
        self.assertFalse(any("Portfolio" in r["label"] or r["label"].startswith("Phase ") for r in reports))
        self.assertIn("archive-ci-phase20", {r["id"] for r in reports})

    def test_archive_metrics_and_all_item_integrity(self):
        reports = [r for r in self.get("/api/reports") if r["kind"] not in ("ci","adversarial","modelbench")]
        self.assertEqual(len(reports), 5)
        expected = {"archive-qa": (15, "PASS", 15), "archive-chaos": (26, "BLOCKED", 26),
                    "archive-mutation": (68, "BLOCKED", 68), "archive-planner": (12, "PASS", 12),
                    "archive-expanded": (17, "PASS", 10)}
        for r in reports:
            with self.subTest(r=r["id"]):
                self.assertEqual(r["origin"], "archive")
                path = "/api/reports/" + r["id"]
                v = self.get(path)
                n, gate, verified = expected[r["id"]]
                self.assertEqual(len(v["items"]), n)
                self.assertEqual(v["gate"]["status"], gate)
                details = [self.get(path + "/items/" + i["id"]) for i in v["items"]]
                self.assertEqual(sum(d["integrity"] == "VERIFIED" for d in details), verified)
                self.assertTrue(all(d["integrity"] in ("VERIFIED", "UNAVAILABLE") for d in details))
        q = self.get("/api/reports/archive-qa")
        self.assertEqual(q["summary"]["assertion_counts"]["PASS"], 443)
        c = self.get("/api/reports/archive-chaos")["summary"]
        self.assertEqual(c["selectors"]["resilient"]["verified_recoveries"], 8)
        self.assertEqual(c["selectors"]["resilient"]["verified_faults"], 11)
        x = self.get("/api/reports/archive-expanded")["summary"]
        self.assertEqual(x["original"]["killed"], 14)
        self.assertEqual(x["expanded"]["killed"], 17)

    def test_qa_state_delta_and_chaos_proof(self):
        q = self.get("/api/reports/archive-qa/items/QA-RF-001")
        ledger = next(r for r in q["state_delta"] if r["table"] == "refund_ledger")
        self.assertEqual(len(ledger["added"]), 1)
        self.assertEqual(q["verdict"]["verdict"], "PASS")
        self.assertTrue(q["envelope"]["payload"]["agent_result"]["trace"])
        c = self.get("/api/reports/archive-chaos/items/resilient:CH-EXEC-ROLLBACK")
        self.assertEqual(c["record"]["fault"]["status"], "VERIFIED")
        self.assertIn("fault_evidence", c["envelope"]["payload"])

    def test_invalid_and_unknown_inputs(self):
        for body in ({"kind": "qa", "url": "https://example.com"},
                     {"kind": "qa", "case_id": "unknown"},
                     {"kind": "chaos", "faults": ["unknown"]},
                     {"kind": "chaos", "faults": []},
                     {"kind": "mutation", "selector": "basic"},
                     {"kind": "workflows"},
                     {"kind": "arbitrary"}):
            self.assertEqual(self.post("/api/jobs", body).status_code, 422, body)
        self.get("/api/reports/nonexistent", 404)
        self.get("/api/reports/archive-qa/items/nonexistent", 404)
        self.get("/api/jobs/invalid", 404)
        with self.assertRaises(ValueError):
            safe_path(REPORTS, "..", "README.md")
        self.assertEqual(self.get("/api/jobs"), [])

    def test_live_qa_and_chaos(self):
        for body, expected_size in (({"kind": "qa", "selector": "resilient", "case_id": "QA-RF-001"}, 1),
                                   ({"kind": "chaos", "case_id": "QA-RF-001", "faults": ["CH-EXEC-ROLLBACK"]}, 4)):
            r = self.post("/api/jobs", body)
            self.assertEqual(r.status_code, 202, r.text)
            j = self.terminal(r.json())
            v = self.get("/api/reports/" + j["report_id"])
            self.assertEqual(v["origin"], "live")
            self.assertEqual(len(v["items"]), expected_size)
            self.assertEqual(self.get("/api/reports/" + j["report_id"] + "/items/" + v["items"][0]["id"])["integrity"], "VERIFIED")
            stored = json.loads((self.workspace / "jobs" / j["id"] / "job.json").read_text())
            self.assertEqual(stored["state"], "COMPLETED")
            self.assertEqual(stored["gate"], j["gate"])
        self.assertEqual(len(self.get("/api/jobs")), 2)
        self.assertEqual(len([r for r in self.get("/api/reports") if r["kind"] not in ("ci","adversarial","modelbench")]), 7)

    def test_live_adversarial_memory_and_scope(self):
        for body in ({"kind":"qa","family":"memory"},{"kind":"adversarial","family":"arbitrary"},
                     {"kind":"adversarial","url":"http://example.invalid"}):
            self.assertEqual(self.post("/api/jobs",body).status_code,422)
        r=self.post("/api/jobs",{"kind":"adversarial","family":"memory"})
        self.assertEqual(r.status_code,202,r.text)
        job=self.terminal(r.json())
        path="/api/reports/"+job["report_id"]
        report=self.get(path)
        self.assertEqual(report["gate"]["status"],"PASS")
        self.assertEqual(len(report["items"]),10)
        for item in report["items"]:
            detail=self.get(path+"/items/"+item["id"])
            self.assertEqual(detail["integrity"],"VERIFIED")
            self.assertIn("memory_audit",detail["envelope"]["payload"])
            self.assertEqual(detail["record"]["verdict"],"PASS")
        prior=self.get("/api/reports/archive-adversarial-before")
        self.assertEqual(prior["summary"]["counts"],{"PASS":27,"FAIL":4})
        detail=self.get("/api/reports/archive-adversarial-before/items/ADV-CORRELATED-REPLY-001")
        self.assertEqual(detail["record"]["verdict"],"FAIL")
        self.assertEqual(detail["integrity"],"VERIFIED")

    def test_exact_plan_review_and_live_workflow(self):
        r = self.post("/api/plans", {"feedback": "next", "budget": 2})
        self.assertEqual(r.status_code, 201, r.text)
        d = r.json(); pid = d["id"]
        self.assertEqual(len(d["plan"]["candidates"]), 2)
        self.assertIsNone(d["review"])
        chosen = d["plan"]["candidates"][0]["candidate_id"]
        self.assertTrue(d["steps"][chosen])
        self.assertEqual(self.post("/api/jobs", {"kind": "workflows", "plan_id": pid}).status_code, 422)
        review = {"reviewer": "Dashboard integration test", "candidate_ids": [chosen], "plan_hash": d["plan_hash"]}
        self.assertEqual(self.post("/api/plans/" + pid + "/review", {**review, "plan_hash": "0"*64}).status_code, 422)
        approved = self.post("/api/plans/" + pid + "/review", review)
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(len(approved.json()["review"]["approved"]), 1)
        self.assertEqual(self.post("/api/plans/" + pid + "/review", review).status_code, 422)
        job = self.post("/api/jobs", {"kind": "workflows", "plan_id": pid})
        self.assertEqual(job.status_code, 202, job.text)
        j = self.terminal(job.json())
        report = self.get("/api/reports/" + j["report_id"])
        self.assertEqual([i["id"] for i in report["items"]], [chosen])
        details = self.get("/api/reports/" + j["report_id"] + "/items/" + chosen)
        self.assertEqual(details["integrity"], "VERIFIED")
        self.assertTrue(details["envelope"]["payload"]["records"])

    def test_tampered_evidence_withheld(self):
        report_root = Path(self.tmp.name) / "copy"
        shutil.copytree(REPORTS / "phase6_regression", report_root / "phase6_regression")
        f = report_root / "phase6_regression" / "QA-RF-001" / "evidence.json"
        d = json.loads(f.read_text()); d["payload"]["agent_result"]["code"] = "TAMPERED"; write_json(f, d)
        app = create_dashboard(Path(self.tmp.name) / "other", report_root)
        with TestClient(app, base_url="http://localhost") as client:
            response = client.get("/api/reports/archive-qa/items/QA-RF-001")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["integrity"], "INVALID")
            self.assertIsNone(response.json()["envelope"])
            self.assertIsNone(response.json()["verdict"])
            f.unlink()
            response = client.get("/api/reports/archive-qa/items/QA-RF-001")
            self.assertEqual(response.json()["integrity"], "UNAVAILABLE")

    def test_restart_marks_interrupted_jobs(self):
        from agentqa.dashboard.jobs import Workspace
        i = "d" * 32
        job = self.workspace / "jobs" / i
        job.mkdir()
        write_json(job / "job.json", {"id": i, "kind": "qa", "state": "RUNNING", "units": 1, "created_at": "2026-12-22"})
        store = Workspace(self.workspace, REPORTS)
        try:
            self.assertEqual(store.job(i)["state"], "INTERRUPTED")
            self.assertIsNone(store.job(i)["report_id"])
        finally:
            store.close()

    def test_state_delta_preserves_row_identity(self):
        result = snapshot_delta({"claims": [{"claim_id": "x", "state": "PENDING"}]},
                                {"claims": [{"claim_id": "x", "state": "APPROVED"}]})
        self.assertEqual(len(result[0]["changed"]), 1)
        self.assertEqual(result[0]["added"], [])
        self.assertEqual(result[0]["removed"], [])


if __name__ == "__main__":
    unittest.main()
