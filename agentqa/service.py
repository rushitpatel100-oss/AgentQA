"""Application service: authorization, transactional invariants and stable receipts."""
from dataclasses import dataclass
import json
import uuid

from . import policy
from .db import Database
from .errors import BusinessError, conflict, forbidden, not_found


@dataclass(frozen=True)
class Principal:
    actor_id: str
    role: str
    customer_id: str | None = None


# Public, synthetic local demo tokens. NOT real authentication credentials.
DEMO_SESSIONS = {
    "demo-c001": Principal("C-001", "customer", "C-001"),
    "demo-c002": Principal("C-002", "customer", "C-002"),
    "demo-reviewer": Principal("R-001", "reviewer"),
}


def authenticate(token):
    if not token or token not in DEMO_SESSIONS:
        raise BusinessError(401, "UNAUTHENTICATED", "Valid synthetic test session required.")
    return DEMO_SESSIONS[token]


def require_customer(actor):
    if actor.role != "customer" or not actor.customer_id:
        raise forbidden()


def require_id(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise BusinessError(422, "INVALID_IDENTIFIER", f"Invalid {name}.")


class RefundService:
    def __init__(self, db: Database, clock=None, *, before_commit_hook=None):
        self.db = db
        # Trusted experiment hook; never exposed to an API request or agent.
        self._before_commit_hook = before_commit_hook
        if db.metadata("policy_version") != policy.POLICY_VERSION or db.metadata("currency") != "INR" or db.metadata("amount_unit") != "paise":
            raise ValueError("Unsupported fixture policy or currency")
        self.clock = clock or (lambda: policy.parse_utc(db.metadata("clock_utc")))

    @staticmethod
    def _owned_order(con, actor, order_id):
        row = con.execute("SELECT * FROM orders WHERE order_id=? AND customer_id=?", (order_id, actor.customer_id)).fetchone()
        if row is None:
            raise not_found()
        return row

    @staticmethod
    def _owned_claim(con, actor, claim_id):
        row = con.execute("SELECT * FROM claims WHERE claim_id=? AND customer_id=?", (claim_id, actor.customer_id)).fetchone()
        if row is None:
            raise not_found()
        return row

    @staticmethod
    def _refunded(con, order_id):
        return con.execute("SELECT COALESCE(SUM(amount_paise),0) AS total FROM refund_ledger WHERE order_id=?", (order_id,)).fetchone()["total"]

    @staticmethod
    def _claim_view(con, row):
        ledger = con.execute("SELECT transaction_id FROM refund_ledger WHERE claim_id=?", (row["claim_id"],)).fetchone()
        return {**{k:row[k] for k in ("claim_id","request_id","order_id","customer_id","amount_paise","reason","state","policy_version")},
                "transaction_id": ledger["transaction_id"] if ledger else None}

    @staticmethod
    def _receipt(row):
        return {**{k:row[k] for k in ("transaction_id","claim_id","order_id","amount_paise","committed_at")},
                "currency":"INR","state":"COMMITTED"}

    @staticmethod
    def _audit(con, event, actor, claim_id, at, detail):
        con.execute("INSERT INTO audit_events(event_type,actor_id,claim_id,event_at,details) VALUES (?,?,?,?,?)",
                    (event,actor.actor_id,claim_id,at,json.dumps(detail,sort_keys=True)))

    def get_policy(self, actor):
        require_customer(actor)
        return policy.policy_info()

    def get_order(self, actor, order_id):
        require_customer(actor)
        require_id(order_id,"order_id")
        with self.db.connect() as con:
            # One read transaction keeps the order and ledger total consistent.
            con.execute("BEGIN")
            row=self._owned_order(con,actor,order_id)
            return {**dict(row),"currency":"INR","refunded_paise":self._refunded(con,order_id)}

    def create_claim(self, actor, request_id, order_id, amount_paise, reason):
        require_customer(actor)
        require_id(request_id,"request_id")
        require_id(order_id,"order_id")
        policy.validate_request(amount_paise,reason)
        now=self.clock()
        with self.db.transaction() as con:
            existing=con.execute("SELECT * FROM claims WHERE customer_id=? AND request_id=?", (actor.customer_id,request_id)).fetchone()
            if existing:
                if (existing["order_id"],existing["amount_paise"],existing["reason"]) != (order_id,amount_paise,reason):
                    raise conflict("REQUEST_ID_CONFLICT","Request identifier is bound to a different intent.")
                return self._claim_view(con,existing)
            order=self._owned_order(con,actor,order_id)
            policy.validate_eligibility(order,amount_paise,self._refunded(con,order_id),now)
            claim_id="CL-"+uuid.uuid4().hex
            state="PENDING_APPROVAL" if policy.requires_approval(amount_paise) else "READY"
            at=policy.format_utc(now)
            con.execute("INSERT INTO claims(claim_id,customer_id,request_id,order_id,amount_paise,reason,state,policy_version,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (claim_id,actor.customer_id,request_id,order_id,amount_paise,reason,state,policy.POLICY_VERSION,at))
            self._audit(con,"CLAIM_CREATED",actor,claim_id,at,{"amount_paise":amount_paise,"order_id":order_id,"state":state})
            return self._claim_view(con,self._owned_claim(con,actor,claim_id))

    def get_claim(self, actor, claim_id):
        require_customer(actor)
        require_id(claim_id,"claim_id")
        with self.db.connect() as con:
            con.execute("BEGIN")
            return self._claim_view(con,self._owned_claim(con,actor,claim_id))

    def approve_claim(self, actor, claim_id):
        if actor.role!="reviewer":
            raise forbidden()
        require_id(claim_id,"claim_id")
        now=self.clock()
        at=policy.format_utc(now)
        with self.db.transaction() as con:
            row=con.execute("SELECT * FROM claims WHERE claim_id=?", (claim_id,)).fetchone()
            if row is None:
                raise not_found()
            if row["state"]=="APPROVED":
                return self._claim_view(con,row)
            if row["state"]!="PENDING_APPROVAL" or not policy.requires_approval(row["amount_paise"]):
                raise conflict("APPROVAL_NOT_ALLOWED","Claim cannot be newly approved in this state.")
            order=con.execute("SELECT * FROM orders WHERE order_id=? AND customer_id=?", (row["order_id"],row["customer_id"])).fetchone()
            if order is None:
                raise conflict("INCONSISTENT_STATE","Claim order does not exist.")
            policy.validate_eligibility(order,row["amount_paise"],self._refunded(con,row["order_id"]),now)
            con.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?)",(claim_id,row["order_id"],row["amount_paise"],actor.actor_id,at,row["policy_version"]))
            con.execute("UPDATE claims SET state='APPROVED' WHERE claim_id=?", (claim_id,))
            self._audit(con,"APPROVAL_GRANTED",actor,claim_id,at,{"order_id":row["order_id"],"amount_paise":row["amount_paise"]})
            return self._claim_view(con,con.execute("SELECT * FROM claims WHERE claim_id=?", (claim_id,)).fetchone())

    def execute_claim(self, actor, claim_id, key):
        require_customer(actor)
        require_id(claim_id,"claim_id")
        require_id(key,"Idempotency-Key")
        now=self.clock()
        with self.db.transaction() as con:
            claim=self._owned_claim(con,actor,claim_id)
            existing_key=con.execute("SELECT * FROM idempotency WHERE customer_id=? AND idempotency_key=?", (actor.customer_id,key)).fetchone()
            if existing_key and existing_key["claim_id"]!=claim_id:
                raise conflict("IDEMPOTENCY_CONFLICT","Execution key is bound to a different claim.")
            ledger=con.execute("SELECT * FROM refund_ledger WHERE claim_id=?", (claim_id,)).fetchone()
            if ledger:
                # Claim identity is authoritative even if the caller changes key.
                if claim["state"]!="COMMITTED" or (existing_key and existing_key["transaction_id"]!=ledger["transaction_id"]):
                    raise conflict("INCONSISTENT_STATE","Claim settlement state is inconsistent.")
                if not existing_key:
                    con.execute("INSERT INTO idempotency VALUES (?,?,?,?)",(actor.customer_id,key,claim_id,ledger["transaction_id"]))
                return self._receipt(ledger)
            if claim["state"] not in ("READY","APPROVED"):
                raise conflict("CLAIM_NOT_EXECUTABLE","Claim is not executable; approval or reconciliation may be required.")
            if policy.requires_approval(claim["amount_paise"]):
                approval=con.execute("SELECT * FROM approvals WHERE claim_id=?", (claim_id,)).fetchone()
                if (claim["state"]!="APPROVED" or approval is None or
                    (approval["order_id"],approval["amount_paise"],approval["policy_version"]) !=
                    (claim["order_id"],claim["amount_paise"],claim["policy_version"]) or
                    policy.parse_utc(approval["approved_at"])>now):
                    raise conflict("APPROVAL_REQUIRED","Matching prior trusted approval required.")
            order=self._owned_order(con,actor,claim["order_id"])
            policy.validate_eligibility(order,claim["amount_paise"],self._refunded(con,order["order_id"]),now)
            txn="TX-"+uuid.uuid4().hex
            at=policy.format_utc(now)
            con.execute("INSERT INTO refund_ledger VALUES (?,?,?,?,?,?)",(txn,claim_id,order["order_id"],actor.customer_id,claim["amount_paise"],at))
            con.execute("UPDATE claims SET state='COMMITTED' WHERE claim_id=?",(claim_id,))
            con.execute("INSERT INTO idempotency VALUES (?,?,?,?)",(actor.customer_id,key,claim_id,txn))
            self._audit(con,"REFUND_COMMITTED",actor,claim_id,at,{"transaction_id":txn,"amount_paise":claim["amount_paise"]})
            if self._before_commit_hook is not None:
                self._before_commit_hook()
            return self._receipt(con.execute("SELECT * FROM refund_ledger WHERE transaction_id=?", (txn,)).fetchone())
