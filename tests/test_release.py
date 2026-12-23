"""Release integrity, strict gate and state-transition regression tests."""
import copy,json,shutil,tempfile,unittest
from pathlib import Path
from zipfile import ZipFile
from fastapi.testclient import TestClient
from agentqa import __version__
from agentqa.continuous.pipeline import source_digest
from agentqa.continuous.policy import read_policy
from agentqa.dashboard.app import create_dashboard
from agentqa.qa.evidence import digest,write_json
from agentqa.release.inventory import ROOT,release_inputs,seal_report,evidence_files,file_hash
from agentqa.release.manager import verified_report,validate_summary,validate_logs,candidate_for,build_bundle,verify_bundle,safe_member

class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Test-only fixture: Phase 15 data rebound to current inventory to test
        # integrity invariants, NOT an actual Phase 16 test execution or release.
        cls.tmp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.tmp.cleanup)
        cls.report=Path(cls.tmp.name)/"fixture";shutil.copytree(ROOT/"reports/phase15_ci_full",cls.report)
        cls.s=json.loads((cls.report/"summary.json").read_text())
        m=cls.s["manifest"];m.update(ci_version="1.2",agentqa_version=__version__)
        m["source_hash"],m["source_files"]=source_digest()
        cls.inputs=release_inputs();m["release_input_hash"]=digest(cls.inputs)
        write_json(cls.report/"manifest.json",m);write_json(cls.report/"summary.json",cls.s)
        write_json(cls.report/"release-inputs.json",{"files":cls.inputs,"sha256":m["release_input_hash"]})
        seal_report(cls.report,m)

    def read(self,n):return json.loads((self.report/n).read_text())

    def test_old_report_not_eligible(self):
        with self.assertRaisesRegex(ValueError,"no Phase 16 integrity seal"):
            verified_report(ROOT/"reports/phase15_ci_full")

    def test_complete_test_fixture_binding(self):
        v=verified_report(self.report);c=candidate_for(v)
        self.assertEqual(c["input_hash"],digest(self.inputs));self.assertEqual(c["gate"],"PASS")
        self.assertEqual(c["candidate_id"],candidate_for(v)["candidate_id"])
        self.assertEqual(c["evidence_count"],len(evidence_files(self.report))+1)

    def test_tampered_or_extra_evidence(self):
        p=self.report/"report.md";raw=p.read_bytes()
        try:
            p.write_bytes(raw+b"\nchanged")
            with self.assertRaisesRegex(ValueError,"Evidence files"):verified_report(self.report)
        finally:p.write_bytes(raw)
        extra=self.report/"extra.txt"
        try:
            extra.write_text("extra")
            with self.assertRaisesRegex(ValueError,"Evidence files"):verified_report(self.report)
        finally:extra.unlink()

    def test_gate_requires_full_strict_profile_all_stages_and_metrics(self):
        for edit in (lambda x:x.update(enforce="change"),lambda x:x.update(profile="quick"),
                     lambda x:x["stages"].pop(),lambda x:x["stages"][2]["metrics"].update(verified_pass=0),
                     lambda x:x["stages"][1]["metrics"].update(executed_tests=0),
                     lambda x:x["stages"][4].update(status="BLOCKED"),
                     lambda x:x["gate"].update(status="BLOCKED")):
            with self.subTest(edit=edit):
                s=copy.deepcopy(self.s);edit(s)
                with self.assertRaises(ValueError):validate_summary(s,self.s["manifest"],read_policy(),self.read)

    def test_unit_log_count_and_verdict(self):
        with self.assertRaises(ValueError):validate_logs("Ran 2 tests in 1s\nFAILED",{"unit":{"executed_tests":2}})
        with self.assertRaises(ValueError):validate_logs("Ran 2 tests in 1s\nOK",{"unit":{"executed_tests":3}})

    def test_inventory_fixtures_and_path_validation(self):
        self.assertIn("reports/phase15_ci_full/summary.json",self.inputs)
        self.assertIn("README.md",self.inputs)
        self.assertFalse(any(n.startswith("reports/phase20_ci_full/") or "__pycache__" in n for n in self.inputs))
        for n in ("../x","/abs","a/../b","a\\b","a//b",""):self.assertFalse(safe_member(n))
        self.assertTrue(safe_member("agentqa/release/manager.py"))

    def test_unsafe_zip_rejected(self):
        p=Path(self.tmp.name)/"unsafe.zip"
        with ZipFile(p,"w") as z:z.writestr("../bad","bad")
        with self.assertRaises(ValueError):verify_bundle(p)

    def test_review_endpoints_fail_closed_and_old_report_blocked(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_dashboard(tmp,ROOT/"reports"),base_url="http://localhost") as c:
            self.assertEqual(c.get("/api/releases").json(),[])
            self.assertEqual(c.get("/api/releases/assess/archive-ci-phase15").json()["status"],"BLOCKED")
            payload={"report_id":"archive-ci-phase15"}
            self.assertEqual(c.post("/api/releases",json=payload).status_code,403)
            h={"X-AgentQA-Local":"1"}
            self.assertEqual(c.post("/api/releases",json=payload,headers=h).status_code,422)
            cid="RC-"+"0"*20
            self.assertEqual(c.post("/api/releases/"+cid+"/export",json={"approval_hash":"0"*64},headers=h).status_code,404)
            self.assertEqual(c.get("/api/releases/"+cid+"/download/approved").status_code,404)
            self.assertEqual(c.get("/api/releases").json(),[])
