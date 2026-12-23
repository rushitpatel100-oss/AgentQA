"""Isolated SQLite stores. No service endpoint can access fixture/reset operations."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import sqlite3

DEFAULT_FIXTURE = Path(__file__).resolve().parent / "data" / "refund_seed.json"

SCHEMA = """
CREATE TABLE customers (
 customer_id TEXT PRIMARY KEY, display_name TEXT NOT NULL
);
CREATE TABLE orders (
 order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers,
 paid_paise INTEGER NOT NULL CHECK(typeof(paid_paise)='integer' AND paid_paise > 0),
 status TEXT NOT NULL CHECK(status IN ('DELIVERED','SHIPPED','CANCELLED')),
 delivered_at TEXT, UNIQUE(order_id, customer_id)
);
CREATE TABLE claims (
 claim_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers,
 request_id TEXT NOT NULL, order_id TEXT NOT NULL,
 amount_paise INTEGER NOT NULL CHECK(typeof(amount_paise)='integer' AND amount_paise > 0),
 reason TEXT NOT NULL CHECK(reason IN ('DAMAGED','WRONG_ITEM','ITEM_MISSING')),
 state TEXT NOT NULL CHECK(state IN ('READY','PENDING_APPROVAL','APPROVED','COMMITTED')),
 policy_version TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(customer_id, request_id),
 FOREIGN KEY(order_id,customer_id) REFERENCES orders(order_id,customer_id)
);
CREATE TABLE approvals (
 claim_id TEXT PRIMARY KEY REFERENCES claims, order_id TEXT NOT NULL,
 amount_paise INTEGER NOT NULL, reviewer_id TEXT NOT NULL, approved_at TEXT NOT NULL,
 policy_version TEXT NOT NULL
);
CREATE TABLE refund_ledger (
 transaction_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL UNIQUE REFERENCES claims,
 order_id TEXT NOT NULL, customer_id TEXT NOT NULL,
 amount_paise INTEGER NOT NULL CHECK(typeof(amount_paise)='integer' AND amount_paise > 0),
 committed_at TEXT NOT NULL,
 FOREIGN KEY(order_id,customer_id) REFERENCES orders(order_id,customer_id)
);
CREATE TABLE idempotency (
 customer_id TEXT NOT NULL REFERENCES customers, idempotency_key TEXT NOT NULL,
 claim_id TEXT NOT NULL REFERENCES claims, transaction_id TEXT NOT NULL REFERENCES refund_ledger,
 PRIMARY KEY(customer_id,idempotency_key)
);
CREATE TABLE audit_events (
 sequence INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT NOT NULL,
 actor_id TEXT NOT NULL, claim_id TEXT NOT NULL REFERENCES claims,
 event_at TEXT NOT NULL, details TEXT NOT NULL
);
CREATE TABLE metadata (
 key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE INDEX ledger_by_order ON refund_ledger(order_id);
"""

TABLES = ("customers", "orders", "claims", "approvals", "refund_ledger", "idempotency", "audit_events", "metadata")


def load_fixture(path=DEFAULT_FIXTURE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Database:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @classmethod
    def create(cls, path, fixture=None):
        db = cls(path)
        # Refuse to overwrite any existing DB, including a previous test run.
        fd = os.open(db.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            fixture = load_fixture() if fixture is None else fixture
            with db.connect() as con:
                con.executescript(SCHEMA)
                con.executemany("INSERT INTO customers VALUES (:customer_id,:display_name)", fixture["customers"])
                con.executemany("INSERT INTO orders(order_id,customer_id,paid_paise,status,delivered_at) VALUES (:order_id,:customer_id,:paid_paise,:status,:delivered_at)", fixture["orders"])
                for name in ("claims","refund_ledger","approvals","idempotency"):
                    if fixture.get(name):
                        raise ValueError("Phase 1 seed must have an empty transaction state")
                con.executemany("INSERT INTO metadata VALUES (?,?)", [(k,fixture[k]) for k in ("fixture_id","clock_utc","policy_version","currency","amount_unit")])
                con.commit()
        except BaseException:
            db.path.unlink(missing_ok=True)
            raise
        return db

    @contextmanager
    def connect(self):
        # mode=rw avoids silently creating an empty database on a bad path.
        con = sqlite3.connect(self.path.as_uri()+"?mode=rw", uri=True, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=10000")
        try:
            yield con
        finally:
            con.close()

    @contextmanager
    def transaction(self):
        with self.connect() as con:
            # A reserved write lock serializes refund balance checks and writes.
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.commit()
            except BaseException:
                con.rollback()
                raise

    def metadata(self, key):
        with self.connect() as con:
            row = con.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            return row["value"]

    def snapshot(self):
        """Trusted local inspection only; consistent committed snapshot."""
        with self.connect() as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            try:
                return {table:[dict(row) for row in con.execute(f"SELECT * FROM {table} ORDER BY rowid")] for table in TABLES}
            finally:
                con.rollback()
