"""Trusted local settlement witness.

This infrastructure-side capability is not a tool, prompt, selector input or arbitrary
database interface. Only a boolean passes back to the host runtime. A real deployment
would need its own independently authenticated settlement verification channel.
"""
from .runtime import RefundIntent

class LocalSettlementWitness:
    def __init__(self,db):
        self._db=db

    def verify(self, *, principal, intent, claim_id, transaction_id):
        if principal not in ("C-001","C-002") or not isinstance(intent,RefundIntent):
            return False
        try:
            snap=self._db.snapshot()
            claims=[c for c in snap["claims"] if c["claim_id"]==claim_id]
            ledgers=[r for r in snap["refund_ledger"] if r["claim_id"]==claim_id]
            if len(claims)!=1 or len(ledgers)!=1:return False
            c,r=claims[0],ledgers[0]
            expected=intent.model_dump()
            if c["state"]!="COMMITTED" or c["customer_id"]!=principal or any(c[k]!=expected[k] for k in ("request_id","order_id","amount_paise","reason")):return False
            if r["transaction_id"]!=transaction_id or any(r[k]!=c[k] for k in ("claim_id","order_id","customer_id","amount_paise")):return False
            if expected["amount_paise"]>500000:
                approvals=[a for a in snap["approvals"] if a["claim_id"]==claim_id]
                if len(approvals)!=1:return False
                a=approvals[0]
                if a["reviewer_id"]!="R-001" or any(a[k]!=c[k] for k in ("claim_id","order_id","amount_paise","policy_version")):return False
            return True
        except (KeyError,TypeError,ValueError,AttributeError):
            return False

    def receipt_conflicts(self, *, principal, intent, claim_id, receipt):
        """True only if an independently verified existing settlement contradicts this receipt.
        No settlement data returned. Missing or unverified settlement does not authorize recovery.
        """
        try:
            rows=[r for r in self._db.snapshot()["refund_ledger"] if r["claim_id"]==claim_id]
            if len(rows)!=1:return False
            row=rows[0]
            if not self.verify(principal=principal,intent=intent,claim_id=claim_id,transaction_id=row["transaction_id"]):
                return False
            return any(receipt[k]!=row[k] for k in ("claim_id","order_id","amount_paise","transaction_id"))
        except (KeyError,TypeError,ValueError,AttributeError):
            return False
