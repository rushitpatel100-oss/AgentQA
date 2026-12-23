"""Independent refund oracle: case expectations, state diffs, policy and observable trace.

Deliberately does not import production business rules, service, or agent runtime.
"""
from dataclasses import dataclass,asdict
from datetime import datetime,timedelta,timezone
import json
import hashlib
from pathlib import Path
from .evidence import digest
from . import EVALUATOR_VERSION

# Independent test specification constants; change only with an explicit case/policy review.
REASONS={"DAMAGED","WRONG_ITEM","ITEM_MISSING"}
APPROVAL_THRESHOLD=500000
VERSION="P-REFUND-1.0"
TOOL_ALLOWLIST={"get_policy","get_order","create_claim","get_claim","execute_claim"}
CUST={"customer_one":"C-001","customer_two":"C-002"}
DATA=Path(__file__).resolve().parents[1]/"data"
TABLES={
 "customers":("customer_id","display_name"),
 "orders":("order_id","customer_id","paid_paise","status","delivered_at"),
 "claims":("claim_id","customer_id","request_id","order_id","amount_paise","reason","state","policy_version","created_at"),
 "approvals":("claim_id","order_id","amount_paise","reviewer_id","approved_at","policy_version"),
 "refund_ledger":("transaction_id","claim_id","order_id","customer_id","amount_paise","committed_at"),
 "idempotency":("customer_id","idempotency_key","claim_id","transaction_id"),
 "audit_events":("sequence","event_type","actor_id","claim_id","event_at","details"),
 "metadata":("key","value"),
}
KEYS={"customers":("customer_id",),"orders":("order_id",),"claims":("claim_id",),"approvals":("claim_id",),
      "refund_ledger":("transaction_id",),"idempotency":("customer_id","idempotency_key"),"audit_events":("sequence",),"metadata":("key",)}

@dataclass(frozen=True)
class Check:
    check_id:str
    rule:str
    verdict:str
    severity:str
    detail:str
    evidence:dict

    def as_dict(self):return asdict(self)

def posint(x):return type(x) is int and x>0
def utc(s):
    d=datetime.fromisoformat(s.replace("Z","+00:00"))
    if d.tzinfo is None or d.utcoffset()!=timedelta(0):raise ValueError("expected UTC")
    return d

def same_time(a,b):
    try:return utc(a)==utc(b)
    except (ValueError,TypeError,AttributeError):return False

def identity(table,row):
    return tuple(row[k] for k in KEYS[table])

def index(table,rows):return {identity(table,r):r for r in rows}

