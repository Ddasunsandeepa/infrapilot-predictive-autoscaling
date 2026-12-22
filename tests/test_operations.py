import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from infrapilot import operations as ops


class OperationsTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(ops.router)
        self.client = TestClient(app)

    def test_missing_cluster_is_unavailable(self):
        with patch.object(ops, 'kube_get', AsyncMock(side_effect=FileNotFoundError())):
            response = self.client.get('/api/v1/infrastructure').json()
            self.assertFalse(response['available'])
            self.assertEqual(response['nodes'], [])
            self.assertIsNotNone(response['error'])

    def test_inventory_parser_preserves_observations(self):
        node = {'metadata': {'name': 'node1'}, 'status': {'capacity': {'cpu': '4'}, 'conditions': [{'type': 'Ready', 'status': 'True'}]}}
        pod = {'metadata': {'name': 'p1'}, 'status': {'phase': 'Running', 'containerStatuses': [{'restartCount': 2}], 'conditions': [{'type': 'Ready', 'status': 'False'}]}}
        result = ops.parse_inventory({'items': [node]}, {'items': []}, {'items': [pod]}, [])
        self.assertEqual(result['nodes'][0]['cpu_capacity'], '4')
        self.assertFalse(result['pods'][0]['ready'])
        self.assertEqual(result['pods'][0]['restarts'], 2)

    def test_report_boundaries_and_actual_json(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(ops, 'REPORT_DIR', Path(directory)):
            Path(directory, 'trial.json').write_text(json.dumps({'schema_version': 2, 'modes': {}}))
            self.assertEqual(self.client.get('/api/v1/experiments/trial').json()['summary']['schema_version'], 2)
            self.assertEqual(len(self.client.get('/api/v1/experiments').json()['reports']), 1)
            self.assertEqual(self.client.get('/api/v1/experiments/missing').status_code, 404)
            self.assertEqual(self.client.get('/api/v1/experiments/bad.id').status_code, 400)
            Path(directory, 'large.json').write_bytes(b' ' * (ops.MAX_BYTES + 1))
            self.assertEqual(self.client.get('/api/v1/experiments/large').status_code, 413)
            Path(directory, 'nonfinite.json').write_text('{"value":NaN}')
            self.assertEqual(self.client.get('/api/v1/experiments/nonfinite').status_code, 422)
            for index in range(25):
                Path(directory, f'trial{index}.json').write_text('{}')
            self.assertLessEqual(len(self.client.get('/api/v1/experiments').json()['reports']), 20)

    def test_rbac_never_reads_secrets_or_writes(self):
        import yaml
        path = Path(__file__).resolve().parents[1] / 'kubernetes/security/observer-rbac.yaml'
        for obj in yaml.safe_load_all(path.read_text()):
            for rule in obj.get('rules', []):
                self.assertLessEqual(set(rule['verbs']), {'get', 'list'})
                self.assertNotIn('secrets', rule['resources'])
                if obj['kind'] == 'ClusterRole': self.assertEqual(rule['resources'], ['nodes'])


if __name__ == '__main__': unittest.main()
