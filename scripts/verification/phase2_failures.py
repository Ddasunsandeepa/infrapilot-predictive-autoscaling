"""Opt-in bounded local failure injection with exact restoration and raw evidence.

Prometheus target failure changes only scaler metadata to a closed Service port;
it forces new client connections without touching Prometheus or its TSDB.
"""
import argparse
import base64
import json
import math
import os
import time

try:
    from .phase2_benchmark import ROOT, CONTEXT, assert_local, kube, service, write
except ImportError:  # direct CLI entry point
    from phase2_benchmark import ROOT, CONTEXT, assert_local, kube, service, write


def patch(resource, name, operations, directory, label):
    path = directory / f"{label}.json"
    write(path, operations)
    kube("-n", "infrapilot", "patch", resource, name, "--type=json", "--patch-file", str(path))


def snapshot(directory, label):
    result = {"timestamp": time.time()}
    for name, resource, target in (("scaler", "scaledobject", "demo-autoscaler"),
                                   ("hpa", "hpa", "keda-hpa-demo-autoscaler"),
                                   ("workload", "deployment", "demo-app"),
                                   ("pods", "pods", None), ("events", "events", None)):
        try:
            args = ["-n", "infrapilot", "get", resource]
            if target:
                args.append(target)
            result[name] = json.loads(kube(*args, "-o", "json"))
        except RuntimeError as exc:
            result[name] = {"error": str(exc)}
    try:
        result["overview"] = service("platform-api", "/api/v1/overview")
    except RuntimeError as exc:
        result["overview"] = {"error": str(exc)}
    try:
        result["forecast"] = service("forecast-service", "/api/v1/forecast/latest")
    except RuntimeError as exc:
        result["forecast"] = {"error": str(exc)}
    write(directory / f"snapshot-{label}.json", result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=["scaler-prometheus-unreachable", "predictor-unavailable", "stale-prediction", "unschedulable-cpu", "unexpected-spike", "saturation"])
    parser.add_argument("--execute", action="store_true", help="Required acknowledgement of local fault injection")
    parser.add_argument("--duration", type=int, default=90)
    parser.add_argument("--peak-rps", type=int, default=100)
    args = parser.parse_args()
    if not args.execute or not 15 <= args.duration <= 180 or not 1 <= args.peak_rps <= 100:
        parser.error("Use --execute with duration15..180seconds and peak1..100RPS")
    if args.case == "stale-prediction" and args.duration < 60:
        parser.error("Staleness observation requires at least60seconds to exceed45second freshness")
    os.environ["PATH"] = str(ROOT / ".tools") + os.pathsep + os.environ["PATH"]
    assert_local()
    scaler = json.loads(kube("-n", "infrapilot", "get", "scaledobject", "demo-autoscaler", "-o", "json"))
    if len(scaler["spec"]["triggers"]) != 2:
        parser.error("Expected a single hybrid ScaledObject with two triggers")
    directory = ROOT / "results" / (f"phase2-failure-{args.case}-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    directory.mkdir(parents=True)
    state = {"case": args.case, "started_at": time.time(), "status": "running", "context": CONTEXT}
    restore = None
    write(directory / "configuration.json", state)
    snapshot(directory, "baseline")
    try:
        if args.case == "scaler-prometheus-unreachable":
            triggers = scaler["spec"]["triggers"]
            operations = [{"op": "replace", "path": f"/spec/triggers/{i}/metadata/serverAddress",
                           "value": "http://prometheus-server.infrapilot.svc.cluster.local:1"} for i in range(len(triggers))]
            restore = lambda: patch("scaledobject", "demo-autoscaler", [{"op": "replace", "path": "/spec/triggers", "value": triggers}], directory, "restore-triggers")
            patch("scaledobject", "demo-autoscaler", operations, directory, "inject-unreachable-targets")
        elif args.case == "predictor-unavailable":
            deployment = json.loads(kube("-n", "infrapilot", "get", "deployment", "forecast-service", "-o", "json"))
            replicas = deployment["spec"]["replicas"]
            restore = lambda: kube("-n", "infrapilot", "scale", "deployment/forecast-service", f"--replicas={replicas}")
            kube("-n", "infrapilot", "scale", "deployment/forecast-service", "--replicas=0")
        elif args.case == "stale-prediction":
            latest = service("forecast-service", "/api/v1/forecast/latest")
            if not latest.get("available"):
                raise RuntimeError("Need a fresh raw prediction before pausing refresh")
            deployment = json.loads(kube("-n", "infrapilot", "get", "deployment", "forecast-service", "-o", "json"))
            variables = deployment["spec"]["template"]["spec"]["containers"][0].get("env", [])
            path = next((entry.get("value") for entry in variables if entry["name"] == "FORECAST_REFRESH_PAUSE_FILE"), None)
            if not path or not path.startswith("/tmp/") or ".." in path.split("/"):
                raise RuntimeError("Root must enable an opt-in FORECAST_REFRESH_PAUSE_FILE under /tmp first")
            encoded = base64.b64encode(path.encode()).decode()
            create = f"from pathlib import Path; import base64; p=Path(base64.b64decode('{encoded}').decode()); p.open('x').close()"
            kube("-n", "infrapilot", "exec", "deployment/forecast-service", "--", "python", "-c", create)
            remove = f"from pathlib import Path; import base64; Path(base64.b64decode('{encoded}').decode()).unlink()"
            restore = lambda: kube("-n", "infrapilot", "exec", "deployment/forecast-service", "--", "python", "-c", remove)
        elif args.case == "unschedulable-cpu":
            deployment = json.loads(kube("-n", "infrapilot", "get", "deployment", "demo-app", "-o", "json"))
            containers = deployment["spec"]["template"]["spec"]["containers"]
            node = json.loads(kube("get", "node", "infrapilot-control-plane", "-o", "json"))
            cpu = node["status"]["allocatable"]["cpu"]
            cores = float(cpu[:-1])/1000 if cpu.endswith("m") else float(cpu)
            impossible = str(math.ceil(cores)+1)
            operations = []
            for index, container in enumerate(containers):
                resources = json.loads(json.dumps(container["resources"]))
                resources["requests"]["cpu"] = resources["limits"]["cpu"] = impossible
                operations.append({"op": "replace", "path": f"/spec/template/spec/containers/{index}/resources", "value": resources})
            restore = lambda: patch("deployment", "demo-app", [{"op": "replace", "path": "/spec/template/spec/containers", "value": containers}], directory, "restore-containers")
            patch("deployment", "demo-app", operations, directory, "inject-impossible-cpu-request")
        if args.case != "scaler-prometheus-unreachable":
            profile = {"scenario": "spike" if args.case == "unexpected-spike" else "constant", "duration": args.duration,
                       "peak_rps": args.peak_rps, "seed": 42, "delay_ms": 500, "cpu_iterations": 100000}
            accepted = service("loadgen", "/api/v1/start", profile)
            state["load_run_id"] = accepted.get("run_id")
            write(directory / "load-accepted.json", accepted)
        deadline = time.monotonic()+args.duration
        index = 0
        while time.monotonic() < deadline:
            time.sleep(min(10, max(0, deadline-time.monotonic())))
            snapshot(directory, str(index))
            index += 1
        if args.case != "scaler-prometheus-unreachable":
            # Keep the generator's own outcome record: user-visible errors and latency.
            drain = time.monotonic() + 45
            while service("loadgen", "/api/v1/status").get("running") and time.monotonic() < drain:
                time.sleep(3)
            result = service("loadgen", "/api/v1/results")
            if result.get("run_id") == state.get("load_run_id"):
                latencies = sorted(r["latency_seconds"] for r in result.get("requests", [])
                                   if isinstance(r.get("latency_seconds"), (int, float)))
                state["load_outcome"] = {
                    "scheduler": result.get("scheduler"),
                    "p95_seconds": latencies[math.ceil(.95*len(latencies))-1] if latencies else None}
            else:
                state["load_outcome"] = {"error": "Load result identity mismatch or still running"}
        state["status"] = "observations_completed"
    except BaseException as exc:
        state.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        if restore is not None:
            try:
                restore()
                state["configuration_restored"] = True
            except Exception as exc:
                state["restore_error"] = str(exc)
        try:
            service("loadgen", "/api/v1/stop", {})
        except Exception as exc:
            state["stop_error"] = str(exc)
        state["ended_at"] = time.time()
        if "restore_error" in state or "stop_error" in state:
            state["status"] = "cleanup_failed"
        write(directory / "configuration.json", state)
        snapshot(directory, "restored")
        print(f"Raw evidence: {directory}", flush=True)
    if state["status"] == "cleanup_failed":
        raise RuntimeError("Local fault cleanup failed; inspect saved restoration errors")
    # Observations are evidence, not a pre-written success verdict.


if __name__ == "__main__":
    main()
