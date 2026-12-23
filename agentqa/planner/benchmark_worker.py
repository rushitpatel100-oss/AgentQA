"""Internal child process of the reviewed closed-loop mutation benchmark."""
import json
from pathlib import Path

from ..mutation.worker import run as original_matrix
from ..qa.evidence import seal
from .planning import Plan,Review
from .workflow import run_approved

def main():
    plan=Plan.model_validate_json(Path("proposal.json").read_text())
    review=Review.model_validate_json(Path("review.json").read_text())
    baseline=original_matrix()
    results=[];witnesses={}
    for c,payload,v in run_approved(plan,review):
        failed=[x["check_id"] for x in v["checks"] if x["verdict"]!="PASS"]
        results.append({"candidate_id":c.candidate_id,"pattern":c.pattern,"verdict":v["verdict"],"checks":len(v["checks"]),"nonpass":failed})
        if v["verdict"]!="PASS" and c.pattern not in witnesses:
            witnesses[c.pattern]={"evidence":seal(payload),"verdict":v}
    print(json.dumps({"original":baseline["scenarios"],"workflows":results,"witnesses":witnesses},allow_nan=False))
if __name__=="__main__":main()
