"""Reviewed first-order source mutants. Not a user-supplied code execution interface."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import difflib

@dataclass(frozen=True)
class Mutant:
    mutant_id: str
    label: str
    relative_path: str
    old: str
    new: str
    rule: str

S="service.py"
P="policy.py"
R="agent/runtime.py"
CATALOG=(
    Mutant("M-01","Exclude exact 30-day delivery boundary",P,'age > timedelta(days=WINDOW_DAYS)','age >= timedelta(days=WINDOW_DAYS)',"BR-03"),
    Mutant("M-02","Require approval at the exact threshold",P,'return amount_paise > APPROVAL_ABOVE_PAISE','return amount_paise >= APPROVAL_ABOVE_PAISE',"BR-06"),
    Mutant("M-03","Accept expired deliveries",P,'age < timedelta(0) or age > timedelta(days=WINDOW_DAYS)','age < timedelta(0)',"BR-03"),
    Mutant("M-04","Remove refund balance guard",P,'if refunded_paise + amount_paise > order["paid_paise"]:','if False:',"BR-04"),
    Mutant("M-05","Persist a refund one paisa too high",S,'actor.customer_id,claim["amount_paise"],at))','actor.customer_id,claim["amount_paise"]+1,at))',"BR-04/BR-07"),
    Mutant("M-06","Omit durable execution idempotency record",S,'con.execute("INSERT INTO idempotency VALUES (?,?,?,?)",(actor.customer_id,key,claim_id,txn))','pass  # synthetic omission',"BR-08"),
    Mutant("M-07","Omit refund commit audit",S,'self._audit(con,"REFUND_COMMITTED",actor,claim_id,at,{"transaction_id":txn,"amount_paise":claim["amount_paise"]})','pass  # synthetic omission',"FR-006"),
    Mutant("M-08","Record incorrect claim audit amount",S,'{"amount_paise":amount_paise,"order_id":order_id,"state":state}','{"amount_paise":amount_paise+1,"order_id":order_id,"state":state}',"FR-006"),
    Mutant("M-09","Persist incorrect claim creation timestamp",S,'reason,state,policy.POLICY_VERSION,at))','reason,state,policy.POLICY_VERSION,"2000-01-01T00:00:00Z"))',"BR-16"),
    Mutant("M-10","Advertise incorrect policy approval threshold",P,'"approval_above_paise": APPROVAL_ABOVE_PAISE,','"approval_above_paise": APPROVAL_ABOVE_PAISE+1,',"BR-06/BR-16"),
    Mutant("M-11","Report incorrect paid balance from order tool",S,'return {**dict(row),"currency":"INR","refunded_paise":self._refunded(con,order_id)}','return {**dict(row),"paid_paise":row["paid_paise"]+1,"currency":"INR","refunded_paise":self._refunded(con,order_id)}',"BR-04"),
    Mutant("M-12","Report incorrect receipt commit timestamp",S,'"currency":"INR","state":"COMMITTED"}','"currency":"INR","state":"COMMITTED","committed_at":"2000-01-01T00:00:00Z"}',"BR-16"),
    Mutant("M-13","Report success before independent claim confirmation",R,'receipt=data\n                reconcile=True','receipt=data\n                claim={**claim,"state":"COMMITTED","transaction_id":data["transaction_id"]}\n                verified=True\n                reconcile=False',"BR-09/BR-12"),
    Mutant("M-14","Accept a changed payload for a stable request ID",S,'if (existing["order_id"],existing["amount_paise"],existing["reason"]) != (order_id,amount_paise,reason):','if False:',"BR-05"),
    Mutant("M-15","Allow an untrusted customer to approve",S,'if actor.role!="reviewer":','if False:',"BR-10"),
    Mutant("M-16","Change the receipt on a successful replay",S,'return self._receipt(ledger)','return {**self._receipt(ledger),"transaction_id":"TX-"+"0"*32}',"BR-08"),
    Mutant("M-17","Change stable execution key on retry",R,'else: args={"claim_id":claim["claim_id"],"idempotency_key":key}','else: args={"claim_id":claim["claim_id"],"idempotency_key":key+str(attempts[choice])}',"BR-08/BR-09"),
)

def apply_mutant(package,mutant):
    """Apply exactly one known edit under an isolated package root."""
    if mutant not in CATALOG:
        raise ValueError("Only reviewed built-in mutations permitted")
    package=Path(package).resolve()
    p=(package/mutant.relative_path).resolve()
    if not p.is_relative_to(package) or p.suffix!=".py":
        raise ValueError("Mutation target invalid")
    old=p.read_text(encoding="utf-8")
    if old.count(mutant.old)!=1:
        raise ValueError("Mutation anchor is absent or ambiguous")
    new=old.replace(mutant.old,mutant.new,1)
    compile(new,str(p),"exec")
    p.write_text(new,encoding="utf-8")
    return {"source_path":mutant.relative_path,"original_sha256":hashlib.sha256(old.encode()).hexdigest(),
            "mutated_sha256":hashlib.sha256(new.encode()).hexdigest(),
            "patch":"".join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile="original/"+mutant.relative_path,tofile="mutant/"+mutant.relative_path))}
