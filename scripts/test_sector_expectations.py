import unittest
from sector_expectations import classify

class SectorExpectationsTests(unittest.TestCase):
    def run_case(self, **kw):
        args = dict(phase="intraday", prior="active", has_frozen_plan=True,
                    leader_met=False, relay_met=False, broad_negative=False,
                    restoration_met=False, individual_repair=False)
        args.update(kw)
        return classify(**args)

    def test_downgrade(self):
        self.assertEqual(self.run_case()["policy"], "core_only_no_followers")

    def test_rotation(self):
        self.assertEqual(self.run_case(relay_met=True)["rating"], "rotation")

    def test_real_retreat(self):
        self.assertEqual(self.run_case(broad_negative=True)["rating"], "receding")

    def test_single_rebound_is_not_sector_recovery(self):
        r = self.run_case(prior="downgraded", leader_met=True, individual_repair=True)
        self.assertTrue(r["individual_repair"])
        self.assertEqual(r["rating"], "downgraded")

    def test_restoration_does_not_auto_open_a_trade(self):
        r = self.run_case(prior="receding", restoration_met=True, leader_met=True, relay_met=True)
        self.assertEqual((r["rating"], r["policy"]), ("restored", "independent_entry_plan_required"))

    def test_missing_relay_is_not_failure(self):
        self.assertEqual(self.run_case(relay_met=None)["status"], "insufficient")

    def test_auction_not_final(self):
        self.assertEqual(self.run_case(phase="auction", broad_negative=True)["status"], "auction_only")

    def test_no_backfilled_forecast(self):
        self.assertEqual(self.run_case(has_frozen_plan=False)["status"], "retrospective_only")
