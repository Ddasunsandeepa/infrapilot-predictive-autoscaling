"""Local-only controlled runner. Execution mutates only kind-infrapilot resources.

Raw artifacts are written incrementally. Query-range samples, not observer polling
times, are authoritative for resource integration. Never clears Prometheus data.
"""
import argparse
import base64
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import time
from urllib.parse import urlencode, urlparse

ROOT = Path(__file__).resolve().parents[2]
CONTEXT = "kind-infrapilot"
QUERIES = {
    "actual_rps": 'max(infrapilot_load_offered_rps) and on() (max(up{job="infrapilot-load"}) == 1) and on() (time()-max(timestamp(infrapilot_load_offered_rps)) < 30)',
    "total_replicas": 'kube_deployment_status_replicas{namespace="infrapilot",deployment="demo-app"}',
    "available_replicas": 'kube_deployment_status_replicas_available{namespace="infrapilot",deployment="demo-app"}',
    "desired_replicas": 'kube_deployment_spec_replicas{namespace="infrapilot",deployment="demo-app"}',
    "forecast_rps": 'max(infrapilot_forecast_demand_rps) and on() (max(infrapilot_forecast_valid) == 1) and on() (time()-max(infrapilot_forecast_generated_timestamp_seconds) < 45)',
    "raw_forecast_rps": 'max(infrapilot_forecast_demand_rps) and on() (max(infrapilot_forecast_available) == 1) and on() (time()-max(infrapilot_forecast_generated_timestamp_seconds) < 45)',
    "forecast_admitted": 'max(infrapilot_forecast_valid)',
    "observed_emitted_rps_15s": 'sum(rate(infrapilot_load_emitted_total[15s]))',
    "forecast_generated_at": 'max(infrapilot_forecast_generated_timestamp_seconds)',
    "forecast_input_at": 'max(infrapilot_forecast_input_timestamp_seconds)',
    "forecast_target_at": 'max(infrapilot_forecast_target_timestamp_seconds)',
    "namespace_cpu_cores": 'sum(rate(container_cpu_usage_seconds_total{namespace="infrapilot",container!=""}[1m]))',
    "namespace_memory_bytes": 'sum(container_memory_working_set_bytes{namespace="infrapilot",container!=""})',
}

# Kubernetes gauges otherwise remain selectable through Prometheus lookback even
# if their exporter has stopped. Gate the original sample before integration.
for _name in ("total_replicas", "available_replicas", "desired_replicas"):
    _selector = QUERIES[_name]
    QUERIES[_name] = f"({_selector}) and (time()-timestamp({_selector}) < 15)"
for _name in ("forecast_rps", "raw_forecast_rps"):
    QUERIES[_name] += ' and on() (max(up{job="infrapilot-forecast"}) == 1)'


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def command(*args, timeout=60):
    result = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def kube(*args, timeout=60):
    return command("kubectl", "--context", CONTEXT, *args, timeout=timeout)


def service(name, endpoint, body=None):
    if name not in {"loadgen", "forecast-service", "platform-api"}:
        raise ValueError("Service outside local allowlist")
    if body is None:
        return json.loads(kube("get", "--raw", f"/api/v1/namespaces/infrapilot/services/{name}:8000/proxy{endpoint}"))
    # Exec inside the target pod and call it over loopback: a hairpin through its own
    # Service is subject to the namespace's ingress NetworkPolicies and is denied.
    payload = base64.b64encode(json.dumps(body).encode()).decode()
    code = (f"import base64,urllib.request; data=base64.b64decode('{payload}'); "
            f"print(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000{endpoint}',"
            "data=data,headers={'Content-Type':'application/json'}),timeout=10).read().decode())")
    return json.loads(kube("-n", "infrapilot", "exec", f"deployment/{name}", "--", "python", "-c", code))


