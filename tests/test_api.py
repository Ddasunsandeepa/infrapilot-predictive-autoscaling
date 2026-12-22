import unittest
import httpx
from infrapilot.api import measurement
from infrapilot.experiment import summarize


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_metric_is_unknown(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            'status': 'success', 'data': {'result': []}}))
        async with httpx.AsyncClient(transport=transport) as client:
            result = await measurement(client, 'missing')
        self.assertIsNone(result['value'])
        self.assertIsNotNone(result['error'])

    async def test_real_response_parsing(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            'status': 'success', 'data': {'result': [{'value': [123, '2.5']}]}}))
        async with httpx.AsyncClient(transport=transport) as client:
            self.assertEqual(await measurement(client, 'metric'), {'value': 2.5, 'error': None})

    def test_measured_summary(self):
        result = summarize({'kind': 'test', 'configuration': {}, 'started_at': 0, 'ended_at': 2,
                            'requests': [{'latency_seconds': 0.1, 'outcome': 'success'},
                                         {'latency_seconds': 0.3, 'outcome': 'failed'}]})
        self.assertEqual(result['failed_requests'], 1)
        self.assertEqual(result['successful_requests'], 1)


class ForecastStateTests(unittest.TestCase):
    def state(self, forecast, validity, validity_error=None):
        from infrapilot.api import forecast_state
        return forecast_state({'forecast_rps': {'value': forecast, 'error': None if forecast is not None else 'absent'},
                               'forecast_valid': {'value': validity, 'error': validity_error}})

    def test_rejected_forecast_is_an_expected_state_not_a_failure(self):
        self.assertEqual(self.state(None, 0.0), 'not_admitted')

    def test_admitted_forecast(self):
        self.assertEqual(self.state(12.0, 1.0), 'admitted')

    def test_missing_validity_signal_stays_unknown(self):
        self.assertEqual(self.state(None, None, 'Measurement absent or ambiguous'), 'unknown')
        # valid=1 but no forecast value is contradictory: do not hide it.
        self.assertEqual(self.state(None, 1.0), 'unknown')
