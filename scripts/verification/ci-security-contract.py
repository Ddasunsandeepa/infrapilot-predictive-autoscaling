"""Offline regression checks for the cloud workflow's explicit safety contract."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[2]


class CloudSafetyContract(unittest.TestCase):
    def test_cloud_requires_manual_dispatch_and_environment(self):
        doc = yaml.safe_load((ROOT / '.github/workflows/azure-plan.yml').read_text())
        # PyYAML YAML 1.1 resolves the GitHub `on` key as True.
        trigger = doc.get('on', doc.get(True))
        self.assertEqual(set(trigger), {'workflow_dispatch'})
        job = doc['jobs']['plan']
        self.assertIn('environment', job)
        self.assertIn("refs/heads/main", job['if'])
        self.assertEqual(job['permissions']['id-token'], 'write')
        self.assertIn('self-hosted', job['runs-on'])

    def test_no_apply_or_public_plan_artifacts(self):
        doc = yaml.safe_load((ROOT / '.github/workflows/azure-plan.yml').read_text())
        steps = doc['jobs']['plan']['steps']
        for step in steps:
            self.assertNotIn('upload-artifact', step.get('uses', ''))
            self.assertNotRegex(step.get('run', ''), r'terraform[^\n]*\bapply\b')
        self.assertEqual(steps[-1]['if'], 'always()')
        self.assertIn('infrapilot.tfplan', steps[-1]['run'])

    def test_private_cluster_and_no_admin_credentials(self):
        text = (ROOT / 'infrastructure/terraform/modules/aks/main.tf').read_text()
        import re
        self.assertRegex(text, r'private_cluster_enabled\s*=\s*true')
        self.assertRegex(text, r'local_account_disabled\s*=\s*true')
        self.assertNotIn('kube_admin_config', text)
        self.assertNotIn('client_secret', text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
