"""Static regression checks; these do not claim a successful Kubernetes rollout."""
from pathlib import Path
import re
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


def documents(relative):
    path = ROOT / relative
    with path.open(encoding="utf-8") as handle:
        return [item for item in yaml.safe_load_all(handle) if item is not None]


def quantity(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(m|Ki|Mi|Gi)?", str(value))
    if not match:
        raise ValueError(f"Unsupported resource quantity {value!r}")
    return float(match[1]) * {None: 1, "m": .001, "Ki": 1024,
                             "Mi": 1024 ** 2, "Gi": 1024 ** 3}[match[2]]


class ConfigurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apps = []
        for path in sorted((ROOT / "kubernetes/applications").glob("*.yaml")):
            cls.apps.extend(documents(path.relative_to(ROOT)))

    def test_application_yaml_and_namespace_boundary(self):
        self.assertTrue(self.apps, "No application manifests found")
        identities = set()
        for obj in self.apps:
            identity = (obj["kind"], obj["metadata"]["name"])
            with self.subTest(resource=identity):
                self.assertNotIn(identity, identities, "Duplicate object in application manifests")
                identities.add(identity)
                self.assertEqual(obj["metadata"].get("namespace"), "infrapilot",
                                 "Application resource escapes intended namespace")
                self.assertIn(obj["kind"], {"Deployment", "Service"},
                              "Autoscalers/RBAC must be deployed through separate reviewed paths")

    def test_pods_are_nonroot_and_do_not_mount_api_credentials(self):
        for obj in self.apps:
            if obj["kind"] != "Deployment":
                continue
            with self.subTest(deployment=obj["metadata"]["name"]):
                pod = obj["spec"]["template"]["spec"]
                self.assertIs(pod.get("automountServiceAccountToken"), False,
                              "Read-only services must not receive Kubernetes API tokens")
                projections = [v for v in pod.get('volumes', []) if 'projected' in v]
                if obj['metadata']['name'] == 'platform-api':
                    self.assertEqual(pod.get('serviceAccountName'), 'infrapilot-observer')
                    self.assertEqual(len(projections), 1)
                    self.assertTrue(any('serviceAccountToken' in s for s in projections[0]['projected']['sources']))
                else:
                    self.assertEqual(projections, [])
                security = pod.get("securityContext", {})
                self.assertIs(security.get("runAsNonRoot"), True)
                self.assertGreater(security.get("runAsUser", 0), 0)
                self.assertEqual(security.get("seccompProfile", {}).get("type"), "RuntimeDefault")
                self.assertFalse(pod.get("hostNetwork", False))
                self.assertFalse(pod.get("hostPID", False))
                self.assertFalse(pod.get("hostIPC", False))
                for volume in pod.get("volumes", []):
                    self.assertNotIn("hostPath", volume, "Application must not mount host filesystem")

    def test_containers_are_bounded_and_hardened(self):
        for obj in self.apps:
            if obj["kind"] != "Deployment":
                continue
            for container in obj["spec"]["template"]["spec"]["containers"]:
                with self.subTest(container=container["name"]):
                    security = container.get("securityContext", {})
                    self.assertIs(security.get("allowPrivilegeEscalation"), False)
                    self.assertIs(security.get("readOnlyRootFilesystem"), True)
                    self.assertFalse(security.get("privileged", False))
                    self.assertIn("ALL", security.get("capabilities", {}).get("drop", []))
                    self.assertFalse(security.get("capabilities", {}).get("add", []))
                    image = container["image"]
                    self.assertTrue("@sha256:" in image or ":" in image.rsplit("/", 1)[-1],
                                    "Pin container image version")
                    self.assertFalse(image.endswith(":latest"), "Mutable latest images are not reproducible")
                    for resource in ("cpu", "memory"):
                        request = quantity(container["resources"]["requests"][resource])
                        limit = quantity(container["resources"]["limits"][resource])
                        self.assertGreater(request, 0)
                        self.assertGreaterEqual(limit, request)
                    port_names = {item.get("name") for item in container.get("ports", [])}
                    for probe in ("readinessProbe", "livenessProbe"):
                        config = container[probe]
                        self.assertTrue(config["httpGet"]["path"].startswith("/"))
                        port = config["httpGet"]["port"]
                        self.assertTrue(isinstance(port, int) or port in port_names,
                                        f"{probe} refers to unknown container port")

    def test_services_resolve_to_deployments_without_public_exposure(self):
        deployments = [obj for obj in self.apps if obj["kind"] == "Deployment"]
        for service in (obj for obj in self.apps if obj["kind"] == "Service"):
            with self.subTest(service=service["metadata"]["name"]):
                self.assertEqual(service["spec"].get("type", "ClusterIP"), "ClusterIP")
                self.assertFalse(service["spec"].get("externalIPs"))
                selector = service["spec"]["selector"]
                matches = [item for item in deployments if all(
                    item["spec"]["template"]["metadata"]["labels"].get(k) == v
                    for k, v in selector.items())]
                self.assertEqual(len(matches), 1, "Service selector must resolve to exactly one Deployment")
                ports = [p for c in matches[0]["spec"]["template"]["spec"]["containers"]
                         for p in c.get("ports", [])]
                for port in service["spec"]["ports"]:
                    self.assertTrue(any(port["targetPort"] in (p.get("name"), p["containerPort"])
                                        for p in ports), "Service targetPort is not exposed by container")

    def test_autoscaling_modes_have_one_owner_and_consistent_bounds(self):
        for mode, expected_kind in [("cpu", "HorizontalPodAutoscaler"),
                                    ("reactive", "ScaledObject"), ("hybrid", "ScaledObject")]:
            with self.subTest(mode=mode):
                items = documents(f"kubernetes/scaling/{mode}.yaml")
                self.assertEqual(len(items), 1, "Each mode must contain exactly one scaling controller")
                obj = items[0]
                self.assertEqual(obj["kind"], expected_kind)
                self.assertEqual(obj["metadata"]["namespace"], "infrapilot")
                spec = obj["spec"]
                self.assertEqual(spec["scaleTargetRef"]["name"], "demo-app")
                if mode == "cpu":
                    minimum, maximum = spec["minReplicas"], spec["maxReplicas"]
                    behavior = spec["behavior"]
                else:
                    minimum, maximum = spec["minReplicaCount"], spec["maxReplicaCount"]
                    behavior = spec["advanced"]["horizontalPodAutoscalerConfig"]["behavior"]
                    self.assertGreaterEqual(spec["fallback"]["replicas"], minimum)
                    self.assertLessEqual(spec["fallback"]["replicas"], maximum)
                    self.assertGreater(spec["fallback"]["failureThreshold"], 0)
                self.assertEqual((minimum, maximum), (1, 6), "Comparison bounds must remain equivalent")
                self.assertGreaterEqual(behavior["scaleDown"]["stabilizationWindowSeconds"], 60)
                self.assertTrue(behavior["scaleUp"]["policies"], "Bound scale-up rate explicitly")

    def test_keda_query_contract_keeps_actual_failure_distinct_from_optional_forecast(self):
        reactive = documents("kubernetes/scaling/reactive.yaml")[0]["spec"]["triggers"]
        hybrid = documents("kubernetes/scaling/hybrid.yaml")[0]["spec"]["triggers"]
        self.assertEqual(len(reactive), 1)
        self.assertEqual(len(hybrid), 2)
        actual = next(item for item in hybrid if item["name"] == "actual")
        forecast = next(item for item in hybrid if item["name"] == "forecast")
        self.assertEqual(actual, reactive[0], "Hybrid must retain the independent reactive trigger")
        for item in hybrid:
            self.assertEqual(item["type"], "prometheus")
            self.assertEqual(item["metricType"], "AverageValue")
            self.assertGreater(float(item["metadata"]["threshold"]), 0)
            self.assertEqual(item["metadata"]["ignoreNullValues"], "false")
        actual_query = actual["metadata"]["query"]
        self.assertIn("infrapilot_load_offered_rps", actual_query)
        self.assertIn("timestamp(infrapilot_load_offered_rps)", actual_query)
        self.assertIn('up{job="infrapilot-load"}', actual_query)
        self.assertNotRegex(actual_query, r"or\s+(?:vector\(0\)|0)",
                            "Missing actual demand must not silently become zero")
        forecast_query = forecast["metadata"]["query"]
        for required in ("infrapilot_forecast_valid", "infrapilot_forecast_generated_timestamp_seconds",
                         'up{job="infrapilot-forecast"}', "< 45", "or vector(0)"):
            self.assertIn(required, forecast_query, "Optional forecast must have explicit freshness/failure rules")

    def test_local_cluster_and_namespace_are_restricted(self):
        cluster = documents("kubernetes/kind/cluster.yaml")[0]
        self.assertEqual(cluster["name"], "infrapilot")
        self.assertEqual(cluster["networking"]["apiServerAddress"], "127.0.0.1")
        self.assertEqual(len(cluster["nodes"]), 1)
        self.assertRegex(cluster["nodes"][0]["image"], r"@sha256:[a-f0-9]{64}$")
        namespace = documents("kubernetes/namespaces/namespace.yaml")[0]
        self.assertEqual(namespace["metadata"]["name"], "infrapilot")
        self.assertEqual(namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"], "restricted")

    def test_administrative_services_remain_internal(self):
        grafana = documents("helm/grafana/values.yaml")[0]
        prometheus = documents("helm/prometheus/values.yaml")[0]
        self.assertEqual(grafana["service"]["type"], "ClusterIP")
        self.assertEqual(prometheus["server"]["service"]["type"], "ClusterIP")
        self.assertNotIn("adminPassword", grafana, "Do not check in Grafana passwords")
        self.assertFalse(grafana.get("ingress", {}).get("enabled", False))
        self.assertFalse(prometheus["server"].get("ingress", {}).get("enabled", False))

    def test_manifest_images_match_version_registry(self):
        import json
        versions = json.loads((ROOT / "config/images.json").read_text(encoding="utf-8"))
        seen = set()
        for obj in self.apps:
            if obj["kind"] != "Deployment":
                continue
            spec = obj["spec"]["template"]["spec"]
            for container in spec.get("initContainers", []) + spec["containers"]:
                repository, tag = container["image"].rsplit(":", 1)
                if repository.startswith("infrapilot/"):
                    component = repository.split("/", 1)[1]
                    with self.subTest(image=container["image"]):
                        self.assertEqual(tag, versions[component], "Manifest drifted from config/images.json")
                    seen.add(component)
        self.assertEqual(seen, set(versions), "Every registered component must be deployed")

    def test_keda_thresholds_match_measured_capacity(self):
        import json
        policy = json.loads((ROOT / "config/scaling-policy.json").read_text(encoding="utf-8"))
        for mode in ("reactive", "hybrid"):
            scaler = documents(f"kubernetes/scaling/{mode}.yaml")[0]
            self.assertEqual(scaler["spec"]["minReplicaCount"], policy["minimum_replicas"])
            self.assertEqual(scaler["spec"]["maxReplicaCount"], policy["maximum_replicas"])
            for trigger in scaler["spec"]["triggers"]:
                with self.subTest(mode=mode, trigger=trigger["name"]):
                    self.assertEqual(float(trigger["metadata"]["threshold"]), policy["capacity_per_pod_rps"])

    def test_runtime_base_images_pinned_by_digest(self):
        # demo-app is deliberately excluded: its running image is the fixed
        # calibration/benchmark target and must not be rebuilt mid-study.
        for dockerfile in ("services/forecast-service/Dockerfile", "services/loadgen/Dockerfile",
                           "services/platform-api/Dockerfile", "frontend/Dockerfile"):
            final = [line for line in (ROOT / dockerfile).read_text(encoding="utf-8").splitlines()
                     if line.startswith("FROM ")][-1]
            with self.subTest(dockerfile=dockerfile):
                self.assertRegex(final, r"@sha256:[0-9a-f]{64}")

    def test_frontend_package_updates_keep_signature_verification(self):
        text = (ROOT / "frontend/Dockerfile").read_text(encoding="utf-8")
        commands = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        self.assertNotIn("--allow-untrusted", commands)
        self.assertIn("--repositories-file /tmp/repositories", text, "Do not rewrite the image's own repository file")

    def test_keda_fallback_never_scales_down_during_metric_outage(self):
        for mode in ("reactive", "hybrid"):
            fallback = documents(f"kubernetes/scaling/{mode}.yaml")[0]["spec"]["fallback"]
            with self.subTest(mode=mode):
                self.assertEqual(fallback["behavior"], "currentReplicasIfHigher")

    def test_workload_probes_tolerate_throttled_cpu(self):
        demo = next(o for o in self.apps if o["kind"] == "Deployment" and o["metadata"]["name"] == "demo-app")
        container = demo["spec"]["template"]["spec"]["containers"][0]
        liveness, readiness = container["livenessProbe"], container["readinessProbe"]
        self.assertGreaterEqual(liveness["timeoutSeconds"], 5)
        self.assertGreaterEqual(liveness["periodSeconds"] * liveness["failureThreshold"], 60,
                                "Busy pods must not be restarted within a short spike")
        self.assertGreaterEqual(readiness["timeoutSeconds"], 3)

    def test_namespace_ingress_is_default_deny_and_applied_at_startup(self):
        policies = documents("kubernetes/security/network-policies.yaml")
        deny = next(p for p in policies if p["metadata"]["name"] == "default-deny-ingress")
        self.assertEqual(deny["spec"]["podSelector"], {})
        self.assertEqual(deny["spec"]["policyTypes"], ["Ingress"])
        self.assertNotIn("ingress", deny["spec"])
        # Only the kind-specific node-proxy exceptions may use ipBlock, and they are labelled as such.
        for policy in policies:
            uses_ip_block = any("ipBlock" in peer for rule in policy["spec"].get("ingress", []) for peer in rule["from"])
            if uses_ip_block:
                self.assertEqual(policy["metadata"].get("labels", {}).get("infrapilot.ai/environment"), "local-kind")
        startup = (ROOT / "scripts/deployment/start-local.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("kubernetes/security/network-policies.yaml", startup)
        self.assertIn("verify_network_policies.py", startup)


if __name__ == "__main__":
    unittest.main()
