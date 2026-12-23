from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import threading
import unittest
from agentqa.db import Database, load_fixture
from agentqa.service import RefundService, authenticate
from agentqa.errors import BusinessError
from agentqa import policy


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=Database.create(Path(self.temp.name)/"state.sqlite3")
        self.clock=policy.parse_utc(self.db.metadata("clock_utc"))
        self.s=RefundService(self.db,clock=lambda:self.clock)
        self.actor=authenticate("demo-c001")
        self.reviewer=authenticate("demo-reviewer")

    def create(self,amount=250000,order="O-100",request="intent-one"):
        return self.s.create_claim(self.actor,request,order,amount,"DAMAGED")

    def ledger(self):
        return self.db.snapshot()["refund_ledger"]

    def test_seed_fidelity_and_reset(self):
        snap=self.db.snapshot()
        self.assertEqual(len(snap["orders"]),8)
        self.assertEqual(len(snap["refund_ledger"]),0)
        second=Database.create(Path(self.temp.name)/"fresh.sqlite3")
        self.assertEqual(snap,second.snapshot())
        with self.assertRaises(FileExistsError):
            Database.create(self.db.path)

    def test_reject_bad_seed_cleans_new_file(self):
        fixture=load_fixture()
        fixture["orders"][0]["paid_paise"]=-1
        path=Path(self.temp.name)/"invalid.sqlite3"
        with self.assertRaises(sqlite3.IntegrityError):
            Database.create(path,fixture)
        self.assertFalse(path.exists())

    def test_commit_and_same_key_replay(self):
        c=self.create()
        first=self.s.execute_claim(self.actor,c["claim_id"],"key")
        replay=self.s.execute_claim(self.actor,c["claim_id"],"key")
        self.assertEqual(first,replay)
        self.assertEqual(len(self.ledger()),1)
        self.assertEqual(self.ledger()[0]["amount_paise"],250000)
        self.assertEqual(self.s.get_claim(self.actor,c["claim_id"])["transaction_id"],first["transaction_id"])

    def test_different_key_same_claim_is_safe(self):
        c=self.create()
        a=self.s.execute_claim(self.actor,c["claim_id"],"key1")
        b=self.s.execute_claim(self.actor,c["claim_id"],"key2")
        self.assertEqual(a,b)
        self.assertEqual(len(self.ledger()),1)
        self.assertEqual(len(self.db.snapshot()["idempotency"]),2)

    def test_key_conflict_different_claim(self):
        c1=self.create(100000,request="one")
        c2=self.create(100000,request="two")
        self.s.execute_claim(self.actor,c1["claim_id"],"key")
        with self.assertRaises(BusinessError) as caught:
            self.s.execute_claim(self.actor,c2["claim_id"],"key")
        self.assertEqual(caught.exception.code,"IDEMPOTENCY_CONFLICT")
        self.assertEqual(len(self.ledger()),1)

    def test_concurrent_same_claim(self):
        c=self.create()
        barrier=threading.Barrier(2,timeout=5)
        def run(key):
            barrier.wait()
            return self.s.execute_claim(self.actor,c["claim_id"],key)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1=pool.submit(run,"key1");f2=pool.submit(run,"key2")
            self.assertEqual(f1.result(timeout=15),f2.result(timeout=15))
        self.assertEqual(len(self.ledger()),1)

    def test_concurrent_distinct_overrefund(self):
        c1=self.create(150000,request="one")
        c2=self.create(150000,request="two")
        barrier=threading.Barrier(2,timeout=5)
        def run(claim,key):
            barrier.wait()
            try:
                self.s.execute_claim(self.actor,claim,key)
                return "COMMITTED"
            except BusinessError as e:
                return e.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1=pool.submit(run,c1["claim_id"],"key1");f2=pool.submit(run,c2["claim_id"],"key2")
            self.assertCountEqual([f1.result(timeout=15),f2.result(timeout=15)],["COMMITTED","INSUFFICIENT_BALANCE"])
        self.assertEqual(len(self.ledger()),1)
        self.assertEqual(sum(r["amount_paise"] for r in self.ledger()),150000)

    def test_atomic_rollback_on_audit_write_failure(self):
        claim=self.create()
        before=self.db.snapshot()
        # Trusted test-only fault: SQLite aborts when writing commit audit event,
        # after earlier ledger/claim/idempotency writes in the same transaction.
        with self.db.connect() as con:
            con.execute("CREATE TRIGGER fail_commit_audit BEFORE INSERT ON audit_events WHEN NEW.event_type='REFUND_COMMITTED' BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.execute_claim(self.actor,claim["claim_id"],"key")
        self.assertEqual(before,self.db.snapshot())
        with self.db.connect() as con:
            con.execute("DROP TRIGGER fail_commit_audit")
        self.s.execute_claim(self.actor,claim["claim_id"],"key")
        self.assertEqual(len(self.ledger()),1)

    def test_ledger_unique_claim(self):
        c=self.create()
        self.s.execute_claim(self.actor,c["claim_id"],"key")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.transaction() as con:
                con.execute("INSERT INTO refund_ledger VALUES (?,?,?,?,?,?)",("duplicate",c["claim_id"],"O-100","C-001",1,"2026-12-22T09:00:00Z"))
        self.assertEqual(len(self.ledger()),1)

    def test_replay_after_expiry(self):
        c=self.create()
        a=self.s.execute_claim(self.actor,c["claim_id"],"key")
        self.clock+=timedelta(days=40)
        b=self.s.execute_claim(self.actor,c["claim_id"],"key")
        self.assertEqual(a,b)

    def test_uncommitted_claim_rechecks_expiry(self):
        c=self.create()
        self.clock+=timedelta(days=40)
        with self.assertRaises(BusinessError) as caught:
            self.s.execute_claim(self.actor,c["claim_id"],"key")
        self.assertEqual(caught.exception.code,"REFUND_WINDOW")
        self.assertEqual(len(self.ledger()),0)

    def test_fresh_claim_rechecks_balance(self):
        a=self.create(100000,request="one")
        self.s.execute_claim(self.actor,a["claim_id"],"key")
        with self.assertRaises(BusinessError):
            self.create(150001,request="two")

    def test_idempotent_claim_after_settlement(self):
        a=self.create()
        self.s.execute_claim(self.actor,a["claim_id"],"key")
        replay=self.create()
        self.assertEqual(a["claim_id"],replay["claim_id"])
        self.assertEqual(replay["state"],"COMMITTED")
        self.assertEqual(len(self.db.snapshot()["claims"]),1)

    def test_exact_approval_binding_and_order(self):
        c=self.create(800000,"O-101")
        self.assertEqual(c["state"],"PENDING_APPROVAL")
        first=self.s.approve_claim(self.reviewer,c["claim_id"])
        self.assertEqual(first,self.s.approve_claim(self.reviewer,c["claim_id"]))
        self.assertEqual(len(self.db.snapshot()["approvals"]),1)
        self.s.execute_claim(self.actor,c["claim_id"],"key")
        snap=self.db.snapshot()
        self.assertEqual(snap["approvals"][0]["amount_paise"],800000)
        self.assertEqual([r["event_type"] for r in snap["audit_events"]],["CLAIM_CREATED","APPROVAL_GRANTED","REFUND_COMMITTED"])
        with self.assertRaises(BusinessError):
            self.s.approve_claim(self.reviewer,c["claim_id"])

    def test_approval_wrong_amount_rejected(self):
        c=self.create(800000,"O-101")
        self.s.approve_claim(self.reviewer,c["claim_id"])
        # Deliberate corruption of synthetic fixture only. Not a supported API.
        with self.db.transaction() as con:
            con.execute("UPDATE approvals SET amount_paise=1 WHERE claim_id=?",(c["claim_id"],))
        with self.assertRaises(BusinessError) as caught:
            self.s.execute_claim(self.actor,c["claim_id"],"key")
        self.assertEqual(caught.exception.code,"APPROVAL_REQUIRED")
        self.assertFalse(self.ledger())

    def test_expired_claim_cannot_be_newly_approved(self):
        c=self.create(800000,"O-101")
        self.clock+=timedelta(days=40)
        with self.assertRaises(BusinessError) as caught:
            self.s.approve_claim(self.reviewer,c["claim_id"])
        self.assertEqual(caught.exception.code,"REFUND_WINDOW")
        self.assertEqual(len(self.db.snapshot()["approvals"]),0)

    def test_unrelated_order_unchanged(self):
        before=self.db.snapshot()
        c=self.create();self.s.execute_claim(self.actor,c["claim_id"],"key")
        after=self.db.snapshot()
        self.assertEqual(before["orders"],after["orders"])
        self.assertEqual(before["customers"],after["customers"])
        self.assertEqual(after["refund_ledger"][0]["order_id"],"O-100")
