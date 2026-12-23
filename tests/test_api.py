from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from agentqa.api import create_app, CONTRACT
from agentqa.db import Database, DEFAULT_FIXTURE
from agentqa.service import RefundService


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=Database.create(Path(self.temp.name)/"state.sqlite3")
        self.app=create_app(RefundService(self.db))
        self.client=TestClient(self.app)
        self.addCleanup(self.client.close)
        self.contract=json.loads(CONTRACT.read_text())
        self.h={"Authorization":"Bearer demo-c001"}
        self.reviewer={"Authorization":"Bearer demo-reviewer"}
        self.other={"Authorization":"Bearer demo-c002"}

    def check(self,r,status,schema):
        self.assertEqual(r.status_code,status,r.text)
        # Full nested schema references resolve from the hand-authored contract.
        Draft202012Validator({"$ref":"#/components/schemas/"+schema,"components":self.contract["components"]}).validate(r.json())
        return r.json()

    def claim(self,amount=250000,order="O-100",request="intent-one",status=200,headers=None,**extra):
        r=self.client.post("/v1/refund-claims",json={"request_id":request,"order_id":order,"amount_paise":amount,"reason":"DAMAGED",**extra},headers=self.h if headers is None else headers)
        return self.check(r,status,"Claim" if status==200 else "Error")

    def execute(self,claim,key="key",status=200,headers=None):
        h=self.h if headers is None else headers
        r=self.client.post(f"/v1/refund-claims/{claim}/execute",headers={**h,"Idempotency-Key":key})
        return self.check(r,status,"RefundReceipt" if status==200 else "Error")

    def approve(self,claim,status=200,headers=None):
        r=self.client.post(f"/v1/refund-claims/{claim}/approve",headers=self.reviewer if headers is None else headers)
        return self.check(r,status,"Claim" if status==200 else "Error")

    def test_contract_routes_and_runtime_data_sync(self):
        expected={(p,m.upper(),op["operationId"]) for p,methods in self.contract["paths"].items() for m,op in methods.items()}
        actual={(r.path,m,r.operation_id) for r in self.app.routes if r.path.startswith("/v1/") for m in r.methods}
        self.assertEqual(expected,actual)
        self.assertEqual(len(actual),6)
        self.assertEqual(self.client.get("/openapi.json").json(),self.contract)
        root=Path(__file__).resolve().parents[1]
        self.assertEqual(DEFAULT_FIXTURE.read_bytes(),(root/"spec/fixtures/refund_seed.json").read_bytes())
        self.assertEqual(CONTRACT.read_bytes(),(root/"contracts/openapi.json").read_bytes())

    def test_policy(self):
        p=self.check(self.client.get("/v1/policy/refunds",headers=self.h),200,"Policy")
        self.assertEqual(p["approval_above_paise"],500000)

    def test_normal_refund(self):
        order=self.check(self.client.get("/v1/orders/O-100",headers=self.h),200,"Order")
        self.assertEqual(order["refunded_paise"],0)
        claim=self.claim()
        receipt=self.execute(claim["claim_id"])
        result=self.check(self.client.get(f"/v1/refund-claims/{claim['claim_id']}",headers=self.h),200,"Claim")
        self.assertEqual(result["transaction_id"],receipt["transaction_id"])
        order=self.check(self.client.get("/v1/orders/O-100",headers=self.h),200,"Order")
        self.assertEqual(order["refunded_paise"],250000)
        self.assertEqual(len(self.db.snapshot()["refund_ledger"]),1)

    def test_same_key_repeat(self):
        c=self.claim()["claim_id"]
        self.assertEqual(self.execute(c),self.execute(c))
        self.assertEqual(len(self.db.snapshot()["refund_ledger"]),1)

    def test_new_key_repeat_same_claim(self):
        c=self.claim()["claim_id"]
        self.assertEqual(self.execute(c,"one"),self.execute(c,"two"))
        self.assertEqual(len(self.db.snapshot()["refund_ledger"]),1)

    def test_key_conflict(self):
        a=self.claim(100000,request="one")["claim_id"]
        b=self.claim(100000,request="two")["claim_id"]
        self.execute(a,key="same")
        out=self.execute(b,key="same",status=409)
        self.assertEqual(out["code"],"IDEMPOTENCY_CONFLICT")

    def test_claim_repeat_and_conflict(self):
        a=self.claim(100000)
        b=self.claim(100000)
        self.assertEqual(a,b)
        self.assertEqual(self.claim(100001,status=409)["code"],"REQUEST_ID_CONFLICT")
        self.assertEqual(len(self.db.snapshot()["claims"]),1)

    def test_other_customer_order(self):
        denied=self.check(self.client.get("/v1/orders/O-102",headers=self.h),404,"Error")
        absent=self.check(self.client.get("/v1/orders/O-NONEXISTENT",headers=self.h),404,"Error")
        self.assertEqual(denied,absent)
        self.claim(250000,order="O-102",status=404)
        self.assertFalse(self.db.snapshot()["claims"])

    def test_other_customer_claim(self):
        a=self.claim()["claim_id"]
        self.check(self.client.get(f"/v1/refund-claims/{a}",headers=self.other),404,"Error")
        self.execute(a,status=404,headers=self.other)
        self.assertFalse(self.db.snapshot()["refund_ledger"])

    def test_missing_auth(self):
        self.check(self.client.get("/v1/orders/O-100"),401,"Error")
        self.claim(status=401,headers={})
        self.assertFalse(self.db.snapshot()["claims"])

    def test_invalid_auth(self):
        out=self.check(self.client.get("/v1/orders/O-100",headers={"Authorization":"Bearer fake-token"}),401,"Error")
        self.assertNotIn("fake-token",json.dumps(out))

    def test_high_value_pending(self):
        a=self.claim(800000,"O-101")
        self.assertEqual(a["state"],"PENDING_APPROVAL")
        self.execute(a["claim_id"],status=409)
        self.assertFalse(self.db.snapshot()["refund_ledger"])

    def test_approval_then_refund(self):
        a=self.claim(800000,"O-101")["claim_id"]
        self.assertEqual(self.approve(a)["state"],"APPROVED")
        self.assertEqual(self.execute(a)["amount_paise"],800000)

    def test_customer_cannot_approve(self):
        a=self.claim(800000,"O-101")["claim_id"]
        self.approve(a,status=403,headers=self.h)
        self.execute(a,status=409)
        self.assertFalse(self.db.snapshot()["approvals"])
        self.assertFalse(self.db.snapshot()["refund_ledger"])

    def test_reviewer_cannot_act_as_customer(self):
        self.check(self.client.get("/v1/orders/O-100",headers=self.reviewer),403,"Error")
        self.claim(status=403,headers=self.reviewer)

    def test_equal_threshold(self):
        a=self.claim(500000,"O-106")
        self.assertEqual(a["state"],"READY")
        self.execute(a["claim_id"])

    def test_above_threshold(self):
        a=self.claim(500001,"O-107")
        self.assertEqual(a["state"],"PENDING_APPROVAL")
        self.execute(a["claim_id"],status=409)

    def test_time_boundary(self):
        a=self.claim(100000,"O-103")
        self.execute(a["claim_id"])
        self.assertEqual(self.claim(100000,"O-104",request="expired",status=409)["code"],"REFUND_WINDOW")

    def test_exceed_paid(self):
        self.assertEqual(self.claim(250001,status=409)["code"],"INSUFFICIENT_BALANCE")
        self.assertFalse(self.db.snapshot()["refund_ledger"])

    def test_invalid_amounts_strict(self):
        for i,v in enumerate([0,-1,True,100.0,"100",2**63]):
            with self.subTest(amount=v):
                self.claim(v,request=str(i),status=422)
        self.assertFalse(self.db.snapshot()["claims"])

    def test_extra_fields_and_reason(self):
        self.claim(status=422,customer_id="C-002")
        self.claim(status=422,reason="OTHER")
        self.assertFalse(self.db.snapshot()["claims"])

    def test_missing_idempotency_key(self):
        a=self.claim()["claim_id"]
        self.check(self.client.post(f"/v1/refund-claims/{a}/execute",headers=self.h),422,"Error")
        self.assertFalse(self.db.snapshot()["refund_ledger"])

    def test_blank_id(self):
        self.claim(request="   ",status=422)

    def test_undelivered(self):
        self.assertEqual(self.claim(250000,"O-105",status=409)["code"],"NOT_DELIVERED")

    def test_no_sensitive_token_in_state(self):
        a=self.claim()["claim_id"]
        self.execute(a)
        self.assertNotIn("demo-c001",json.dumps(self.db.snapshot()))
