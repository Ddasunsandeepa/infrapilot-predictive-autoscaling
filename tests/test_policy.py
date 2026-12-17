import unittest

from infrapilot.policy import moving_average, recommend


class CapacityTests(unittest.TestCase):
    def test_prepares_for_forecast(self):
        self.assertEqual(recommend(150, 650).replicas, 7)

    def test_actual_demand_protects_against_underprediction(self):
        self.assertEqual(recommend(650, 150).replicas, 7)

    def test_missing_forecast_uses_actual(self):
        result = recommend(250, None)
        self.assertEqual(result.replicas, 3)
        self.assertFalse(result.forecast_used)

    def test_bounds_and_saturation(self):
        self.assertEqual(recommend(0, 0).replicas, 1)
        result = recommend(1300, None)
        self.assertEqual(result.replicas, 12)
        self.assertEqual(result.required_replicas, 13)
        self.assertTrue(result.capacity_limited)

    def test_invalid_inputs(self):
        for value in [-1, float("nan"), float("inf")]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    recommend(value, None)
                with self.assertRaises(ValueError):
                    recommend(100, value)
        for options in [{"per_pod": 0}, {"minimum": 0}, {"maximum": 0},
                        {"minimum": 1.5}]:
            with self.assertRaises(ValueError):
                recommend(100, None, **options)

    def test_baseline_uses_recent_history(self):
        self.assertEqual(moving_average([999, 10, 20, 30], 3), 20)
        with self.assertRaises(ValueError):
            moving_average([])


if __name__ == "__main__":
    unittest.main()
