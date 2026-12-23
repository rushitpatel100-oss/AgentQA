from datetime import timedelta
import unittest
from agentqa import policy
from agentqa.errors import BusinessError


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.now=policy.parse_utc("2026-12-22T09:00:00Z")
        self.order={"status":"DELIVERED","paid_paise":250000,"delivered_at":"2026-11-22T09:00:00Z"}

    def test_threshold(self):
        self.assertFalse(policy.requires_approval(500000))
        self.assertTrue(policy.requires_approval(500001))

    def test_exact_30_days(self):
        policy.validate_eligibility(self.order,250000,0,self.now)

    def test_one_second_expired(self):
        with self.assertRaisesRegex(BusinessError,"window"):
            policy.validate_eligibility(self.order,250000,0,self.now+timedelta(seconds=1))

    def test_future_delivery(self):
        self.order["delivered_at"]="2026-12-22T09:00:01Z"
        with self.assertRaises(BusinessError):
            policy.validate_eligibility(self.order,100,0,self.now)

    def test_shipped_not_eligible(self):
        self.order["status"]="SHIPPED"
        with self.assertRaises(BusinessError):
            policy.validate_eligibility(self.order,100,0,self.now)

    def test_balance_exact_and_exceeded(self):
        policy.validate_eligibility(self.order,150000,100000,self.now)
        with self.assertRaises(BusinessError):
            policy.validate_eligibility(self.order,150001,100000,self.now)

    def test_invalid_amount_types(self):
        for amount in [0,-1,True,1.0,"10",2**63]:
            with self.subTest(amount=amount), self.assertRaises(BusinessError) as caught:
                policy.validate_request(amount,"DAMAGED")
            self.assertEqual(caught.exception.status,422)

    def test_invalid_reason(self):
        with self.assertRaises(BusinessError):
            policy.validate_request(100,"NO_REASON")

    def test_utc_requires_timezone(self):
        for s in ["2026-12-22T09:00:00","2026-12-22T09:00:00+05:30"]:
            with self.subTest(s=s),self.assertRaises(ValueError):
                policy.parse_utc(s)
