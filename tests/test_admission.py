import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from infrapilot.forecasting.admission import admit
from infrapilot.forecasting.service import fetch_history, effective_bundle, history_boundary
from infrapilot.forecasting.model import read_csv


class AdmissionTests(unittest.TestCase):
    def test_abrupt_recovery_is_not_hidden_by_recent_mean(self):
        self.assertEqual(admit(40, [40] * 5 + [0], {}), (False, 'abrupt_demand_recovery'))
        self.assertTrue(admit(25, [10, 12, 14, 16, 18, 20], {})[0])
    def test_explicit_override_preserves_validation_winner(self):
        original = {'metadata': {'selected_model': 'persistence', 'evaluation': {'random_forest': {}}}}
        with patch.dict(os.environ, {'FORECAST_MODEL_OVERRIDE': 'random_forest'}):
            self.assertEqual(effective_bundle(original)['metadata']['selected_model'], 'random_forest')
        self.assertEqual(original['metadata']['selected_model'], 'persistence')
        with patch.dict(os.environ, {'FORECAST_MODEL_OVERRIDE': 'unknown'}):
            with self.assertRaises(ValueError):
                effective_bundle(original)

    def test_file_boundary_is_read_without_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'start'
            path.write_text('100', encoding='utf-8')
            with patch.dict(os.environ, {'FORECAST_HISTORY_START_FILE': str(path)}):
                self.assertEqual(history_boundary(), 100)
                path.write_text('200', encoding='utf-8')
                self.assertEqual(history_boundary(), 200)
                path.write_text('nan', encoding='utf-8')
                with self.assertRaises(ValueError):
                    history_boundary()
    def test_timestamped_training_data_sampling_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'observed.csv'
            path.write_text('timestamp,demand_rps\n0,1\n20,2\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                read_csv(path, 10)
            self.assertEqual(read_csv(path, 20), [1, 2])
    def test_idle_seasonal_forecast_cannot_hold_capacity(self):
        self.assertEqual(admit(40, [0] * 60, {}), (False, 'idle_demand_guard'))

    def test_ordinary_uplift_and_out_of_distribution(self):
        self.assertTrue(admit(20, [10] * 6, {'training_demand_range': [2, 30]})[0])
        self.assertFalse(admit(80, [10] * 6, {})[0])
        self.assertEqual(admit(40, [40] * 6, {'training_demand_range': [2, 30]})[1], 'outside_training_demand_range')

    def test_bad_admission_config_rejected(self):
        with patch.dict(os.environ, {'FORECAST_MAX_UPLIFT_RATIO': 'nan'}):
            with self.assertRaises(ValueError):
                admit(10, [10] * 6, {})

    def test_history_reset_rejects_future_boundary(self):
        with patch.dict(os.environ, {'FORECAST_HISTORY_START': '101'}):
            with self.assertRaises(ValueError):
                fetch_history('http://localhost', 'demand', 10, now=100)