def assert_local():
    config = json.loads(kube("config", "view", "--minify", "-o", "json"))
    if urlparse(config["clusters"][0]["cluster"]["server"]).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Expected loopback kind API")
    nodes = json.loads(kube("get", "nodes", "-o", "json"))["items"]
    if [n["metadata"]["name"] for n in nodes] != ["infrapilot-control-plane"]:
        raise RuntimeError("Expected exactly the intended local kind node")


def mode(value):
    command("powershell", "-NoProfile", "-File", str(ROOT / "scripts/deployment/set-scaling-mode.ps1"), "-Mode", value, timeout=180)
    kube("-n", "infrapilot", "rollout", "status", "deployment/platform-api", "--timeout=120s", timeout=140)


def scaler_bounds(selected):
    if selected == "fixed":
        return None
    resource, name, low, high = (("hpa", "demo-cpu", "minReplicas", "maxReplicas") if selected == "cpu"
                               else ("scaledobject", "demo-autoscaler", "minReplicaCount", "maxReplicaCount"))
    obj = json.loads(kube("-n", "infrapilot", "get", resource, name, "-o", "json"))
    return {"resource": resource, "name": name, "uid": obj["metadata"]["uid"], "low_field": low, "high_field": high,
            "minimum": obj["spec"][low], "maximum": obj["spec"][high]}


def apply_bounds(saved, minimum, maximum, directory, label):
    if saved is None:
        return
    operations = [{"op": "test", "path": "/metadata/uid", "value": saved["uid"]},
                  {"op": "replace", "path": "/spec/"+saved["low_field"], "value": minimum},
                  {"op": "replace", "path": "/spec/"+saved["high_field"], "value": maximum}]
    path = directory / f"{label}-bounds.json"
    write(path, operations)
    kube("-n", "infrapilot", "patch", saved["resource"], saved["name"], "--type=json", "--patch-file", str(path))


def wait_two_ready(timeout=120):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        obj = json.loads(kube("-n", "infrapilot", "get", "deployment", "demo-app", "-o", "json"))
        if obj["spec"]["replicas"] == 2 and obj.get("status", {}).get("availableReplicas") == 2 and obj["status"].get("replicas") == 2:
            return obj
        time.sleep(2)
    raise TimeoutError("Two common initial replicas did not become ready")


def wait_load(folder, label, timeout, interval=5, expected_run_id=None):
    deadline = time.monotonic() + timeout
    observations = []
    while time.monotonic() < deadline:
        status = service("loadgen", "/api/v1/status")
        observations.append({"observed_at": time.time(), "status": status})
        write(folder / f"{label}-observer.json", observations)
        if not status["running"]:
            result = service("loadgen", "/api/v1/results")
            if expected_run_id is not None and result.get("run_id") != expected_run_id:
                raise RuntimeError(f"Completed result identity does not match {label}")
            write(folder / f"{label}-load.json", result)
            return result
        time.sleep(interval)
    raise TimeoutError(f"Load generator did not complete {label}")


