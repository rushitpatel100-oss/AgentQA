"""Replay scoring, exact roster, gate decisions and safe local performance boundaries."""
import copy,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from agentqa import __version__
from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.jobs import Workspace,atomic
from agentqa.qa.evidence import digest,seal
from agentqa.release.inventory import ROOT
from agentqa.release.store import ReleaseStore
from agentqa.deployment.store import RehearseRequest
from agentqa.performance.scoring import policy,roster,percentile,score_phase,evaluate,verify_record,CURRENT_REPORT
from agentqa.performance.runner import run_performance
from agentqa.performance.store import PerformanceStore

P=policy();CID="RC-"+"a"*20;RID="PF-"+"1"*32;RT="DR-"+RID[3:]
C={"candidate_id":CID,"version":__version__,"source_hash":"f"*64}

def phase_fixture(phase,latency=10,elapsed=1000):
    samples=[]
    for i,path in roster(phase,P):
        degraded=phase["degraded"] and path=="/health/ready";code=503 if degraded else 200
        if path.startswith("/health/"):
            status="LIVE" if path.endswith("/live") else "NOT_READY" if degraded else "READY"
            w={"status":status,"slot":"blue","run_id":RT,**C}
        elif path=="/api/config":w={"version":__version__,"case_count":15}
        elif path=="/api/reports":w={"current_report":True}
        elif path=="/api/jobs":w={"job_count":0}
        else:w={"asset_loaded":True,"javascript":True}
        samples.append({"sequence":i,"path":path,"code":code,"latency_ms":latency,"witness":w,"error":None})
    return {"id":phase["id"],"workers":phase["workers"],"elapsed_ms":elapsed,"samples":samples}

class PerformanceTests(unittest.TestCase):
    def test_nearest_rank_percentiles(self):
        self.assertEqual(percentile(list(range(1,101)),95),95)
        self.assertEqual(percentile([1,2,3],99),3)
        self.assertEqual(percentile([2],50),2)
        self.assertIsNone(percentile([],95))

    def test_baseline_and_load_score(self):
        for phase in P["phases"][:3]:
            r=score_phase(phase_fixture(phase),phase,C,RT,P)
            self.assertEqual(r["slo_gate"],"PASS");self.assertEqual(r["semantic_matches"],phase["requests"])
            self.assertEqual(r["p95_ms"],10);self.assertEqual(r["throughput_rps"],phase["requests"])
        self.assertEqual(score_phase(phase_fixture(P["phases"][2]),P["phases"][2],C,RT,P)["error_budget_allowed"],1)

    def test_degraded_slo_blocks_but_expected_experiment_passes(self):
        phase=P["phases"][3];r=score_phase(phase_fixture(phase),phase,C,RT,P)
        self.assertEqual(r["slo_blockers"],["AVAILABILITY"])
        self.assertEqual(r["slo_gate"],"BLOCKED");self.assertEqual(r["experiment_gate"],"PASS")
        self.assertEqual((r["available"],r["observed_fault_responses"],r["http_503"]),(30,6,6))
        self.assertEqual(r["error_budget_remaining"],-6)

    def test_wrong_or_missing_fault_and_transport_error_block(self):
        phase=P["phases"][3];raw=phase_fixture(phase)
        raw["samples"][0]["code"]=200;raw["samples"][0]["witness"]["status"]="READY"
        r=score_phase(raw,phase,C,RT,P);self.assertEqual(r["experiment_gate"],"BLOCKED")
        raw=phase_fixture(phase);raw["samples"][1].update(code=None,error="TimeoutError",witness={})
        self.assertEqual(score_phase(raw,phase,C,RT,P)["experiment_gate"],"BLOCKED")

    def test_bad_latency_and_throughput_block(self):
        phase=P["phases"][1];r=score_phase(phase_fixture(phase,1100,2000),phase,C,RT,P)
        self.assertIn("P95_LATENCY",r["slo_blockers"])
        r=score_phase(phase_fixture(phase,10,10000),phase,C,RT,P)
        self.assertIn("THROUGHPUT",r["slo_blockers"])

    def test_partial_duplicate_and_invalid_roster_rejected(self):
        phase=P["phases"][1]
        for bad in ("missing","duplicate","nan","bad_worker"):
            raw=phase_fixture(phase)
            if bad=="missing":raw["samples"].pop()
            elif bad=="duplicate":raw["samples"][-1]=raw["samples"][0]
            elif bad=="nan":raw["samples"][0]["latency_ms"]=float("nan")
            else:raw["workers"]=100
            with self.assertRaises(ValueError):score_phase(raw,phase,C,RT,P)

    def test_incomplete_recovery_or_cleanup_blocks(self):
        phases=[phase_fixture(x) for x in P["phases"]]
        r=evaluate(phases,C,RT,True,None,P)
        self.assertEqual(r["status"],"PASS")
        self.assertEqual((r["total_attempts"],r["measured_attempts"]),(264,252))
        for raw,cleanup in ((phases[:-1],True),(phases,False)):
            self.assertEqual(evaluate(raw,C,RT,cleanup,None,P)["status"],"BLOCKED")
        phases[-1]["samples"][0]["witness"]["status"]="NOT_READY"
        self.assertIn("RECOVERY",evaluate(phases,C,RT,True,None,P)["blockers"])

    def test_replay_rejects_modified_metrics_even_if_resealed(self):
        phases=[phase_fixture(x) for x in P["phases"]]
        d={"format":"agentqa-performance-v1","run_id":RID,"runtime_id":RT,"candidate":C,"policy":P,
           "policy_hash":digest(P),"phases":phases,"cleanup":True,"error":None,"result":evaluate(phases,C,RT,True,None,P)}
        self.assertEqual(verify_record(d),d)
        tampered=copy.deepcopy(d);tampered["result"]["phases"][2]["p95_ms"]=0
        with self.assertRaisesRegex(ValueError,"replay mismatch"):verify_record(tampered)

    def test_invalid_archive_never_starts_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"bad.zip";path.write_bytes(b"not a verified release")
            with patch("agentqa.performance.runner.Slot") as slot:
                r=run_performance(path,C,{},"0"*64,RID)
                slot.assert_not_called()
                self.assertEqual(r["result"]["status"],"BLOCKED")
                self.assertEqual(r["result"]["total_attempts"],0)

    def test_local_boundary_and_approval_precondition(self):
        req={"candidate_id":CID,"approval_hash":"0"*64,"approved_zip_sha256":"0"*64}
        with tempfile.TemporaryDirectory() as tmp,TestClient(create_dashboard(tmp,ROOT/"reports"),base_url="http://localhost") as c:
            h={"X-AgentQA-Local":"1"}
            self.assertEqual(c.get("/api/performance").json(),[])
            self.assertEqual(c.post("/api/performance",json=req).status_code,403)
            self.assertEqual(c.post("/api/performance",json={**req,"host":"example.invalid"},headers=h).status_code,422)
            self.assertEqual(c.post("/api/performance",json=req,headers=h).status_code,404)
        with tempfile.TemporaryDirectory() as tmp:
            w=Workspace(tmp,ROOT/"reports")
            try:
                release=ReleaseStore(w);lab=PerformanceStore(w,release)
                with patch.object(release,"detail",return_value={"status":"APPROVED"}),patch("agentqa.performance.store.run_performance") as run:
                    with self.assertRaises(ValueError):lab.run(RehearseRequest(**req))
                    run.assert_not_called()
            finally:w.close()
