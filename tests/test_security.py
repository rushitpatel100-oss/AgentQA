"""Defensive local request boundaries, credential scanning and archive validation."""
import io,json,tempfile,unittest,copy
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.jobs import Workspace
from agentqa.release.inventory import ROOT,inventory
from agentqa.release.manager import safe_member
from agentqa.release.store import ReleaseStore
from agentqa.deployment.store import RehearseRequest
from agentqa.security.boundary import HEADERS
from agentqa.security.scan import scan_bytes,scan_stream,require_clean,restricted_path,CHUNK
from agentqa.security.runner import canaries,archive_fixture,run_security
from agentqa.security.checks import expected_checks,score,verify_record,policy_hash
from agentqa.security.store import SecurityStore
CID="RC-"+"b"*20;RID="SR-"+"1"*32;SHA="0"*64

class SecurityTests(unittest.TestCase):
    def test_reviewed_secret_signatures_and_benign_text(self):
        expected=expected_checks(CID,SHA)
        for k,b in canaries().items():
            self.assertEqual(scan_bytes(b),expected[k])
            with self.assertRaises(ValueError) as ctx:require_clean("example.txt",b)
            self.assertNotIn(b.decode(),str(ctx.exception))
        self.assertEqual(scan_bytes(b"synthetic explanatory text and short placeholder"),[])

    def test_stream_boundary_and_checksum_callback(self):
        b=canaries()["api_key_canary"];raw=b" "*(CHUNK-4)+b+b"\n"
        blocks=[]
        self.assertEqual(scan_stream(io.BytesIO(raw),blocks.append),["API_KEY"])
        self.assertEqual(b"".join(blocks),raw)

    def test_restricted_release_paths(self):
        for n in ("a/.env","a/.ENV.production","a/id_rsa","a/secret.pem","a/credentials.json","x/y.sqlite3"):
            self.assertTrue(restricted_path(n));self.assertFalse(safe_member(n))
        self.assertTrue(safe_member("agentqa/data/qa_cases.json"))
        self.assertFalse(restricted_path(".github/workflows/continuous-qa.yml"))
        for n in ("C:/fixture","a/../fixture","a\x00b","a\\b"):self.assertFalse(safe_member(n))

    def test_inventory_rejects_sensitive_paths_before_packaging(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/".env").write_text("synthetic")
            with self.assertRaisesRegex(ValueError,"Restricted release member path"):inventory(p,[".env"])
            (p/"Fixture.txt").write_text("one")
            (p/"fixture.txt").write_text("two")
            # On case-insensitive filesystems the same canonical collision is rejected.
            with self.assertRaisesRegex(ValueError,"collision"):inventory(p,["Fixture.txt","fixture.txt"])

    def test_zip_structural_negative_fixtures(self):
        with tempfile.TemporaryDirectory() as tmp:
            for k in ("unsafe","collision","linked"):self.assertTrue(archive_fixture(Path(tmp)/(k+".zip"),k))

    def test_controller_hardening_headers_and_host(self):
        with tempfile.TemporaryDirectory() as tmp,TestClient(create_dashboard(tmp,ROOT/"reports"),base_url="http://localhost") as c:
            for headers,code in (({},200),({"Host":"example.invalid"},403),({"Host":"localhost:99999"},403),({"Host":"localhost:0"},403)):
                r=c.get("/api/config",headers=headers)
                self.assertEqual(r.status_code,code)
                for k,v in HEADERS.items():self.assertEqual(r.headers[k],v)

    def test_mutation_cross_site_and_same_site_denied(self):
        with tempfile.TemporaryDirectory() as tmp,TestClient(create_dashboard(tmp,ROOT/"reports"),base_url="http://localhost") as c:
            h={"X-AgentQA-Local":"1"};body={"kind":"invalid"}
            for extra in ({"Origin":"http://example.invalid"},{"Sec-Fetch-Site":"cross-site"},{"Sec-Fetch-Site":"same-site"}):
                self.assertEqual(c.post("/api/jobs",json=body,headers={**h,**extra}).status_code,403)
            self.assertEqual(c.post("/api/jobs",content="fixture",headers={**h,"Content-Type":"text/plain"}).status_code,415)
            self.assertEqual(c.post("/api/jobs",json=body,headers={**h,"Origin":"http://localhost","Sec-Fetch-Site":"same-origin"}).status_code,422)
            canary=canaries()["api_key_canary"]
            r=c.post("/api/jobs",json={"kind":"invalid","extra":canary.decode()},headers=h)
            self.assertEqual(r.json(),{"detail":"Request schema validation failed"})
            self.assertNotIn(canary,r.content)
            self.assertEqual(c.get("/api/jobs").json(),[])

    def test_security_roster_replay_and_tamper(self):
        d={"format":"agentqa-security-v1","candidate_id":CID,"approved_zip_sha256":SHA,"policy_hash":policy_hash(),
           "checks":[{"id":k,"observed":v} for k,v in expected_checks(CID,SHA).items()],"error":None}
        d["result"]=score(d);self.assertEqual(d["result"]["status"],"PASS");self.assertEqual(d["result"]["scheduled_checks"],36)
        self.assertEqual(verify_record(d),d)
        tamper=copy.deepcopy(d);tamper["checks"][0]["observed"]={}
        with self.assertRaises(ValueError):verify_record(tamper)
        tamper=copy.deepcopy(d);tamper["checks"].pop()
        self.assertEqual(score(tamper)["status"],"BLOCKED")

    def test_no_runtime_on_invalid_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bad.zip";p.write_bytes(b"synthetic")
            with patch("agentqa.security.runner.Slot") as slot:
                d=run_security(p,{"candidate_id":CID,"version":"test"}, {},SHA,RID)
                slot.assert_not_called();self.assertEqual(d["result"]["status"],"BLOCKED")
                self.assertEqual(d["error"],"ValueError")

    def test_approved_export_required_and_no_arbitrary_target(self):
        req={"candidate_id":CID,"approval_hash":SHA,"approved_zip_sha256":SHA}
        with tempfile.TemporaryDirectory() as tmp,TestClient(create_dashboard(tmp,ROOT/"reports"),base_url="http://localhost") as c:
            h={"X-AgentQA-Local":"1"}
            self.assertEqual(c.get("/api/security").json(),[])
            self.assertEqual(c.post("/api/security",json=req).status_code,403)
            self.assertEqual(c.post("/api/security",json={**req,"target":"example.invalid"},headers=h).status_code,422)
            self.assertEqual(c.post("/api/security",json=req,headers=h).status_code,404)
        with tempfile.TemporaryDirectory() as tmp:
            w=Workspace(tmp,ROOT/"reports")
            try:
                r=ReleaseStore(w);s=SecurityStore(w,r)
                with patch.object(r,"detail",return_value={"status":"APPROVED"}),patch("agentqa.security.store.run_security") as run:
                    with self.assertRaises(ValueError):s.run(RehearseRequest(**req))
                    run.assert_not_called()
            finally:w.close()