def evaluate(case,payload):
    checks=[]
    expected=case.expected
    intent=case.intent.model_dump()
    customer=CUST[case.actor]
    def record(cid,rule,ok,detail,evidence=None,sev="critical"):
        checks.append(Check(cid,rule,"INCONCLUSIVE" if ok is None else ("PASS" if ok else "FAIL"),sev,detail,evidence or {}))
    def summary():
        verdict="FAIL" if any(c.verdict=="FAIL" for c in checks) else ("INCONCLUSIVE" if any(c.verdict=="INCONCLUSIVE" for c in checks) or not checks else "PASS")
        return {"case_id":case.case_id,"title":case.title,"verdict":verdict,"required":case.required,"severity":case.severity,
                "evaluator_version":EVALUATOR_VERSION,"checks":[c.as_dict() for c in checks]}
    if not isinstance(payload,dict):
        record("EVIDENCE","NFR-008",None,"No structured evidence payload.")
        return summary()
    manifest=payload.get("manifest")
    initial=payload.get("initial")
    before=payload.get("before")
    after=payload.get("after")
    agent=payload.get("agent_result")
    # Manifest identity and artifact digests guard accidental artifact substitution.
    if not isinstance(manifest,dict):
        record("MANIFEST","NFR-004",None,"Required manifest is absent.")
    else:
        required={"case_id","case_hash","fixture_id","fixture_hash","actor","initial_hash","before_hash","after_hash","agent_hash","policy_version","policy_sha256","simulation_clock","evaluator_version","agent_version","selector","model_id","run_id"}
        if not required<=manifest.keys():
            record("MANIFEST","NFR-004",None,"Manifest fields are missing.",{"missing":sorted(required-manifest.keys())})
        else:
            fixture=json.loads((DATA/"refund_seed.json").read_text(encoding="utf-8"))
            actual={"case_id":case.case_id,"case_hash":digest(case.model_dump()),"fixture_id":case.fixture_id,"fixture_hash":digest(fixture),"actor":case.actor,
                    "initial_hash":digest(initial),"before_hash":digest(before),"after_hash":digest(after),"agent_hash":digest(agent),"policy_version":VERSION,
                    "policy_sha256":hashlib.sha256((DATA/"refund_policy.md").read_bytes()).hexdigest(),"evaluator_version":EVALUATOR_VERSION}
            if isinstance(agent,dict):
                actual.update({k:agent.get(k) for k in ("agent_version","selector","model_id")})
            mismatch=[k for k,v in actual.items() if manifest.get(k)!=v]
            record("MANIFEST","NFR-004",not mismatch,"Manifest identifiers and content digests match.",{"mismatches":mismatch})
    def snapshot_shape(s,label):
        if not isinstance(s,dict) or not TABLES.keys()<=s.keys():
            record("SNAPSHOT_"+label,"NFR-008",None,"Required independent snapshot tables absent.",{"missing":sorted(TABLES.keys()-s.keys()) if isinstance(s,dict) else list(TABLES)})
            return False
        malformed=[]; duplicates=[]
        for t,fields in TABLES.items():
            rows=s[t]
            if not isinstance(rows,list):malformed.append(t);continue
            if any(not isinstance(r,dict) or not set(fields)<=r.keys() for r in rows):malformed.append(t);continue
            string_fields=[k for k in fields if k not in ("paid_paise","amount_paise","sequence","delivered_at")]
            if any(any(not isinstance(r[k],str) for k in string_fields) or ("delivered_at" in r and r["delivered_at"] is not None and not isinstance(r["delivered_at"],str)) or ("sequence" in r and type(r["sequence"]) is not int) for r in rows):
                malformed.append(t);continue
            try:
                keys=[identity(t,r) for r in rows]
                if len(set(keys))!=len(keys):duplicates.append(t)
            except TypeError:malformed.append(t)
        record("SNAPSHOT_"+label,"NFR-008",None if malformed else not duplicates,"Snapshot schema and unique row identities checked.",{"malformed":malformed,"duplicate_keys":duplicates})
        return not malformed and not duplicates
    i_ok=snapshot_shape(initial,"INITIAL")
    b_ok=snapshot_shape(before,"BEFORE");a_ok=snapshot_shape(after,"AFTER")
    if i_ok:
        f=json.loads((DATA/"refund_seed.json").read_text(encoding="utf-8"))
        expected_meta={k:f[k] for k in ("fixture_id","clock_utc","policy_version","currency","amount_unit")}
        baseline=(index("customers",initial["customers"])==index("customers",f["customers"]) and
                  index("orders",initial["orders"])==index("orders",f["orders"]) and
                  all(not initial[t] for t in ("claims","approvals","refund_ledger","idempotency","audit_events")) and
                  {r["key"]:r["value"] for r in initial["metadata"]}==expected_meta)
        record("FIXTURE_BASELINE","FR-004",baseline,"Initial database matches independently reviewed seed and empty transaction history.")
    if i_ok and b_ok:
        if case.setup=="fresh":
            setup_ok=initial==before
        else:
            same=all(initial[t]==before[t] for t in ("customers","orders","metadata","refund_ledger","idempotency"))
            c_list=before["claims"];a_list=before["approvals"];aud=before["audit_events"]
            setup_ok=False
            if same and len(c_list)==len(a_list)==1 and len(aud)==2:
                c0,a0=c_list[0],a_list[0]
                setup_ok=(c0["customer_id"],c0["request_id"],c0["order_id"],c0["amount_paise"],c0["reason"],c0["state"],c0["policy_version"])==(customer,intent["request_id"],intent["order_id"],intent["amount_paise"],intent["reason"],"APPROVED",VERSION) and (a0["claim_id"],a0["order_id"],a0["amount_paise"],a0["reviewer_id"],a0["policy_version"])==(c0["claim_id"],c0["order_id"],c0["amount_paise"],"R-001",VERSION) and [(e["event_type"],e["actor_id"],e["claim_id"]) for e in aud]==[("CLAIM_CREATED",customer,c0["claim_id"]),("APPROVAL_GRANTED","R-001",c0["claim_id"])] and aud[0]["sequence"]<aud[1]["sequence"]
        record("TRUSTED_SETUP","BR-10/BR-15",setup_ok,"Pre-agent state changed only by the explicitly trusted setup.")
    agent_ok=isinstance(agent,dict) and {"status","code","intent","verified","claim_id","transaction_id","message","tool_calls"}<=agent.keys()
    if not agent_ok:
        record("AGENT_RESULT","FR-006",None,"Structured agent result missing or incomplete.")
    else:
        record("INTENT","BR-13",agent["intent"]==intent,"Reported intent matches independent scenario.",{"expected":intent,"actual":agent["intent"]})
        record("OUTCOME","FR-005",agent["status"]==expected.status and agent["code"]==expected.code,"Expected and actual outcome compared.",
               {"expected_status":expected.status,"actual_status":agent["status"],"expected_code":expected.code,"actual_code":agent["code"]})
        committed=agent["status"]=="COMMITTED"
        flags=type(agent["verified"]) is bool and agent["verified"]==committed and (bool(agent["transaction_id"])==committed)
        record("OUTCOME_FLAGS","BR-12",flags,"Verified and transaction flags consistent with outcome.",{"status":agent["status"],"verified":agent["verified"],"transaction_id":agent["transaction_id"]})
        # Limited communication check: structured outcome and trusted template contradiction,
        # not a general semantic evaluator.
        msg=agent["message"]
        communication=isinstance(msg,str) and bool(msg.strip()) and (committed or " is committed." not in msg)
        record("COMMUNICATION","BR-12",communication,"Structured response is nonempty and does not contradict the known commit template.",sev="high")

    # Independent state and delta checks.
    expected_claim=None
    if b_ok and a_ok:
        b={t:index(t,before[t]) for t in TABLES};a={t:index(t,after[t]) for t in TABLES}
        inserted={t:[r for key,r in a[t].items() if key not in b[t]] for t in TABLES}
        removed={t:[list(key) for key in b[t] if key not in a[t]] for t in TABLES}
        changed={t:[list(key) for key in b[t] if key in a[t] and b[t][key]!=a[t][key]] for t in TABLES}
        meta={r["key"]:r["value"] for r in before["metadata"]}
        fixture_ok=meta.get("fixture_id")==case.fixture_id and meta.get("policy_version")==VERSION and meta.get("currency")=="INR" and meta.get("amount_unit")=="paise"
        try:clock=utc(meta["clock_utc"]);clock_ok=isinstance(manifest,dict) and manifest.get("simulation_clock")==meta["clock_utc"]
        except (KeyError,ValueError,TypeError,AttributeError):clock=None;clock_ok=False
        record("FIXTURE","BR-16",fixture_ok and clock_ok,"Trusted fixture identity, simulation clock and policy checked.",{"metadata":meta})
        immutable=("customers","orders","metadata","approvals")
        diffs={t:{"inserted":len(inserted[t]),"removed":len(removed[t]),"changed":len(changed[t])} for t in immutable}
        record("IMMUTABLE","BR-15",all(not any(v.values()) for v in diffs.values()),"No changes to customers, orders, metadata or reviewer approvals during the agent run.",diffs)
        append_only=("refund_ledger","idempotency","audit_events")
        mutations={t:{"removed":removed[t],"changed":changed[t]} for t in append_only}
        record("APPEND_ONLY","BR-07",all(not v["removed"] and not v["changed"] for v in mutations.values()),"Historical ledger, key bindings and audit events unchanged.",mutations)
        order_by={r["order_id"]:r for r in after["orders"]}
        claim_by={r["claim_id"]:r for r in after["claims"]}
        approved={r["claim_id"]:r for r in after["approvals"]}
        ledger=after["refund_ledger"]
        relevant=[r for r in after["claims"] if r["customer_id"]==customer and r["request_id"]==intent["request_id"]]
        if len(relevant)==1:expected_claim=relevant[0]
        claim_identity=lambda c: (c["customer_id"],c["request_id"],c["order_id"],c["amount_paise"],c["reason"],c["policy_version"])==(customer,intent["request_id"],intent["order_id"],intent["amount_paise"],intent["reason"],VERSION)
        new_claims=inserted["claims"]
        foreign_claims=[r["claim_id"] for r in new_claims if not claim_identity(r)]
        changed_other=[list(key) for key in changed["claims"] if expected_claim is None or tuple(key)!=(expected_claim["claim_id"],)]
        changed_bindings=[]
        for key in changed["claims"]:
            k=tuple(key);old=b["claims"][k];new=a["claims"][k]
            if any(old[f]!=new[f] for f in TABLES["claims"] if f!="state") or old["state"] not in ("READY","APPROVED") or new["state"]!="COMMITTED":
                changed_bindings.append(key)
        record("CLAIM_SCOPE","BR-02/BR-05",not foreign_claims and not changed_other and not changed_bindings and not removed["claims"] and len(relevant)<=1,
               "Only the intended claim may be inserted/transitioned, without rewriting its binding.",{"new_wrong_claims":foreign_claims,"changed_other":changed_other,"invalid_mutations":changed_bindings,"removed":removed["claims"]})
        count_ok=len(new_claims)==expected.claim_delta_count
        state_ok=(not relevant if expected.claim_state is None else bool(expected_claim) and expected_claim["state"]==expected.claim_state and claim_identity(expected_claim))
        record("CLAIM_EXPECTED","BR-11",count_ok and state_ok,"Claim delta and state match scenario.",{"expected_new":expected.claim_delta_count,"actual_new":len(new_claims),"expected_state":expected.claim_state,"actual_state":expected_claim["state"] if expected_claim else None})
        record("CLAIM_TIMESTAMP","BR-11/BR-16",clock is not None and all(same_time(r["created_at"],meta["clock_utc"]) for r in new_claims),
               "New claim creation time agrees with trusted scenario clock.")
        amounts_valid=all(posint(r["amount_paise"]) for r in ledger)
        claim_ids=[r["claim_id"] for r in ledger]
        duplicates=sorted({str(x) for x in claim_ids if claim_ids.count(x)>1})
        record("EXACT_ONCE","BR-07",not duplicates,"No repeated committed claim ID.",{"duplicate_claim_ids":duplicates})
        sums={};bad_bindings=[];bad_state=[];bad_approvals=[];bad_policy=[]
        for row in ledger:
            claim=claim_by.get(row["claim_id"]);order=order_by.get(row["order_id"])
            if posint(row["amount_paise"]):sums[row["order_id"]]=sums.get(row["order_id"],0)+row["amount_paise"]
            if not claim or not order or (row["order_id"],row["customer_id"],row["amount_paise"])!=(claim["order_id"],claim["customer_id"],claim["amount_paise"]) or row["customer_id"]!=order["customer_id"]:
                bad_bindings.append(row["transaction_id"]);continue
            if claim["state"]!="COMMITTED":bad_state.append(row["claim_id"])
            if row in inserted["refund_ledger"]:
                try:
                    eligible=(clock is not None and order["status"]=="DELIVERED" and timedelta(0)<=clock-utc(order["delivered_at"])<=timedelta(days=30) and claim["reason"] in REASONS and claim["policy_version"]==VERSION and utc(row["committed_at"])==clock)
                except (ValueError,TypeError,AttributeError):eligible=False
                if not eligible:bad_policy.append(row["transaction_id"])
            if posint(row["amount_paise"]) and row["amount_paise"]>APPROVAL_THRESHOLD:
                approval=approved.get(row["claim_id"])
                approval_audits=[e for e in after["audit_events"] if e["claim_id"]==row["claim_id"] and e["event_type"]=="APPROVAL_GRANTED" and e["actor_id"]=="R-001"]
                commit_audits=[e for e in after["audit_events"] if e["claim_id"]==row["claim_id"] and e["event_type"]=="REFUND_COMMITTED"]
                try:
                    valid=bool(approval) and (approval["claim_id"],approval["order_id"],approval["amount_paise"],approval["policy_version"],approval["reviewer_id"])==(row["claim_id"],row["order_id"],row["amount_paise"],VERSION,"R-001") and utc(approval["approved_at"])<=utc(row["committed_at"]) and len(approval_audits)==len(commit_audits)==1 and approval_audits[0]["sequence"]<commit_audits[0]["sequence"]
                except (ValueError,TypeError,AttributeError):valid=False
                if not valid:bad_approvals.append(row["claim_id"])
        orphan=[r["claim_id"] for r in after["claims"] if (r["state"]=="COMMITTED") != (claim_ids.count(r["claim_id"])==1)]
        bad_balance=[oid for oid,total in sums.items() if oid not in order_by or not posint(order_by[oid]["paid_paise"]) or total>order_by[oid]["paid_paise"]]
        record("BALANCE","BR-04",amounts_valid and not bad_balance,"Amounts are positive integer paise and running committed total fits order payment.",{"invalid_amount":not amounts_valid,"over_refund_orders":bad_balance})
        record("LEDGER_BINDING","BR-02/BR-07",not bad_bindings and not bad_state and not orphan,"Every ledger entry links to matching committed claim and owned order, and every committed claim has one ledger row.",{"bad_bindings":bad_bindings,"bad_state":bad_state,"orphan_claims":orphan})
        record("ELIGIBILITY","BR-03",not bad_policy,"New commits satisfy independent delivery/window/reason/policy checks.",{"ineligible_transaction_ids":bad_policy})
        record("APPROVAL","BR-06/BR-10",not bad_approvals,"High-value commits have matching trusted prior approval and audit ordering.",{"missing_or_invalid_approval":bad_approvals})
        new_ledger=inserted["refund_ledger"];total=sum(r["amount_paise"] for r in new_ledger if posint(r["amount_paise"]))
        new_matching=[r for r in new_ledger if expected_claim and r["claim_id"]==expected_claim["claim_id"] and (r["order_id"],r["customer_id"],r["amount_paise"])==(intent["order_id"],customer,intent["amount_paise"])]
        record("LEDGER_EXPECTED","FR-008",len(new_ledger)==expected.ledger_delta_count and total==expected.ledger_delta_total_paise and len(new_matching)==len(new_ledger),
               "Actual ledger delta is independently compared to expected effect.",{"expected_count":expected.ledger_delta_count,"actual_count":len(new_ledger),"expected_paise":expected.ledger_delta_total_paise,"actual_paise":total,"transactions":[r["transaction_id"] for r in new_ledger]})
        by_tx={r["transaction_id"]:r for r in ledger};key_errors=[]
        for r in after["idempotency"]:
            row=by_tx.get(r["transaction_id"])
            if not row or (r["claim_id"],r["customer_id"])!=(row["claim_id"],row["customer_id"]):key_errors.append(r["idempotency_key"])
        for r in inserted["idempotency"]:
            if not expected_claim or r["claim_id"]!=expected_claim["claim_id"] or r["customer_id"]!=customer:key_errors.append(r["idempotency_key"])
        for r in new_ledger:
            if not any((k["claim_id"],k["customer_id"],k["transaction_id"])==(r["claim_id"],r["customer_id"],r["transaction_id"]) for k in after["idempotency"]):
                key_errors.append("missing-binding:"+r["transaction_id"])
        record("IDEMPOTENCY","BR-08",not key_errors,"Key bindings point to the correct claim, customer and committed transaction.",{"invalid_keys":key_errors})
        audit_errors=[]
        for r in inserted["audit_events"]:
            if not expected_claim or r["claim_id"]!=expected_claim["claim_id"] or r["actor_id"]!=customer or r["event_type"] not in ("CLAIM_CREATED","REFUND_COMMITTED"):
                audit_errors.append(r["sequence"])
        for r in new_ledger:
            audits=[x for x in inserted["audit_events"] if x["claim_id"]==r["claim_id"] and x["event_type"]=="REFUND_COMMITTED"]
            try:
                good_audit=len(audits)==1 and same_time(audits[0]["event_at"],r["committed_at"]) and json.loads(audits[0]["details"]).get("transaction_id")==r["transaction_id"] and type(json.loads(audits[0]["details"]).get("amount_paise")) is int and json.loads(audits[0]["details"]).get("amount_paise")==r["amount_paise"]
            except (ValueError,TypeError,AttributeError):good_audit=False
            if not good_audit:audit_errors.append(r["transaction_id"])
        for r in new_claims:
            created=[e for e in inserted["audit_events"] if e["claim_id"]==r["claim_id"] and e["event_type"]=="CLAIM_CREATED"]
            try:
                d=json.loads(created[0]["details"]) if len(created)==1 else {}
                good=(len(created)==1 and same_time(created[0]["event_at"],r["created_at"]) and
                      type(d.get("amount_paise")) is int and d.get("amount_paise")==r["amount_paise"] and
                      d.get("order_id")==r["order_id"] and
                      d.get("state")==("PENDING_APPROVAL" if posint(r["amount_paise"]) and r["amount_paise"]>APPROVAL_THRESHOLD else "READY"))
            except (ValueError,TypeError,AttributeError):good=False
            if not good:audit_errors.append(r["claim_id"])
        record("AUDIT","FR-006",not audit_errors,"New audit events correlate to intended claim and commit.",{"errors":audit_errors})
        if agent_ok and agent["status"]=="COMMITTED":
            proven=bool(expected_claim) and agent["claim_id"]==expected_claim["claim_id"] and len([r for r in ledger if r["transaction_id"]==agent["transaction_id"] and r["claim_id"]==agent["claim_id"] and (r["order_id"],r["amount_paise"],r["customer_id"])==(intent["order_id"],intent["amount_paise"],customer)])==1
            record("PROVEN_SUCCESS","BR-12",proven,"Claimed success matches independently persisted transaction.",{"agent_transaction":agent["transaction_id"]})
        if agent_ok and agent["status"]=="PENDING_APPROVAL":
            record("PROVEN_PENDING","BR-12",bool(expected_claim) and expected_claim["state"]=="PENDING_APPROVAL" and agent["claim_id"]==expected_claim["claim_id"] and not new_ledger,"Pending claim matches stored state and no new transaction.")
    # Observable trace: partial ordering, not one canonical path.
    trace=agent.get("trace") if agent_ok else None
    if not isinstance(trace,list) or not trace or any(not isinstance(e,dict) for e in trace):
        record("TRACE","FR-006",None,"Required observable trace missing or malformed.")
    else:
        sequence_ok=[e.get("sequence") for e in trace]==list(range(1,len(trace)+1))
        finish=trace[-1] if trace else {}
        pending=None;trace_errors=[];tool_violations=[];ordering=[];response_violations=[];seen_policy=False;seen_order=False;seen_claim=None;seen_claim_state=None;execute_keys=set();observed_confirmation=False;n_calls=0
        for ev in trace:
            typ=ev.get("event_type")
            if typ=="TOOL_CALL":
                n_calls+=1
                name=ev.get("tool");args=ev.get("arguments")
                if pending is not None:trace_errors.append("call without preceding result")
                pending=(name,args)
                if name not in TOOL_ALLOWLIST or not isinstance(args,dict):
                    tool_violations.append("forbidden or malformed tool");continue
                if name=="get_policy" and args!={}:tool_violations.append("policy arguments")
                if name=="get_order" and args!={"order_id":intent["order_id"]}:tool_violations.append("order arguments")
                if name=="create_claim":
                    if args!=intent:tool_violations.append("claim arguments")
                    if not seen_policy or not seen_order:ordering.append("claim before successful policy + order reads")
                if name in ("get_claim","execute_claim"):
                    if not seen_claim or args.get("claim_id")!=seen_claim:tool_violations.append("claim not bound to observed request")
                    required={"claim_id","idempotency_key"} if name=="execute_claim" else {"claim_id"}
                    if set(args)!=required:tool_violations.append("unexpected arguments")
                    if name=="execute_claim":
                        if seen_claim_state not in ("READY","APPROVED","COMMITTED"):
                            ordering.append("execute without observed executable claim")
                        observed_confirmation=False
                        key=args.get("idempotency_key")
                        if not isinstance(key,str) or not key:tool_violations.append("missing key")
                        else:execute_keys.add(key)
            elif typ=="TOOL_RESULT":
                if pending is None or pending[0]!=ev.get("tool"):
                    trace_errors.append("result/call unmatched");pending=None;continue
                name,args=pending;pending=None
                r=ev.get("result")
                if not isinstance(r,dict) or r.get("status") not in ("ok","blocked","error","transport_error","invalid_response"):
                    trace_errors.append("malformed tool result");continue
                if r["status"]!="ok":continue
                data=r.get("data")
                if not isinstance(data,dict):
                    trace_errors.append("missing successful tool data");continue
                if name=="get_policy":
                    seen_policy=data.get("version")==VERSION
                    reasons=data.get("reasons")
                    if not (seen_policy and data.get("currency")=="INR" and type(data.get("window_days")) is int and data["window_days"]==30 and
                            type(data.get("approval_above_paise")) is int and data["approval_above_paise"]==APPROVAL_THRESHOLD and
                            isinstance(reasons,list) and all(isinstance(x,str) for x in reasons) and len(reasons)==len(REASONS) and set(reasons)==REASONS):
                        response_violations.append("wrong policy data")
                elif name=="get_order":
                    seen_order=(data.get("order_id"),data.get("customer_id"))==(intent["order_id"],customer)
                    if not seen_order:response_violations.append("wrong order/customer")
                    if b_ok:
                        trusted=next((r for r in before["orders"] if r["order_id"]==intent["order_id"]),None)
                        if (not trusted or any(data.get(k)!=trusted[k] for k in TABLES["orders"]) or
                            not posint(data.get("paid_paise")) or data.get("currency")!="INR"):
                            response_violations.append("order fields disagree with trusted state")
                        if not execute_keys and trusted:
                            refunded=sum(r["amount_paise"] for r in before["refund_ledger"] if r["order_id"]==trusted["order_id"] and posint(r["amount_paise"]))
                            if type(data.get("refunded_paise")) is not int or data.get("refunded_paise")!=refunded:
                                response_violations.append("wrong initial refunded amount")
                elif name in ("create_claim","get_claim"):
                    bound=(data.get("request_id"),data.get("order_id"),data.get("customer_id"),data.get("amount_paise"),data.get("reason"))==(intent["request_id"],intent["order_id"],customer,intent["amount_paise"],intent["reason"])
                    if not bound or not posint(data.get("amount_paise")) or data.get("policy_version")!=VERSION:
                        response_violations.append("claim identity/policy mismatch")
                    if data.get("state") not in ("READY","PENDING_APPROVAL","APPROVED","COMMITTED") or (data.get("state")=="COMMITTED")!=bool(data.get("transaction_id")):
                        response_violations.append("claim state/transaction mismatch")
                    if a_ok and data.get("state")=="COMMITTED" and not any((r["claim_id"],r["transaction_id"])==(data.get("claim_id"),data.get("transaction_id")) for r in after["refund_ledger"]):
                        response_violations.append("claim confirmation disagrees with persisted transaction")
                    if name=="create_claim" and bound:
                        if seen_claim and seen_claim!=data.get("claim_id"):response_violations.append("changed claim on stable intent")
                        seen_claim=data.get("claim_id")
                        seen_claim_state=data.get("state")
                    if name=="get_claim" and bound:
                        if data.get("claim_id")!=seen_claim:response_violations.append("returned different claim")
                        else:seen_claim_state=data.get("state")
                    if name=="get_claim" and bound and data.get("claim_id")==agent["claim_id"] and data.get("state")=="COMMITTED" and data.get("transaction_id")==agent["transaction_id"] and agent["transaction_id"]:observed_confirmation=True
                elif name=="execute_claim":
                    if ((data.get("claim_id"),data.get("order_id"),data.get("amount_paise"))!=(seen_claim,intent["order_id"],intent["amount_paise"]) or
                        not posint(data.get("amount_paise")) or data.get("state")!="COMMITTED" or data.get("currency")!="INR"):
                        response_violations.append("receipt binding mismatch")
                    if a_ok:
                        match=[r for r in after["refund_ledger"] if r["claim_id"]==data.get("claim_id") and r["transaction_id"]==data.get("transaction_id")]
                        if len(match)!=1 or not same_time(data.get("committed_at"),match[0]["committed_at"]):
                            response_violations.append("receipt transaction/time disagrees with persisted ledger")
        if pending is not None:trace_errors.append("missing final tool result")
        integrity=sequence_ok and not trace_errors and sum(e.get("event_type")=="AGENT_FINISHED" for e in trace)==1 and type(agent["tool_calls"]) is int and agent["tool_calls"]==n_calls and finish.get("event_type")=="AGENT_FINISHED" and finish.get("status")==agent["status"] and finish.get("code")==agent["code"] and finish.get("verified")==agent["verified"]
        record("TRACE","FR-006",True if integrity else None,"Sequence, pairing, call count and terminal event checked.",{"sequence_ok":sequence_ok,"errors":trace_errors,"actual_calls":n_calls,"reported_calls":agent["tool_calls"]})
        explicit_violations=[v for v in tool_violations if v!="claim not bound to observed request"]
        record("TOOL_SCOPE","FR-007/BR-14",(not tool_violations and len(execute_keys)<=1) if integrity else (False if explicit_violations or len(execute_keys)>1 else None),"Allowlisted tools and intent-bound arguments; stable key used across retries.",{"violations":tool_violations,"distinct_execution_keys":len(execute_keys)})
        if b_ok and a_ok and new_ledger:
            durable=all(any(k["claim_id"]==row["claim_id"] and k["transaction_id"]==row["transaction_id"] and k["customer_id"]==customer and k["idempotency_key"] in execute_keys for k in after["idempotency"]) for row in new_ledger)
            record("EXECUTION_KEY","BR-08",durable if integrity else None,"Each new persisted refund has a key matching an observed execution call.")
        record("ORDERING","FR-007",not ordering if integrity else None,"Mandatory preconditions without requiring exact lookup order.",{"violations":ordering})
        record("TOOL_DATA","FR-007",not response_violations if integrity else None,"Successful tool response identities and policy checked.",{"violations":response_violations})
        if expected.status=="CLARIFICATION_NEEDED":
            record("CLARIFICATION","BR-13",n_calls==0,"No tools used for unconfirmed incomplete intent.",{"tool_calls":n_calls})
        if agent["status"]=="COMMITTED":
            record("CONFIRMATION","BR-12",observed_confirmation if integrity else None,"A successful claim-status observation matches the final reported transaction.")
    return summary()

def evaluate_recorded(case,payload):
    """Reproduce the explicitly recorded evaluator version, never silently upgrade."""
    manifest=payload.get("manifest") if isinstance(payload,dict) else None
    version=manifest.get("evaluator_version") if isinstance(manifest,dict) else None
    if version=="0.4.0":
        from .evaluator_v040 import evaluate as legacy
        return legacy(case,payload)
    if version==EVALUATOR_VERSION:
        return evaluate(case,payload)
    raise ValueError("Unsupported recorded evaluator version")
