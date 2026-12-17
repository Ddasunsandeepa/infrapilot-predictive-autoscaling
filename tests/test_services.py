import unittest
from fastapi.testclient import TestClient
from infrapilot.demo import app
from infrapilot.loadgen import Scenario, rate
import random


class DemoTests(unittest.TestCase):
    def test_real_workload_and_metrics(self):
        with TestClient(app) as client:
            self.assertEqual(client.get('/ready').status_code, 200)
            response = client.post('/api/v1/workload', json={'delay_ms': 1, 'cpu_iterations': 100})
            self.assertTrue(response.json()['processed'])
            self.assertIn('infrapilot_requests_total{outcome="success"}', client.get('/metrics').text)

    def test_bounded_work(self):
        with TestClient(app) as client:
            self.assertEqual(client.post('/api/v1/workload', json={'cpu_iterations': 100001}).status_code, 422)
            self.assertEqual(client.post('/api/v1/workload', json={'delay_ms': -1}).status_code, 422)

    def test_seeded_load_profile(self):
        config = Scenario(scenario='random', peak_rps=10)
        a, b = random.Random(42), random.Random(42)
        self.assertEqual([rate(config, t, a) for t in range(20)], [rate(config, t, b) for t in range(20)])
