#!/usr/bin/env python3
"""Reproduce a synthetic learning-loop verification in a NEW isolated workspace.

The simulated reviewer is a test fixture, not approval of a user's live queue.
"""
from pathlib import Path
import argparse,json,uuid
from agentqa.dashboard.jobs import Workspace
from agentqa.learning.store import LearningStore,GenerateRequest,ApprovalRequest,RunRequest,RetainRequest,PackRunRequest
from agentqa.qa.evidence import write_json

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=None)
    args=parser.parse_args()
    root=Path(__file__).resolve().parent
    out=(args.output_dir or root/"runs"/"learning-demo"/("demo-"+uuid.uuid4().hex)).resolve()
    out.mkdir(parents=True,exist_ok=False)
    w=Workspace(out/"demo_workspace",root/"reports");store=LearningStore(w)
    summaries=[]
    try:
        for rid,budget in (("archive-modelbench-phase12",4),("archive-ci-phase11",6)):
            d=store.generate(GenerateRequest(report_id=rid,budget=budget))
            ids=[c["candidate_id"] for c in d["plan"]["candidates"]]
            store.approve(d["id"],ApprovalRequest(plan_hash=d["plan_hash"],reviewer="Automated verification fixture (simulated review)",candidate_ids=ids))
            result=store.run(d["id"],RunRequest(plan_hash=d["plan_hash"]))
            if result["summary"]["gate"]!="PASS":raise RuntimeError("Supplemental demo gate blocked")
            pack=store.retain(d["id"],RetainRequest(run_id=result["summary"]["run_id"],result_hash=result["result_hash"],candidate_ids=ids))
            summaries.append({"cycle_id":d["id"],"report_id":rid,"source":d["plan"]["source"],"generated":len(ids),"run":result["summary"]})
        run=store.run_pack(PackRunRequest(pack_hash=pack["pack_hash"]))
        follow=store.generate(GenerateRequest(report_id="archive-modelbench-phase12",budget=4))
        result={"scope":"Isolated deterministic verification; simulated approvals only. No real inference, no live workspace changes.","cycles":summaries,
                "pack_size":len(pack["pack"]["entries"]),"retained_rerun":run["summary"],
                "next_cycle":{"id":follow["id"],"already_retained":follow["plan"]["already_retained"],"candidate_ids":[c["candidate_id"] for c in follow["plan"]["candidates"]],"approved":False}}
        write_json(out/"demo_summary.json",result)
        print(json.dumps({"output_dir":str(out),"cycle_counts":[x["run"]["counts"] for x in summaries],"retained":result["pack_size"],
                         "rerun":run["summary"]["counts"],"next_cycle":result["next_cycle"]},indent=2))
        return 0 if run["summary"]["gate"]=="PASS" else 1
    finally:w.close()

if __name__=="__main__":raise SystemExit(main())
