"""The fictional, fixed P-REFUND-1.0 business rules."""
from datetime import datetime, timedelta, timezone

from .errors import BusinessError, conflict

POLICY_VERSION = "P-REFUND-1.0"
WINDOW_DAYS = 30
APPROVAL_ABOVE_PAISE = 500000
REASONS = ("DAMAGED", "WRONG_ITEM", "ITEM_MISSING")


def policy_info():
    return {
        "version": POLICY_VERSION,
        "currency": "INR",
        "window_days": WINDOW_DAYS,
        "approval_above_paise": APPROVAL_ABOVE_PAISE,
        "reasons": list(REASONS),
    }


def parse_utc(value: str) -> datetime:
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if d.tzinfo is None or d.utcoffset() != timedelta(0):
        raise ValueError("UTC timestamp required")
    return d


def format_utc(d: datetime) -> str:
    if d.tzinfo is None:
        raise ValueError("timezone-aware simulation clock required")
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def requires_approval(amount_paise: int) -> bool:
    return amount_paise > APPROVAL_ABOVE_PAISE


def validate_request(amount_paise: int, reason: str) -> None:
    if type(amount_paise) is not int or not 0 < amount_paise <= 2**63 - 1:
        raise BusinessError(422, "INVALID_AMOUNT", "Amount must be a positive integer in paise within supported range.")
    if reason not in REASONS:
        raise BusinessError(422, "INVALID_REASON", "Unsupported refund reason.")


def validate_eligibility(order, amount_paise: int, refunded_paise: int, now: datetime) -> None:
    if order["status"] != "DELIVERED" or not order["delivered_at"]:
        raise conflict("NOT_DELIVERED", "Order is not delivered.")
    delivery = parse_utc(order["delivered_at"])
    age = now - delivery
    if age < timedelta(0) or age > timedelta(days=WINDOW_DAYS):
        raise conflict("REFUND_WINDOW", "Order is outside the refund window.")
    if refunded_paise + amount_paise > order["paid_paise"]:
        raise conflict("INSUFFICIENT_BALANCE", "Refund exceeds the available paid balance.")
