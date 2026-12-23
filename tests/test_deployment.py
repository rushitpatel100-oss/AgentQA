"""Deployment configuration, read-only staging APIs and fail-closed preconditions."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from agentqa import __version__
from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.jobs import Workspace,atomic
from agentqa.qa.evidence import seal
from agentqa.release.inventory import ROOT,file_hash
from agentqa.release.store import ReleaseStore
from agentqa.deployment.store import DeploymentStore,RehearseRequest
from agentqa.deployment.runtime import config_for,validate_config,readiness,attach_health,environment_facts
from agentqa.deployment.runner import run_rehearsal,verify_export,CHECK_ROSTER

CID="RC-"+"c"*20
RID="DR-"+"1"*32
CANDIDATE={"candidate_id":CID,"version":__version__,"source_hash":"a"*64}
EXPECTED=config_for(RID,"green",CANDIDATE)
class DeploymentTests(unittest.TestCase):
    def test_valid_config_and_false_readiness(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"config.json"
            atomic(p,EXPECTED)
            self.assertEqual(readiness(p,EXPECTED)[:2],(200,"READY"))
            atomic(p,{**EXPECTED,"accept_traffic":False})
            self.assertEqual(readiness(p,EXPECTED)[:2],(503,"NOT_READY"))

    def test_configuration_missing_malformed_wrong_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"config.json"
            self.assertEqual(readiness(p,EXPECTED)[0],503)
            for v in ({**EXPECTED,"accept_traffic":"true"},{**EXPECTED,"version":"wrong"},{**EXPECTED,"slot":"blue"},
                      {**EXPECTED,"run_id":"wrong"},{**EXPECTED,"candidate_id":"wrong"},{**EXPECTED,"extra":1}):
                atomic(p,v)
                self.assertEqual(readiness(p,EXPECTED)[0],503)
            p.write_text("not JSON")
            self.assertEqual(readiness(p,EXPECTED)[0],503)

    def test_pinned_environment(self):
        facts=environment_facts()
        self.assertEqual(set(facts["direct_dependencies"]),{"fastapi","pydantic","httpx","uvicorn","jsonschema"})
        with patch("agentqa.deployment.runtime.metadata.version",return_value="0.0.0"):
            with self.assertRaisesRegex(ValueError,"Pinned dependency mismatch"):environment_facts()

    def test_stage_read_only_and_health_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=root/"staging.json";atomic(config,EXPECTED)
            app=attach_health(create_dashboard(root/"workspace",ROOT/"reports"),config,EXPECTED,CANDIDATE["source_hash"])
            with TestClient(app,base_url="http://localhost") as c:
                self.assertEqual(c.get("/health/live").json()["status"],"LIVE")
                self.assertEqual(c.get("/health/ready").status_code,200)
                self.assertEqual(c.post("/api/jobs",json={"kind":"qa"},headers={"X-AgentQA-Local":"1"}).status_code,403)
                self.assertEqual(c.post("/api/releases",json={"report_id":"archive-ci-phase17"},headers={"X-AgentQA-Local":"1"}).status_code,403)
                self.assertEqual(c.get("/api/jobs").json(),[])
                self.assertEqual(c.get("/health/ready",headers={"Host":"example.invalid"}).status_code,403)
                atomic(config,{**EXPECTED,"accept_traffic":False})
                self.assertEqual(c.get("/health/live").status_code,200)
                self.assertEqual(c.get("/health/ready").status_code,503)
                self.assertEqual(c.get("/health/ready").json()["candidate_id"],CID)

    def test_modified_archive_rejected_before_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"invalid.zip";p.write_bytes(b"not an approved archive")
            with self.assertRaisesRegex(ValueError,"digest mismatch"):verify_export(p,CANDIDATE,{},"0"*64)
            with patch("agentqa.deployment.runner.Slot") as slot:
                r=run_rehearsal(p,CANDIDATE,{},"0"*64,RID)
                slot.assert_not_called()
                self.assertEqual(r["gate"],"BLOCKED")
                self.assertEqual(r["runtimes_remaining"],0)
                self.assertLess(r["passed_checks"],r["scheduled_checks"])

    def test_rehearsal_requires_local_approval_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=Workspace(Path(tmp)/"workspace",ROOT/"reports")
            try:
                releases=ReleaseStore(w);deployment=DeploymentStore(w,releases)
                req=RehearseRequest(candidate_id=CID,approval_hash="0"*64,approved_zip_sha256="0"*64)
                for d in ({"status":"CANDIDATE_READY"},{"status":"APPROVED"},{"status":"EXPORTED_LOCAL","approval_hash":"1"*64}):
                    with patch.object(releases,"detail",return_value=d),patch("agentqa.deployment.store.run_rehearsal") as run:
                        with self.assertRaises(ValueError):deployment.run(req)
                        run.assert_not_called()
                self.assertEqual(deployment.list(),[])
            finally:w.close()

    def test_rehearsal_http_boundary_and_no_arbitrary_paths(self):
        with tempfile.TemporaryDirectory() as tmp,TestClient(create_dashboard(tmp,ROOT/"reports"),base_url="http://localhost") as c:
            body={"candidate_id":CID,"approval_hash":"0"*64,"approved_zip_sha256":"0"*64}
            self.assertEqual(c.get("/api/deployments").json(),[])
            self.assertEqual(c.post("/api/deployments",json=body).status_code,403)
            h={"X-AgentQA-Local":"1"}
            self.assertEqual(c.post("/api/deployments",json={**body,"archive_path":"/tmp/x"},headers=h).status_code,422)
            self.assertEqual(c.post("/api/deployments",json=body,headers=h).status_code,404)
            self.assertEqual(c.get("/api/deployments/"+RID).status_code,404)

    def test_sealed_rehearsal_history_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=Workspace(tmp,ROOT/"reports")
            try:
                s=DeploymentStore(w,ReleaseStore(w))
                atomic(s.path(RID),seal({"run_id":RID,"gate":"BLOCKED","started_at":"test"}))
                self.assertEqual(s.detail(RID)["gate"],"BLOCKED")
                doc=json.loads(s.path(RID).read_text());doc["payload"]["gate"]="PASS";atomic(s.path(RID),doc)
                with self.assertRaises(ValueError):s.detail(RID)
                self.assertEqual(s.list(),[])
            finally:w.close()

    def test_rehearsal_roster(self):
        self.assertEqual(len(CHECK_ROSTER),29)
        self.assertEqual(len(set(CHECK_ROSTER)),len(CHECK_ROSTER))
        self.assertIn("green_fault_detected",CHECK_ROSTER)
        self.assertIn("rollback_target_ready",CHECK_ROSTER)
        self.assertEqual(CHECK_ROSTER[-1],"runtime_cleanup")