def capture(folder, start, end, horizon, step):
    rows = {round(start + i*step, 6): {"timestamp": start+i*step, "horizon_seconds": horizon}
            for i in range(int((end-start)/step)+1)}
    if end not in rows:
        rows[end] = {"timestamp": end, "horizon_seconds": horizon}
    errors = {}
    for key, query in QUERIES.items():
        for row in rows.values():
            row[key] = None
        try:
            params = urlencode({"query": query, "start": start, "end": end, "step": step})
            data = json.loads(kube("get", "--raw", "/api/v1/namespaces/infrapilot/services/prometheus-server:80/proxy/api/v1/query_range?" + params))
            write(folder / f"prometheus-{key}.json", data)
            if data.get("status") != "success" or len(data.get("data", {}).get("result", [])) != 1:
                raise ValueError("Expected one series; missing/ambiguous response")
            for stamp, value in data["data"]["result"][0]["values"]:
                target = min(rows, key=lambda t: abs(t-float(stamp)))
                if abs(target-float(stamp)) < .01:
                    parsed = float(value)
                    rows[target][key] = parsed if __import__("math").isfinite(parsed) else None
            # Query an exact endpoint when query_range's step does not land there.
            if rows[end][key] is None:
                params = urlencode({"query": query, "time": end})
                exact = json.loads(kube("get", "--raw", "/api/v1/namespaces/infrapilot/services/prometheus-server:80/proxy/api/v1/query?" + params))
                result = exact.get("data", {}).get("result", [])
                if exact.get("status") == "success" and len(result) == 1:
                    parsed = float(result[0]["value"][1])
                    rows[end][key] = parsed if __import__("math").isfinite(parsed) else None
        except (RuntimeError, ValueError, KeyError) as exc:
            errors[key] = str(exc)
    write(folder / "capture-errors.json", errors)
    with (folder / "measurements.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "horizon_seconds", *QUERIES])
        writer.writeheader()
        writer.writerows(rows[key] for key in sorted(rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modes", nargs="+", choices=["fixed", "cpu", "reactive", "hybrid"], default=["fixed", "cpu", "reactive", "hybrid"])
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--warmup", type=int, default=600)
    parser.add_argument("--recovery", type=int, default=120)
    parser.add_argument("--peak-rps", type=int, default=32)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--capacity-per-pod", type=float, required=True)
    parser.add_argument("--calibration-evidence", required=True)
    parser.add_argument("--scenario", choices=["constant", "ramp", "periodic", "spike", "random", "sustained", "recovery"], default="recovery")
    parser.add_argument("--delay-ms", type=int, default=100)
    parser.add_argument("--cpu-iterations", type=int, default=10000)
    parser.add_argument("--sample-seconds", type=int, default=5)
    parser.add_argument("--period-seconds", type=int, default=600,
                        help="Cycle length for the periodic scenario; must match the model's training series")
    args = parser.parse_args()
    if len(set(args.modes)) != len(args.modes):
        parser.error("Modes must be unique; use repetitions to repeat trials")
    if not (1 <= args.repetitions <= 10 and 10 <= args.duration <= 600 and 10 <= args.warmup <= 1800 and 1 <= args.peak_rps <= 100
            and 0 < args.capacity_per_pod and 1 <= args.sample_seconds <= 15 and 5 <= args.recovery <= 600
            and 30 <= args.period_seconds <= 1800):
        parser.error("Invalid bounded experiment parameters")
    calibration = (ROOT / args.calibration_evidence).resolve()
    if not calibration.is_relative_to(ROOT) or not calibration.is_file():
        parser.error("Calibration evidence must be an existing workspace file")
    calibration_data = json.loads(calibration.read_text(encoding="utf-8-sig"))
    if not calibration_data.get("workload_template_sha256"):
        saved_workload = calibration.parent / "workload.json"
        if not saved_workload.is_file():
            parser.error("Calibration needs its saved workload.json to verify unchanged template")
        saved = json.loads(saved_workload.read_text(encoding="utf-8-sig"))
        calibration_data["workload_template_sha256"] = hashlib.sha256(json.dumps(saved["spec"]["template"], sort_keys=True).encode()).hexdigest()
        calibration_data["template_hash_source"] = "saved workload.json snapshot; compatibility with calibration launched before hash field"
    if calibration_data.get("status") != "completed" or calibration_data.get("capacity_per_pod") != args.capacity_per_pod:
        parser.error("Capacity must match a completed calibration report")
    if calibration_data.get("profile") != {"delay_ms": args.delay_ms, "cpu_iterations": args.cpu_iterations}:
        parser.error("Benchmark processing profile must match calibration")
    os.environ["PATH"] = str(ROOT / ".tools") + os.pathsep + os.environ["PATH"]
    assert_local()
    forecast = service("forecast-service", "/api/v1/forecast/latest")
    required = forecast.get("minimum_history_seconds")
    if "hybrid" in args.modes and (required is None or args.warmup < required):
        parser.error(f"Hybrid requires independently isolated warmup >= minimum_history_seconds={required}")
    folder = ROOT / "results" / ("phase2-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    folder.mkdir(parents=True)
    config = {"schema_version": 2, "run_id": folder.name, "status": "running", "arguments": vars(args),
              "calibration": calibration_data, "trials": []}
    original_boundary = kube("-n", "infrapilot", "exec", "deployment/forecast-service", "--", "python", "-c",
                             "from pathlib import Path; p=Path('/tmp/forecast-history-start'); print(p.read_text() if p.exists() else 'ABSENT')").strip()
    expected_template = None
    active_bounds = None
    active_directory = folder
    write(folder / "configuration.json", config)
    try:
        for repetition in range(1, args.repetitions+1):
            order = list(args.modes)
            random.Random(args.seed+repetition).shuffle(order)
            for selected in order:
                trial_id = f"{selected}-r{repetition}"
                trial = {"trial_id": trial_id, "mode": selected, "repetition": repetition, "status": "running"}
                config["trials"].append(trial)
                write(folder / "configuration.json", config)
                target = folder / trial_id
                target.mkdir()
                active_directory = target
                mode("fixed")
                if selected != "fixed":
                    mode(selected)
                active_bounds = scaler_bounds(selected)
                trial["main_scaler_bounds"] = active_bounds
                apply_bounds(active_bounds, 2, 2, target, "warmup-hold")
                kube("-n", "infrapilot", "scale", "deployment/demo-app", "--replicas=2")
                wait_two_ready()
                deployment = json.loads(kube("-n", "infrapilot", "get", "deployment", "demo-app", "-o", "json"))
                template_hash = hashlib.sha256(json.dumps(deployment["spec"]["template"], sort_keys=True).encode()).hexdigest()
                if calibration_data.get("workload_template_sha256") != template_hash:
                    raise RuntimeError("Workload template no longer matches capacity calibration")
                if expected_template is not None and template_hash != expected_template:
                    raise RuntimeError("Workload pod template changed across controlled trials")
                expected_template = template_hash
                trial["workload_template_sha256"] = template_hash
                write(target / "workload-deployment.json", deployment)
                boundary = time.time()
                trial["forecast_history_start"] = boundary
                boundary_code = f"from pathlib import Path; Path('/tmp/forecast-history-start').write_text('{boundary}')"
                kube("-n", "infrapilot", "exec", "deployment/forecast-service", "--", "python", "-c", boundary_code)
                profile = {"scenario": args.scenario, "duration": args.duration, "peak_rps": args.peak_rps,
                           "seed": args.seed, "delay_ms": args.delay_ms, "cpu_iterations": args.cpu_iterations,
                           "period_seconds": args.period_seconds}
                warmup = {**profile, "duration": args.warmup}
                accepted = service("loadgen", "/api/v1/start", warmup)
                if not accepted.get("run_id"):
                    raise RuntimeError("Load generator must expose accepted run identity")
                trial["warmup_run_id"] = accepted["run_id"]
                prelude = wait_load(target, "warmup", args.warmup+60, expected_run_id=accepted["run_id"])
                trial["warmup_started_at"], trial["warmup_ended_at"] = prelude["started_at"], prelude["ended_at"]
                latest = service("forecast-service", "/api/v1/forecast/latest")
                write(target / "forecast-before-profile.json", latest)
                if latest.get("history_start") != boundary:
                    raise RuntimeError("Predictor did not report this trial's isolation boundary")
                if "hybrid" in args.modes and not latest.get("available"):
                    raise RuntimeError("Isolated prelude did not produce an available raw prediction")
                initial = json.loads(kube("-n", "infrapilot", "get", "deployment", "demo-app", "-o", "json"))
                trial["initial_declared_replicas"] = initial["spec"]["replicas"]
                trial["initial_available_replicas"] = initial.get("status", {}).get("availableReplicas")
                if trial["initial_declared_replicas"] != 2 or trial["initial_available_replicas"] != 2:
                    raise RuntimeError("Trial must start with exactly two ready replicas")
                if selected in {"reactive", "hybrid"}:
                    scaler = json.loads(kube("-n", "infrapilot", "get", "scaledobject", "demo-autoscaler", "-o", "json"))
                    thresholds = [float(trigger["metadata"]["threshold"]) for trigger in scaler["spec"]["triggers"]]
                    if any(value != args.capacity_per_pod for value in thresholds):
                        raise RuntimeError("Live scaler threshold does not match supplied calibrated capacity")
                    write(target / "scaledobject-warmup.json", scaler)
                accepted = service("loadgen", "/api/v1/start", profile)
                if active_bounds is not None:
                    apply_bounds(active_bounds, active_bounds["minimum"], active_bounds["maximum"], target, "main-release")
                    trial["main_bounds_released_at"] = time.time()
                    active_bounds = None
                    resource, name = (("hpa", "demo-cpu") if selected == "cpu" else ("scaledobject", "demo-autoscaler"))
                    write(target / "main-autoscaler.json", json.loads(kube("-n", "infrapilot", "get", resource, name, "-o", "json")))
                trial["profile_run_id"] = accepted.get("run_id")
                if not trial["profile_run_id"]:
                    raise RuntimeError("Load generator must expose accepted run identity")
                write(folder / "configuration.json", config)
                result = wait_load(target, "profile", args.duration+60, expected_run_id=accepted["run_id"])
                start, load_end = result["started_at"], result["ended_at"]
                offered_end = result["offered_ended_at"]
                end = offered_end + args.recovery
                while time.time() < end+args.sample_seconds:
                    time.sleep(max(0, min(5, end+args.sample_seconds-time.time())))
                trial.update(measurement_start=start, offered_ended_at=offered_end, load_ended_at=load_end, measurement_end=end,
                             model_version=latest.get("model_version"), forecast_available=latest.get("available"),
                             effective_model=latest.get("effective_model"),
                             forecast_admitted=latest.get("valid"), status="collecting")
                write(folder / "configuration.json", config)
                capture(target, start, end, latest.get("horizon_seconds"), args.sample_seconds)
                trial["status"] = "completed"
                write(folder / "configuration.json", config)
                print(f"Completed {trial_id}: {target}", flush=True)
        config["status"] = "completed"
    except BaseException as exc:
        config.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        try:
            service("loadgen", "/api/v1/stop", {})
        except Exception as stop_error:
            config["stop_error"] = str(stop_error)
        raise
    finally:
        if active_bounds is not None:
            try:
                apply_bounds(active_bounds, active_bounds["minimum"], active_bounds["maximum"], active_directory, "emergency-restore")
            except Exception as restore_error:
                config["scaler_bounds_restore_error"] = str(restore_error)
                if config["status"] == "completed":
                    config["status"] = "cleanup_failed"
        try:
            payload = base64.b64encode(original_boundary.encode()).decode()
            restore = ("from pathlib import Path; import base64; p=Path('/tmp/forecast-history-start'); "
                       f"original=base64.b64decode('{payload}').decode(); "
                       "p.unlink(missing_ok=True) if original == 'ABSENT' else p.write_text(original)")
            kube("-n", "infrapilot", "exec", "deployment/forecast-service", "--", "python", "-c", restore)
            config["history_boundary_restored"] = True
        except Exception as restore_error:
            config["history_boundary_restore_error"] = str(restore_error)
            if config["status"] == "completed":
                config["status"] = "cleanup_failed"
        write(folder / "configuration.json", config)
        print(f"Evidence: {folder}", flush=True)
    if config["status"] == "cleanup_failed":
        raise RuntimeError("Benchmark completed but history-boundary restoration failed; inspect evidence")


if __name__ == "__main__":
    main()
