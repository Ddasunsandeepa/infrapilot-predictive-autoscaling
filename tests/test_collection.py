import unittest
import io
from unittest.mock import patch
from infrapilot.forecasting.collect import collect, query


class CollectionTests(unittest.TestCase):
    def test_prometheus_response_parser(self):
        payload = b'{"status":"success","data":{"result":[{"values":[[0,"2"],[10,"3"]]}]}}'
        with patch('infrapilot.forecasting.collect.urlopen', return_value=io.BytesIO(payload)) as request:
            self.assertEqual(query('http://localhost:9090', 'demand', 0, 10, 10), {0.: 2., 10.: 3.})
            self.assertIn('/api/v1/query_range?', request.call_args.args[0])

    def test_missing_optional_is_blank_and_demand_preserved(self):
        with patch('infrapilot.forecasting.collect.query', side_effect=[{0.: 2., 10.: 3.}, {}, {}, {}, {}, {}]):
            rows = collect('http://localhost', 0, 10)
        self.assertEqual(rows[1]['demand_rps'], 3)
        self.assertEqual(rows[1]['cpu_cores'], '')

    def test_gap_and_nonfinite_rejected(self):
        for data in [{0.: 2.}, {0.: float('nan'), 10.: 2.}, {0.: -1., 10.: 2.}]:
            with patch('infrapilot.forecasting.collect.query', return_value=data):
                with self.assertRaises(ValueError):
                    collect('http://localhost', 0, 10)

    def test_range_bounded_before_http(self):
        with self.assertRaises(ValueError):
            collect('http://localhost', 0, 86401)
