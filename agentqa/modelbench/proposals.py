"""Optional model prioritization of trusted finite candidates. Never executes them."""
import json
from pathlib import Path
import httpx
from ..planner.planning import propose,validate_plan,Plan,DEFAULT_SOURCE
from ..qa.evidence import digest,write_json
from .provider import model_name,inventory,local_client,get_obj

def select_plan(pool,ids,budget):
    known={c.candidate_id:c for c in pool.candidates}
    if not isinstance(ids,list) or len(ids)!=min(budget,len(known)) or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids) or not set(ids)<=known.keys():
        raise ValueError("Proposal must select exactly the required number of distinct known candidate IDs")
    return validate_plan(Plan.model_validate({**pool.model_dump(),"budget":budget,"candidates":[known[i].model_dump() for i in ids]}))

def propose_with_model(out,model,*,budget=5,feedback=DEFAULT_SOURCE,local_confirmed=False,timeout=30):
    if not local_confirmed:raise ValueError("Confirm cloud-disabled local daemon")
    if type(budget) is not int or not 1<=budget<=12:raise ValueError("Proposal budget must be 1–12")
    model=model_name(model);pool=propose(feedback,budget=30);count=min(budget,len(pool.candidates))
    identifiers=[c.candidate_id for c in pool.candidates]
    schema={"type":"object","properties":{"candidate_ids":{"type":"array","items":{"type":"string","enum":identifiers},"minItems":count,"maxItems":count,"uniqueItems":True}},"required":["candidate_ids"],"additionalProperties":False}
    prompt={"budget":count,"candidates":[c.model_dump() for c in pool.candidates],"surviving_mutants":pool.feedback_survivors}
    try:
        with local_client(timeout) as client:
            ident=inventory(client,[model])
            data=get_obj(client,"POST","/api/chat",json={"model":model,"stream":False,"format":schema,"options":{"temperature":0.2,"seed":42,"num_predict":512},"messages":[
                {"role":"system","content":"Prioritize the specified number of existing synthetic QA candidate IDs. Favor diverse high-risk cases and surviving mutant coverage. Return JSON only. Do not invent cases, steps, expected results or code."},
                {"role":"user","content":json.dumps(prompt)}]})
            if data.get("model")!=model or data.get("done") is not True:raise ValueError("Incomplete proposal response")
            obj=json.loads(data["message"]["content"])
            if not isinstance(obj,dict) or set(obj)!={"candidate_ids"}:raise ValueError("Malformed proposal")
            plan=select_plan(pool,obj["candidate_ids"],budget)
            if inventory(client,[model])!=ident:raise ValueError("Model inventory drift")
    except (httpx.HTTPError,KeyError,TypeError,ValueError) as exc:
        raise ValueError("Local model proposal unavailable or rejected; no plan executed.") from exc
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    write_json(out/"proposal.json",plan.model_dump())
    write_json(out/"provenance.json",{"status":"UNREVIEWED","source":"ollama","inventory":ident,"pool_hash":digest(pool.model_dump()),"pool_candidate_ids":identifiers,"selected_ids":obj["candidate_ids"],"plan_hash":digest(plan.model_dump()),"scope":"Model prioritization only; trusted compiler and explicit human approval required"})
    return plan
