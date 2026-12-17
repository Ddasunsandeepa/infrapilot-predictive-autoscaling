import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx

from infrapilot.forecast_proxy import router, validate_json


class ForecastProxyTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)

    def test_invalid_json_values_rejected(self):
        with self.assertRaises(ValueError):
            validate_json({"evaluation": [float("nan")]})

    def test_metadata_preserves_stale_forecast_flag(self):
        class Client:
            def __init__(self, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def get(self, url):
                return httpx.Response(200, json={"valid": False, "generated_at": 123},
                                      request=httpx.Request("GET", url))
        with patch("infrapilot.forecast_proxy.httpx.AsyncClient", Client):
            response = self.client.get("/api/v1/forecast/latest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"valid": False, "generated_at": 123})

    def test_dependency_failure_is_explicit(self):
        class Client:
            def __init__(self, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def get(self, url):
                raise httpx.ConnectError("not available")
        with patch("infrapilot.forecast_proxy.httpx.AsyncClient", Client):
            response = self.client.get("/api/v1/models/active")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Forecast metadata unavailable")


if __name__ == "__main__":
    unittest.main()
