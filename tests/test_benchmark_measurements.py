"""Regression checks for benchmark units, boundaries, and missing observations."""
import importlib.util
from pathlib import Path
import unittest
import tempfile
import json
import csv

SPEC = importlib.util.spec_from_file_location("benchmark_summary", Path(__file__).resolve().parents[1] / "scripts/verification/summarize-experiment.py")
REPORT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REPORT)


class MeasurementTests(unittest.TestCase):
    def test_three_replicas_for_one_hour_is_three_pod_hours(self):
        points = [{"timestamp": 0, "pods": 3}, {"timestamp": 3600, "pods": 3}]
        result = REPORT.integrate_window(points, "pods", 0, 3600, maximum_gap_seconds=3600)
        self.assertEqual(result["full_window_integral_value_seconds"] / 3600, 3)
        self.assertEqual(result["coverage_fraction"], 1)

    def test_window_clips_interpolated_boundaries(self):
        points = [{"timestamp": 0, "pods": 0}, {"timestamp": 10, "pods": 10}]
        result = REPORT.integrate_window(points, "pods", 2, 8)
        self.assertEqual(result["full_window_integral_value_seconds"], 30)

    def test_missing_sample_is_unknown_not_zero_or_bridge(self):
        points = [{"timestamp": 0, "pods": 3}, {"timestamp": 5, "pods": None}, {"timestamp": 10, "pods": 3}]
        result = REPORT.integrate_window(points, "pods", 0, 10)
        self.assertIsNone(result["full_window_integral_value_seconds"])
        self.assertIsNone(result["observed_integral_value_seconds"])
        self.assertEqual(result["coverage_fraction"], 0)

    def test_long_gap_and_unobserved_boundary_are_not_extrapolated(self):
        result = REPORT.integrate_window([{"timestamp": 5, "pods": 2}, {"timestamp": 10, "pods": 2}, {"timestamp": 40, "pods": 2}], "pods", 0, 40)
        self.assertEqual(result["observed_integral_value_seconds"], 10)
        self.assertEqual(result["covered_seconds"], 5)
        self.assertIsNone(result["full_window_integral_value_seconds"])

    def test_duplicates_and_reversed_timestamps_rejected(self):
        for times in ([0, 0], [5, 0]):
            with self.assertRaises(ValueError):
                REPORT.integrate_window([{"timestamp": t, "pods": 1} for t in times], "pods", 0, 10)

    def test_nonfinite_and_malformed_measurements_are_unknown(self):
        for value in ("NaN", "Infinity", "oops", "", None):
            self.assertIsNone(REPORT.number({"pods": value}, "pods"))

    def test_latency_percentile_nearest_rank_units(self):
        self.assertEqual(REPORT.percentile([.1, .2, .3, .4], .95) * 1000, 400)

    def test_phase2_exact_window_and_memory_units(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            trial = folder / "fixed-r1"
            trial.mkdir()
            config = {"run_id": "test", "status": "completed", "arguments": {"capacity_per_pod": 10, "peak_rps": 20, "sample_seconds": 5},
                      "trials": [{"trial_id": "fixed-r1", "mode": "fixed", "repetition": 1, "status": "completed", "measurement_start": 100, "measurement_end": 110}]}
            rows = [{"timestamp": t, "total_replicas": 3, "namespace_cpu_cores": .5, "namespace_memory_bytes": 1048576} for t in [100, 105, 110]]
            with (trial / "measurements.csv").open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0]); writer.writeheader(); writer.writerows(rows)
            (trial / "profile-load.json").write_text(json.dumps({"started_at": 100, "offered_ended_at": 110, "ended_at": 110,
                "scheduler": {"scheduled": 1, "emitted": 1, "records_complete": True, "outcomes": {}},
                "profile": [{"scheduled_rps": 1}], "requests": [{"latency_seconds": .2, "outcome": "success"}]}))
            summary, _ = REPORT.summarize_phase2(folder, config)
            measured = summary["trials"][0]
            self.assertAlmostEqual(measured["full_window_pod_hours"], 30/3600)
            self.assertEqual(measured["time_weighted_mean_namespace_memory_mib"], 1)
            self.assertEqual(measured["time_weighted_mean_namespace_cpu_cores"], .5)
            self.assertEqual(measured["p95_ms"], 200)
            self.assertEqual(measured["achieved_attempt_rps"], .1)

    def test_forecast_uses_explicit_target_and_raw_rejected_prediction(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary); trial = folder / "hybrid-r1"; trial.mkdir()
            config = {"run_id": "target-test", "status": "completed", "arguments": {"capacity_per_pod": 8, "peak_rps": 10, "sample_seconds": 5},
                      "trials": [{"trial_id": "hybrid-r1", "mode": "hybrid", "repetition": 1, "status": "completed", "measurement_start": 100, "measurement_end": 125}]}
            rows = [{"timestamp": t, "total_replicas": 1, "namespace_cpu_cores": .1, "namespace_memory_bytes": 1048576,
                     "actual_rps": 10, "forecast_generated_at": 100, "forecast_target_at": 120,
                     "raw_forecast_rps": 5, "forecast_rps": None, "horizon_seconds": 30} for t in range(100, 126, 5)]
            with (trial / "measurements.csv").open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0]); writer.writeheader(); writer.writerows(rows)
            result = {"started_at": 100, "offered_ended_at": 110, "ended_at": 111,
                      "scheduler": {"scheduled": 1, "emitted": 1, "records_complete": True, "outcomes": {}},
                      "profile": [{"scheduled_rps": 1}], "requests": [{"latency_seconds": .5, "outcome": "success"}]}
            (trial / "profile-load.json").write_text(json.dumps(result))
            summary, _ = REPORT.summarize_phase2(folder, config)
            measured = summary["trials"][0]
            self.assertEqual(measured["forecast_pairs"], 1)
            self.assertEqual(measured["approximate_forecast_mae_rps"], 5)
            self.assertEqual(measured["approximate_forecast_bias_rps"], -5)
            # gen+horizon=130 is outside this window; using it would lose the pair.

    def test_capacity_shortage_episodes_use_ready_replicas_and_skip_gaps(self):
        rows = [{"timestamp": t, "actual_rps": d, "available_replicas": r} for t, d, r in [
            (0, 10, 1), (5, 30, 1), (10, 30, 1), (15, 30, 2), (20, 10, 2), (25, 10, 2),
            (100, 30, 1), (105, 30, 2)]]
        result = REPORT.capacity_episodes(rows, 17, 0, 105, maximum_gap_seconds=12.5)
        # 30 RPS needs 2 pods at 17 RPS/pod: short t=5..15 (10 s) and t=100..105 (5 s).
        # The 25->100 interval exceeds the gap limit and is skipped, not bridged.
        self.assertEqual(result["seconds_ready_capacity_below_demand"], 15)
        self.assertEqual(result["shortage_episodes"], 2)
        self.assertEqual(result["max_shortage_episode_seconds"], 10)
        self.assertEqual(result["unserved_demand_request_seconds_at_capacity"], 13 * 15)
        # 2 ready while 10 RPS needs 1: one excess replica for t=20..25 only.
        self.assertAlmostEqual(result["excess_replica_hours_above_need"], 5 / 3600)
        self.assertEqual(result["covered_seconds"], 30)


if __name__ == "__main__":
    unittest.main()
