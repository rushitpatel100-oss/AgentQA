"""Node render-function smoke with real API data and a minimal synthetic DOM.
It does not emulate browser layout, browser interactions or accessibility.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import urllib.parse
from fastapi.testclient import TestClient
from agentqa.dashboard.app import create_dashboard

root = Path(__file__).resolve().parents[1]
with TemporaryDirectory(prefix="agentqa-render-contract-") as tmp:
    with TestClient(create_dashboard(Path(tmp) / "workspace", root / "reports"), base_url="http://localhost") as c:
        fixture = {}
        def get(path):
            response = c.get(path)
            response.raise_for_status()
            fixture[path] = response.json()
            return fixture[path]
        get("/api/config")
        get("/api/portfolio")
        reports = get("/api/reports")
        get("/api/plans")
        get("/api/monitoring")
        get("/api/releases")
        get("/api/deployments")
        get("/api/deployments/demo")
        get("/api/performance")
        get("/api/performance/demo")
        get("/api/security")
        get("/api/security/demo")
        get("/api/releases/assess/archive-ci-phase15")
        get("/api/releases/assess/archive-ci-phase16")
        get("/api/releases/assess/archive-ci-phase17")
        get("/api/releases/assess/archive-ci-phase18")
        if any(r["id"]=="archive-ci-phase20" for r in reports):get("/api/releases/assess/archive-ci-phase20")
        for rid in ("archive-modelbench-phase12","archive-ci-phase11","archive-ci-phase13"):
            get("/api/triage/"+rid)
        for report in reports:
            path = "/api/reports/" + report["id"]
            item = get(path)["items"][0]
            get(path + "/items/" + urllib.parse.quote(item["id"], safe=""))
        headers = {"X-AgentQA-Local": "1"}
        def post(path,payload):
            response=c.post(path,json=payload,headers=headers)
            response.raise_for_status()
            return response.json()
        draft_learning=post("/api/learning/cycles",{"report_id":"archive-modelbench-phase12","budget":1})
        finished_learning=post("/api/learning/cycles",{"report_id":"archive-ci-phase11","budget":1})
        base="/api/learning/cycles/"+finished_learning["id"]
        ids=[v["candidate_id"] for v in finished_learning["plan"]["candidates"]]
        post(base+"/approve",{"plan_hash":finished_learning["plan_hash"],"reviewer":"Render contract fixture","candidate_ids":ids})
        result=post(base+"/run",{"plan_hash":finished_learning["plan_hash"]})
        post(base+"/retain",{"run_id":result["summary"]["run_id"],"result_hash":result["result_hash"],"candidate_ids":ids})
        get("/api/learning/cycles")
        get("/api/learning/pack")
        get("/api/learning/cycles/"+draft_learning["id"])
        get(base)
        response = c.post("/api/plans", json={"budget": 2, "feedback": "next"}, headers=headers)
        response.raise_for_status()
        draft = response.json()
        fixture["/api/plans/test-draft"] = draft
        review = c.post("/api/plans/" + draft["id"] + "/review", json={"reviewer": "UI contract test", "candidate_ids": [draft["plan"]["candidates"][0]["candidate_id"]], "plan_hash": draft["plan_hash"]}, headers=headers)
        review.raise_for_status()
        fixture["/api/plans/test-reviewed"] = review.json()
        p = Path(tmp) / "fixture.json"
        p.write_text(json.dumps(fixture))
        subprocess.run(["node", str(root / "scripts" / "dashboard_render_contract.cjs"), str(p)], cwd=root, check=True)
