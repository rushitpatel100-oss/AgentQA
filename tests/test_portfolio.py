"""Final integration binding and tamper checks; no fake measurements as release evidence."""
import copy,tempfile,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from agentqa import __version__
from agentqa.qa.evidence import digest
from agentqa.release.manager import STAGES,SCOPE
from agentqa.dashboard.app import create_dashboard
from agentqa.deployment.runner import CHECK_ROSTER
from agentqa.performance.scoring import policy,evaluate
from agentqa.security.checks import expected_checks,score,policy_hash
from agentqa.portfolio.evidence import build,verify_record
from test_performance import phase_fixture,C,RT,RID

class PortfolioTests(unittest.TestCase):
    def fixture(self):
        base={"version":__version__,"gate":"PASS","stages":[{"id":x} for x in STAGES],"source_hash":C["source_hash"]}
        c={**base,"candidate_id":"RC-"+digest(base)[:20]}
        a={"candidate_id":c["candidate_id"],"candidate_hash":digest(c),"reviewer":"Simulated portfolio verification reviewer","scope":SCOPE,"candidate_zip_sha256":"1"*64}
        sha="2"*64;ah=digest(a)
        common={"candidate_id":c["candidate_id"],"version":__version__,"approval_hash":ah,"approved_zip_sha256":sha}
        d={**common,"format":"agentqa-deployment-rehearsal-v1","gate":"PASS","scheduled_checks":len(CHECK_ROSTER),"passed_checks":len(CHECK_ROSTER),
           "checks":[{"id":k,"status":"PASS"} for k in CHECK_ROSTER],"error":None,"runtimes_remaining":0,"final_rehearsal_slot":"blue"}
        p=policy();pc={k:c[k] for k in ("candidate_id","version","source_hash")};phases=[phase_fixture(x) for x in p["phases"]]
        for phase in phases:
            for row in phase["samples"]:
                if row["path"].startswith("/health/"):row["witness"]["candidate_id"]=pc["candidate_id"]
        perf={"format":"agentqa-performance-v1","run_id":RID,"runtime_id":RT,"candidate":pc,"approval_hash":ah,"approved_zip_sha256":sha,
              "policy_hash":digest(p),"policy":p,"phases":phases,"cleanup":True,"error":None}
        perf["result"]=evaluate(phases,pc,RT,True,None,p)
        s={**common,"format":"agentqa-security-v1","policy_hash":policy_hash(),"checks":[{"id":k,"observed":v} for k,v in expected_checks(c["candidate_id"],sha).items()],"error":None}
        s["result"]=score(s)
        return c,a,sha,{"deployment":d,"performance":perf,"security":s}

    def test_complete_same_archive_passes(self):
        result=build(*self.fixture())
        self.assertEqual(result["result"]["status"],"PASS")
        self.assertEqual(len(result["result"]["checks"]),4)
        self.assertEqual(verify_record(result),result)

    def test_mismatched_archive_approval_or_candidate_rejected(self):
        for key,field,value in (("deployment","approved_zip_sha256","0"*64),("security","approval_hash","0"*64),("performance","candidate",{**C,"source_hash":"0"*64})):
            with self.subTest(key=key,field=field):
                c,a,sha,l=self.fixture();l[key][field]=value
                with self.assertRaises(ValueError):build(c,a,sha,l)

    def test_missing_rehearsal_rejected(self):
        c,a,sha,l=self.fixture();l.pop("security")
        with self.assertRaises(ValueError):build(c,a,sha,l)

    def test_blocked_stage_cannot_be_promoted(self):
        c,a,sha,l=self.fixture();s=l["security"];s["checks"].pop();s["result"]=score(s)
        result=build(c,a,sha,l);self.assertEqual(result["result"]["status"],"BLOCKED")
        self.assertEqual(result["result"]["blockers"],["security"])
        result["result"]["status"]="PASS"
        with self.assertRaises(ValueError):verify_record(result)

    def test_incomplete_deployment_cannot_claim_pass(self):
        c,a,sha,l=self.fixture();d=l["deployment"];d["checks"].pop();d["passed_checks"]-=1
        with self.assertRaises(ValueError):build(c,a,sha,l)
        d["gate"]="BLOCKED";result=build(c,a,sha,l)
        self.assertEqual(result["result"]["blockers"],["deployment"])

    def test_empty_workspace_no_integration_or_live_approval(self):
        with tempfile.TemporaryDirectory() as temp,TestClient(create_dashboard(Path(temp)/"work",Path(temp)/"reports"),base_url="http://localhost") as client:
            r=client.get("/api/portfolio");self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["integration_status"],"UNAVAILABLE")
            self.assertIsNone(r.json()["demo"])
            self.assertEqual(client.get("/api/releases").json(),[])
            self.assertEqual(client.get("/api/portfolio",headers={"Host":"example.invalid"}).status_code,403)
