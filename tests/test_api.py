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
