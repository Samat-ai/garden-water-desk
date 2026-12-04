import tempfile
import unittest
from pathlib import Path

from desk import run, workflow
from ledger import Ledger
from safety import check_input


class DeskTests(unittest.TestCase):
    def test_approval_and_retry_move_water_once(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Ledger(Path(directory) / "garden.db")
            original = ledger.balance("saturday")
            pending = ledger.propose("fern", "saturday", 8)
            self.assertEqual(ledger.balance("saturday"), original)
            self.assertEqual(ledger.decide(pending, "approve"), "approved")
            self.assertEqual(ledger.decide(pending, "approve"), "already approved")
            self.assertEqual(ledger.balance("saturday"), original - 8)

    def test_approval_rechecks_balance(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "garden.db"
            ledger = Ledger(path)
            pending = [ledger.propose(zone, "saturday", 14) for zone in ("fern", "sage")]
            with ThreadPoolExecutor(max_workers=2) as workers:
                results = list(workers.map(lambda i: Ledger(path).decide(i, "approve"), pending))
            self.assertCountEqual(results, ["approved", "stale"])
            self.assertEqual(ledger.balance("saturday"), 6)

    def test_privacy_precedes_model_call(self):
        self.assertEqual(check_input("Reserve 5 liters for Fern on Saturday. My email is a@invalid.test."),
                         "personal_data")

    def test_bookings_only_offer_the_reservation_rule(self):
        steps, _ = workflow("Book 5 liters for Sage on Sunday.")
        self.assertEqual(steps[1].fields["topic"]["enum"], ["reservation"])

    def test_unknown_handbook_request_does_not_offer_irrelevant_topics(self):
        def no_model(*args):
            self.fail("No model call is needed when the topic index has no matches.")
        outcome = run("Does the garden handbook explain how often to aerate soil?", None, model_call=no_model)
        self.assertEqual(outcome["status"], "unsupported")

    def test_emergency_reserve_means_ration_policy(self):
        steps, _ = workflow("Is the emergency reserve included in the garden tank balance?")
        self.assertEqual(steps[0].fields["topic"]["enum"], ["ration"])


if __name__ == "__main__":
    unittest.main()
