"""Calibration acceptance cannot confuse requested rate with achieved traffic."""
import unittest

from scripts.verification.calibrate_capacity import evaluate


class CalibrationTests(unittest.TestCase):
    def result(self, success=100, rejected=0, latency=.5):
        return {"scheduler": {"scheduled": success+rejected, "emitted": success,
                              "active_seconds": 10, "records_complete": True,
                              "cancelled": False, "record_limit_reached": False},
                "requests": [{"outcome": "success", "latency_seconds": latency} for _ in range(success)]
                + [{"outcome": "generator_late", "latency_seconds": None} for _ in range(rejected)]}

    def test_measured_stage_meets_explicit_latency_and_rate_limits(self):
        result = evaluate(self.result(), 10)
        self.assertTrue(result["passes"])
        self.assertEqual(result["achieved_emitted_rps"], 10)
        self.assertEqual(result["p95_seconds"], .5)

    def test_requested_rate_does_not_hide_generator_rejections(self):
        result = evaluate(self.result(success=90, rejected=10), 10)
        self.assertFalse(result["passes"])
        self.assertEqual(result["achieved_emitted_rps"], 9)
        self.assertEqual(result["error_ratio"], .1)

    def test_incomplete_or_cancelled_records_cannot_pass(self):
        for field in ("records_complete", "cancelled", "record_limit_reached"):
            result = self.result()
            result["scheduler"][field] = field != "records_complete"
            self.assertFalse(evaluate(result, 10)["passes"])

    def test_missing_latency_is_unknown_and_does_not_pass(self):
        result = evaluate(self.result(latency=None), 10)
        self.assertIsNone(result["p95_seconds"])
        self.assertFalse(result["passes"])


if __name__ == "__main__":
    unittest.main()
