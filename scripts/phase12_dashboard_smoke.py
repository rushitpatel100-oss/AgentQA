"""Check Phase 12 bundled report, live discovery and source snapshot."""
from tempfile import TemporaryDirectory
from pathlib import Path
from collections import Counter
import shutil
from fastapi.testclient import TestClient
from agentqa.dashboard.app import create_dashboard
from agentqa.continuous.pipeline import read,source_digest
root=Path(__file__).resolve().parents[1]
report_dir=root/"reports/phase12_ci_full"
with TemporaryDirectory() as tmp:
    work=Path(tmp)/"runs"/"dashboard"
    with TestClient(create_dashboard(work,root/"reports"),base_url="http://127.0.0.1") as client:
        def get(path):
            r=client.get(path);r.raise_for_status();return r.json()
        path="/api/reports/archive-ci-phase12"
        report=get(path)
        assert report["summary"]["release_gate"]["status"]=="PASS"
        assert report["summary"]["change_gate"]["status"]=="PASS"
        counts=Counter()
        for item in report["items"]:
            detail=get(path+"/items/"+item["id"])
            assert detail["integrity"] in ("VERIFIED","UNAVAILABLE")
            counts[(item["category"],detail["integrity"])]+=1
            if item["category"]=="challenge":assert detail["integrity"]=="VERIFIED"
            if item["category"]=="relation":assert detail["record"]["verdict"]=="PASS"
        assert len(report["items"])==32
        assert counts[("challenge","VERIFIED")]==16
        dest=work.parent/"ci"/("ci-"+"1"*32)
        shutil.copytree(report_dir,dest)
        live=get("/api/reports/local-"+dest.name)
        assert live["origin"]=="live" and len(live["items"])==32
        (dest/"junit.xml").unlink()
        assert client.get("/api/reports/local-"+dest.name).status_code==404
        assert read(report_dir/"manifest.json")["source_hash"]==source_digest()[0]
        print("PASS: 32 CI report items, 16 verified challenge evidence envelopes, live discovery, source fingerprint.")
