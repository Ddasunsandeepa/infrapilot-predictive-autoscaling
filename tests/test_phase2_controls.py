"""Local target guards and UID-bound rollback payloads; no cluster operations."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.verification import phase2_benchmark as runner


class ControlTests(unittest.TestCase):
    def test_external_context_rejected_before_node_request(self):
        config = {"clusters": [{"cluster": {"server": "https://unrelated.example.com"}}]}
        with patch.object(runner, "kube", return_value=json.dumps(config)) as call:
            with self.assertRaisesRegex(RuntimeError, "loopback"):
                runner.assert_local()
            self.assertEqual(call.call_count, 1)

    def test_service_allowlist_rejects_unrelated_target(self):
        with patch.object(runner, "kube") as call:
            with self.assertRaises(ValueError):
                runner.service("unrelated-service", "/api/v1/start", {})
            call.assert_not_called()

    def test_original_bounds_restore_only_saved_object_uid(self):
        with tempfile.TemporaryDirectory() as temporary:
            saved = {"resource": "scaledobject", "name": "demo-autoscaler", "uid": "saved-uid",
                     "low_field": "minReplicaCount", "high_field": "maxReplicaCount", "minimum": 1, "maximum": 6}
            with patch.object(runner, "kube") as call:
                runner.apply_bounds(saved, 1, 6, Path(temporary), "restore")
                operations = json.loads((Path(temporary) / "restore-bounds.json").read_text())
                self.assertEqual(operations[0], {"op": "test", "path": "/metadata/uid", "value": "saved-uid"})
                self.assertEqual({item["path"]: item["value"] for item in operations[1:]},
                                 {"/spec/minReplicaCount": 1, "/spec/maxReplicaCount": 6})
                args = call.call_args.args
                self.assertIn("infrapilot", args)
                self.assertIn("--patch-file", args)


if __name__ == "__main__":
    unittest.main()
