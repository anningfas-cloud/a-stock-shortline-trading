import unittest
from copy import deepcopy
from decision_card import decide, validate

CARD = dict(id="demo", symbol="EXAMPLE", scope="entry",
            published_at="2026-12-18T09:35:00+08:00",
            expires_at="2026-12-18T10:15:00+08:00", max_age_s=300,
            trigger=["frozen_setup", "reward"], veto={"broken": "个股弱"},
            on_trigger="值得试错")

def row(value, clock="10:00:00"):
    return dict(value=value, source="synthetic",
                event_time=f"2026-12-18T{clock}+08:00",
                available_at=f"2026-12-18T{clock}+08:00")

class DecisionCardTests(unittest.TestCase):
    def setUp(self):
        self.card = deepcopy(CARD)
        self.obs = dict(as_of="2026-12-18T10:01:00+08:00",
                        conditions=dict(frozen_setup=row(True), reward=row(True), broken=row(False)))

    def check(self):
        return decide(self.card, self.obs)

    def test_earned_action_is_explicit(self):
        self.assertEqual(self.check()["action"], "值得试错")

    def test_unknown_unrelated_filter_does_not_move_goalpost(self):
        self.obs["conditions"]["extra"] = row(False)
        self.assertEqual(self.check()["state"], "已触发")

    def test_known_failed_trigger(self):
        self.obs["conditions"]["reward"] = row(False)
        self.assertEqual(self.check()["unmet"], ["reward"])

    def test_declared_veto_wins(self):
        self.obs["conditions"]["broken"] = row(True)
        self.assertEqual(self.check()["reason"], "个股弱")

    def test_missing_veto_is_not_assumed_clear(self):
        del self.obs["conditions"]["broken"]
        self.assertEqual(self.check()["state"], "无法确认")

    def test_no_future_or_stale_data(self):
        for clock in ("10:02:00", "09:55:59"):
            self.obs["conditions"]["reward"] = row(True, clock)
            self.assertEqual(self.check()["missing"], ["reward"])

    def test_expired_does_not_reopen(self):
        self.obs["as_of"] = "2026-12-18T10:15:01+08:00"
        self.assertEqual(self.check()["state"], "已到期")

    def test_market_trigger_cannot_create_entry(self):
        self.card["scope"] = "market"
        with self.assertRaises(ValueError):
            validate(self.card)

if __name__ == "__main__":
    unittest.main()
