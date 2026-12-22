import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from infrapilot.forecasting.model import features, predict, synthetic_series, train
from infrapilot.forecasting.service import ForecastState, create_app, fetch_history


class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = train(synthetic_series(500))

    def test_no_future_label_leakage(self):
        meta = self.bundle["metadata"]
        self.assertLess(meta["last_training_label_index"], meta["first_validation_origin_index"])
        self.assertLess(meta["last_validation_label_index"], meta["first_test_origin_index"])
        self.assertEqual(len(meta["features"]), 10)
        self.assertIn("random_forest", meta["evaluation"])
        self.assertGreater(meta["test_count"], 10)

    def test_inference_is_finite_and_nonnegative(self):
        result = predict(self.bundle, synthetic_series(150))
        self.assertTrue(math.isfinite(result))
        self.assertGreaterEqual(result, 0)

    def test_bad_history_rejected(self):
        for values in [[], [1] * 5, [1] * 5 + [np.nan], [1] * 5 + [-1]]:
            with self.assertRaises(ValueError):
                features(values)

    def test_raw_forecast_available_but_not_admitted_after_recovery(self):
        app = create_app(bundle=self.bundle, start_worker=False)
        with patch('infrapilot.forecasting.service.fetch_history', return_value=[40] * 59 + [0]), patch('infrapilot.forecasting.service.predict', return_value=40):
            asyncio.run(app.state.refresh_once())
        with TestClient(app) as client:
            payload = client.get('/api/v1/forecast/latest').json()
            self.assertEqual(payload['demand_rps'], 40)
            self.assertTrue(payload['available'])
            self.assertFalse(payload['valid'])
            self.assertEqual(payload['admission_reason'], 'abrupt_demand_recovery')
            metrics = client.get('/metrics').text
            self.assertIn('infrapilot_forecast_available 1.0', metrics)
            self.assertIn('infrapilot_forecast_valid 0.0', metrics)

    def test_staleness_and_future_timestamp(self):
        state = ForecastState(100, 100)
        self.assertTrue(state.valid(120))
        self.assertFalse(state.valid(146))
        self.assertFalse(state.valid(99))

    def test_api_and_metrics_use_real_state(self):
        app = create_app(bundle=self.bundle, start_worker=False)
        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 200)
            app.state.forecast.demand = 123
            app.state.forecast.generated_at = time.time()
            self.assertEqual(client.get("/ready").status_code, 200)
            self.assertEqual(client.get("/api/v1/forecast/latest").json()["demand_rps"], 123)
            self.assertIn("infrapilot_forecast_valid 1.0", client.get("/metrics").text)
            app.state.forecast.generated_at -= 60
            self.assertFalse(client.get("/api/v1/forecast/latest").json()["valid"])
            self.assertIn("infrapilot_forecast_valid 0.0", client.get("/metrics").text)
            self.assertEqual(client.get("/api/v1/model/evaluation").status_code, 200)

    def test_absent_and_stale_prometheus_history_rejected(self):
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return b'{"status":"success","data":{"result":[]}}'
        with patch("infrapilot.forecasting.service.urlopen", return_value=FakeResponse()):
            with self.assertRaises(ValueError):
                fetch_history("http://localhost", "demand", 10, 100)

    def test_prediction_failure_does_not_refresh_timestamp(self):
        app = create_app(bundle=self.bundle, start_worker=False)
        state = app.state.forecast
        state.demand, state.generated_at = 100, 50
        with patch("infrapilot.forecasting.service.fetch_history", side_effect=TimeoutError("timeout")):
            asyncio.run(app.state.refresh_once())
        self.assertEqual(state.generated_at, 50)
        self.assertEqual(state.demand, 100)
        self.assertEqual(state.last_error, "timeout")

    def test_successful_refresh_uses_trained_inference(self):
        app = create_app(bundle=self.bundle, start_worker=False)
        with patch("infrapilot.forecasting.service.fetch_history", return_value=synthetic_series(100)):
            asyncio.run(app.state.refresh_once())
        self.assertTrue(app.state.forecast.valid(time.time()))
        self.assertEqual(app.state.forecast.demand, predict(self.bundle, synthetic_series(100)))

    def test_prometheus_http_fetch_validates_real_response(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"status": "success", "data": {"result": [
                    {"values": [[i, str(i)] for i in range(40, 101, 10)]}
                ]}}).encode())
            def log_message(self, *args): pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            values = fetch_history(f"http://127.0.0.1:{server.server_port}", "demand", 10, 100)
            self.assertEqual(values, [40, 50, 60, 70, 80, 90, 100])
            with self.assertRaises(ValueError):
                fetch_history(f"http://127.0.0.1:{server.server_port}", "demand", 10, 150)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == "__main__":
    unittest.main()
