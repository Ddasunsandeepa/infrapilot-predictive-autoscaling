"""Measure a bounded single-pod workload; never changes scaling configuration."""
import argparse
import math
import os
import time

try:
    from .phase2_benchmark import ROOT, assert_local, kube, service, wait_load, write
except ImportError:  # direct CLI entry point
    from phase2_benchmark import ROOT, assert_local, kube, service, wait_load, write
import json
import hashlib


def evaluate(result, requested_rps, slo_seconds=.75):
    scheduler = result.get("scheduler", {})
    requests = result.get("requests", [])
    scheduled = scheduler.get("scheduled")
    emitted = scheduler.get("emitted")
    active = scheduler.get("active_seconds")
    latencies = sorted(r["latency_seconds"] for r in requests
                       if isinstance(r.get("latency_seconds"), (float, int)) and math.isfinite(r["latency_seconds"]))
    errors = sum(r.get("outcome") != "success" for r in requests)
    p95 = latencies[math.ceil(.95*len(latencies))-1] if latencies else None
    error_ratio = errors/scheduled if scheduled else None
    achieved = emitted/active if emitted is not None and active and active > 0 else None
    complete = bool(scheduler.get("records_complete")) and not scheduler.get("record_limit_reached") and not scheduler.get("cancelled")
    valid = complete and scheduled == len(requests) and achieved is not None
    passed = bool(valid and achieved >= .95*requested_rps and error_ratio is not None and error_ratio <= .01 and p95 is not None and p95 <= slo_seconds)
    return {"requested_rps": requested_rps, "scheduled": scheduled, "emitted": emitted,
            "active_seconds": active, "achieved_emitted_rps": achieved, "error_ratio": error_ratio,
            "p95_seconds": p95, "generator_records_valid": valid, "passes": passed}


def select_capacity(stages, headroom=.2):
    """Choose the highest rate whose every repeat passed AND every lower tested
    rate passed. A pass above a failing rate is reported as nonmonotonic and
    never selected, so one lucky stage cannot inflate capacity."""
    by_rate = {}
    for stage in stages:
        by_rate.setdefault(stage["requested_rps"], []).append(bool(stage["passes"]))
    rates = sorted(by_rate)
    rate_passes = {rate: all(by_rate[rate]) for rate in rates}
    highest = None
    for rate in rates:
        if not rate_passes[rate]:
            break
        highest = rate
    first_failure = next((rate for rate in rates if not rate_passes[rate]), None)
    nonmonotonic = sorted(rate for rate in rates if first_failure is not None and rate > first_failure and rate_passes[rate])
    return {"highest_passing_rps": highest,
            "first_failing_rps": first_failure,
            "capacity_per_pod": math.floor(highest*(1-headroom)) if highest else None,
            "lower_bound_only": first_failure is None,
            "nonmonotonic_passing_rps": nonmonotonic,
            "per_rate": {str(rate): {"repeats": len(by_rate[rate]), "passes": sum(by_rate[rate])} for rate in rates}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--stage-seconds", type=int, default=30)
    parser.add_argument("--stages", type=int, nargs="+", default=[10, 25, 40, 60, 80, 100])
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if (not args.execute or not 10 <= args.stage_seconds <= 60 or not 1 <= args.repeats <= 5
            or not all(1 <= rate <= 100 for rate in args.stages) or len(set(args.stages)) != len(args.stages)):
        parser.error("Use --execute, stage-seconds10..60, repeats1..5 and unique stages1..100RPS")
    os.environ["PATH"] = str(ROOT / ".tools") + os.pathsep + os.environ["PATH"]
    assert_local()
    deployment = json.loads(kube("-n", "infrapilot", "get", "deployment", "demo-app", "-o", "json"))
    if deployment["spec"]["replicas"] != 1 or deployment.get("status", {}).get("availableReplicas") != 1:
        parser.error("Root must first isolate exactly one ready fixed application replica")
    for resource in ("hpa", "scaledobject"):
        objects = json.loads(kube("-n", "infrapilot", "get", resource, "-o", "json"))["items"]
        if any(obj.get("spec", {}).get("scaleTargetRef", {}).get("name") == "demo-app" for obj in objects):
            parser.error("Remove the workload autoscaler before single-pod calibration")
    folder = ROOT / "results" / ("calibration-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    folder.mkdir(parents=True)
    report = {"status": "running", "profile": {"delay_ms": 500, "cpu_iterations": 100000},
              "stage_seconds": args.stage_seconds, "headroom_fraction": .2, "slo_p95_seconds": .75,
              "criteria": "records complete; emitted/active_seconds >=95% requested; errors <=1%; p95<=750ms", "stages": []}
    template_hash = hashlib.sha256(json.dumps(deployment["spec"]["template"], sort_keys=True).encode()).hexdigest()
    report["workload_template_sha256"] = template_hash
    write(folder / "workload.json", deployment)
    try:
        report["stage_rates"], report["repeats"] = sorted(args.stages), args.repeats
        for repeat, rps in [(r, rate) for r in range(1, args.repeats+1) for rate in sorted(args.stages)]:
            current = json.loads(kube("-n", "infrapilot", "get", "deployment", "demo-app", "-o", "json"))
            if current["spec"]["replicas"] != 1 or hashlib.sha256(json.dumps(current["spec"]["template"], sort_keys=True).encode()).hexdigest() != template_hash:
                raise RuntimeError("Workload changed during single-pod calibration")
            profile = {"scenario": "constant", "duration": args.stage_seconds, "peak_rps": rps,
                       "seed": 42, "delay_ms": 500, "cpu_iterations": 100000}
            accepted = service("loadgen", "/api/v1/start", profile)
            result = wait_load(folder, f"stage-{rps}-r{repeat}", args.stage_seconds+30)
            if accepted.get("run_id") != result.get("run_id"):
                raise RuntimeError("Load result does not match accepted stage identity")
            report["stages"].append({**evaluate(result, rps), "repeat": repeat})
            write(folder / "calibration.json", report)
            time.sleep(5)  # let in-flight work and probes settle between stages
        report.update(status="completed", **select_capacity(report["stages"], report["headroom_fraction"]),
                      limitations=f"{args.repeats} sequential run(s) per stage; local pod/profile/image only; not a universal per-pod capacity")
    except BaseException as exc:
        report.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        try:
            service("loadgen", "/api/v1/stop", {})
        except Exception as stop_error:
            report["stop_error"] = str(stop_error)
        raise
    finally:
        write(folder / "calibration.json", report)
        print(f"Calibration evidence: {folder / 'calibration.json'}", flush=True)


if __name__ == "__main__":
    main()
