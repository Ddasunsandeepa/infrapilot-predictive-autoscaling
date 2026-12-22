import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from infrapilot.loadgen import app, Scenario, rate
import random


class LoadControlTests(unittest.TestCase):
    def test_controls_are_disabled_without_explicit_local_flag(self):
        with patch.dict('os.environ', {'INFRAPILOT_LOCAL_DEMO': 'false'}), TestClient(app) as client:
            self.assertEqual(client.post('/api/v1/start', json={'duration': 10}).status_code, 403)
            self.assertEqual(client.post('/api/v1/stop').status_code, 403)

    def test_profile_does_not_exceed_requested_peak(self):
        for name in ['constant','ramp','periodic','spike','random','sustained','recovery']:
            config = Scenario(scenario=name, peak_rps=1)
            rng = random.Random(42)
            self.assertTrue(all(0 <= rate(config, second, rng) <= 1 for second in range(config.duration)))
