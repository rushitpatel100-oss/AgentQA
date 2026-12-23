"""Exercise the complete slow benchmark dispatch via the dashboard API."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
from fastapi.testclient import TestClient
from agentqa.dashboard.app import create_dashboard

def main():
    root = Path(__file__).resolve().parents[1]
    results = []
    with TemporaryDirectory(prefix="agentqa-dashboard-smoke-") as tmp:
        with TestClient(create_dashboard(tmp, root / "reports"), base_url="http://127.0.0.1") as client:
            for kind in ("mutation", "planner"):
                response = client.post("/api/jobs", json={"kind": kind}, headers={"X-AgentQA-Local": "1"})
                response.raise_for_status()
                job = response.json(); start = monotonic()
                while monotonic() - start < 300:
                    job = client.get("/api/jobs/" + job["id"]).json()
                    if job["state"] not in ("QUEUED", "RUNNING"):
                        break
                    sleep(.2)
                assert job["state"] == "COMPLETED", job
                assert job["units"] == job["completed_units"], job
                response = client.get("/api/reports/" + job["report_id"]); response.raise_for_status()
                r = response.json()
                result = {"kind": kind, "state": job["state"], "units": job["units"], "completed_units": job["completed_units"], "gate": r["gate"], "items": len(r["items"]), "elapsed_seconds": round(monotonic()-start,2)}
                if kind == "planner":
                    expanded = client.get("/api/reports/" + job["report_id"] + "-expanded"); expanded.raise_for_status()
                    result["combined_mutation_gate"] = expanded.json()["gate"]
                    result["combined_mutation"] = expanded.json()["summary"]["expanded"]
                else:
                    result["source_mutation"] = r["summary"]["source"]["current"]
                    result["oracle_matched"] = r["summary"]["oracle"]["current"]["matched"]
                results.append(result)
                print(json.dumps(result, indent=2), flush=True)
    (root / "reports" / "phase7_dashboard" / "benchmark_dispatch.json").write_text(json.dumps(results, indent=2) + "\n")
if __name__ == "__main__":
    main()
