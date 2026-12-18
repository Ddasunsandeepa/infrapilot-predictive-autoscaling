"""Summarize recorded Kubernetes measurements without inventing missing values."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
from statistics import fmean


def percentile(values, fraction):
    return sorted(values)[math.ceil(fraction * len(values)) - 1] if values else None


def number(row, key):
    value = row.get(key)
    parsed = float(value) if value not in (None, "") else None
    return parsed if parsed is not None and math.isfinite(parsed) else None


def summarize(folder):
    configuration = json.loads((folder / "configuration.json").read_text(encoding="utf-8-sig"))
    rows = list(csv.DictReader((folder / "replicas.csv").open(encoding="utf-8-sig")))
    summary = {"environment": "local-kubernetes", "run_id": configuration["run_id"],
               "runner_status": configuration.get("status", "unknown"), "modes": {}}
    for mode in configuration["modes"]:
        samples = [row for row in rows if row["mode"] == mode]
        result_path = folder / f"{mode}-load.json"
        if not samples or not result_path.exists():
            summary["modes"][mode] = {"status": "incomplete"}
            continue
        result = json.loads(result_path.read_text(encoding="utf-8-sig"))
        requests = result["requests"]
        latencies = [request["latency_seconds"] for request in requests]
        pod_seconds = 0
        below_seconds = 0
        for a, b in zip(samples, samples[1:]):
            dt = float(b["timestamp"]) - float(a["timestamp"])
            count_a, count_b = number(a, "total_replicas"), number(b, "total_replicas")
            if count_a is not None and count_b is not None:
                pod_seconds += (count_a + count_b) / 2 * dt
            actual, ready = number(a, "actual_rps"), number(a, "available_replicas")
            if actual is not None and ready is not None and ready < math.ceil(actual / 10):
                below_seconds += dt
        forecast_errors, seen = [], set()
        for row in samples:
            generated, predicted = number(row, "forecast_generated_at"), number(row, "forecast_rps")
            if generated is None or predicted is None or generated in seen:
                continue
            seen.add(generated)
            target = generated + float(row["horizon_seconds"])
            candidates = [candidate for candidate in samples if number(candidate, "actual_rps") is not None]
            nearest = min(candidates, key=lambda candidate: abs(float(candidate["timestamp"]) - target), default=None)
            if nearest and abs(float(nearest["timestamp"]) - target) <= 8:
                forecast_errors.append(predicted - float(nearest["actual_rps"]))
        counts = [number(row, "total_replicas") for row in samples]
        counts = [value for value in counts if value is not None]
        peak = configuration["profile"]["peak_rps"]
        peak_rows = [row for row in samples if (number(row, "actual_rps") or 0) >= peak]
        peak_started = float(peak_rows[0]["timestamp"]) if peak_rows else None
        capacity_rows = [row for row in samples if peak_started is not None
                         and float(row["timestamp"]) >= peak_started
                         and (number(row, "available_replicas") or 0) >= math.ceil(peak / 10)]
        capacity_delay = float(capacity_rows[0]["timestamp"]) - peak_started if capacity_rows else None
        cpu = [number(row, "namespace_cpu_cores") for row in samples]
        memory = [number(row, "namespace_memory_bytes") for row in samples]
        cpu, memory = [v for v in cpu if v is not None], [v for v in memory if v is not None]
        summary["modes"][mode] = {
            "status": "measured", "requests": len(requests),
            "successes": sum(request["outcome"] == "success" for request in requests),
            "failures": sum(request["outcome"] != "success" for request in requests),
            "p50_ms": percentile(latencies, .5) * 1000 if latencies else None,
            "p95_ms": percentile(latencies, .95) * 1000 if latencies else None,
            "p99_ms": percentile(latencies, .99) * 1000 if latencies else None,
            "sample_count": len(samples), "min_replicas": min(counts) if counts else None,
            "max_replicas": max(counts) if counts else None,
            "approximate_pod_hours_in_sampled_window": pod_seconds / 3600 if counts else None,
            "seconds_below_illustrative_capacity": below_seconds,
            "seconds_from_first_peak_sample_to_illustrative_peak_capacity": capacity_delay,
            "observed_total_replica_transitions": sum(a != b for a, b in zip(counts, counts[1:])),
            "mean_namespace_cpu_cores": fmean(cpu) if cpu else None,
            "mean_namespace_memory_mib": fmean(memory) / 1024**2 if memory else None,
            "forecast_pairs": len(forecast_errors),
            "approximate_forecast_mae_rps": fmean(abs(v) for v in forecast_errors) if forecast_errors else None,
            "approximate_forecast_rmse_rps": math.sqrt(fmean(v*v for v in forecast_errors)) if forecast_errors else None,
            "approximate_forecast_bias_rps": fmean(forecast_errors) if forecast_errors else None,
        }
    summary["limitations"] = [
        "One sequential run per mode on one local cluster; no confidence intervals or enterprise generalization.",
        "Forecast history is shared and differs across sequential runs; forecast comparisons are exploratory.",
        "Capacity threshold10 RPS/pod is illustrative, not calibrated; below-capacity time is a policy proxy.",
        "Pod-hours approximate trapezoidal integration of sampled total Deployment replicas, excluding warmup.",
        "Forecast errors match unique generation timestamps + horizon to nearest offered-demand sample within8s.",
        "Latency percentiles use nearest rank on recorded client requests; pod-hours are not Azure billing.",
        "Synthetic training season600s differs from the load generator periodic scenario60s; no forecast-gain claim.",
    ]
    return summary, rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    summary, rows = summarize(args.folder)
    (args.folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    lines = ["# Actual local Kubernetes smoke comparison", "", f"Run: `{summary['run_id']}`; runner: {summary['runner_status']}.", "",
             "| Mode | Requests | Failures | P95 ms | Replica range | Approx pod-hours | Forecast MAE RPS |", "| --- | ---: | ---: | ---: | --- | ---: | ---: |"]
    for mode, data in summary["modes"].items():
        if data["status"] != "measured":
            lines.append(f"| {mode} | Incomplete | | | | | |")
            continue
        mae = data["approximate_forecast_mae_rps"]
        mae_text = f"{mae:.3f}" if mae is not None else "unavailable"
        hours = data["approximate_pod_hours_in_sampled_window"]
        hours_text = f"{hours:.5f}" if hours is not None else "unavailable"
        lines.append(f"| {mode} | {data['requests']} | {data['failures']} | {data['p95_ms']:.3f} | {data['min_replicas']}–{data['max_replicas']} | {hours_text} | {mae_text} |")
    lines += ["", "These measurements do not establish predictive performance or cost improvements.", "", *[f"- {item}" for item in summary["limitations"]], ""]
    (args.folder / "report.md").write_text("\n".join(lines), encoding="utf-8")
    if args.plot:
        os.environ.setdefault("MPLCONFIGDIR", str(args.folder.resolve() / ".matplotlib"))
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        figure, axes = plt.subplots(2, 1, figsize=(10, 7))
        for mode in summary["modes"]:
            samples = [row for row in rows if row["mode"] == mode]
            if not samples:
                continue
            start = float(samples[0]["timestamp"])
            axes[0].plot([float(r["timestamp"])-start for r in samples],
                         [number(r, "total_replicas") for r in samples], label=mode)
        measured = [(mode, values) for mode, values in summary["modes"].items() if values["status"] == "measured"]
        axes[1].bar([mode for mode, _ in measured], [data["p95_ms"] for _, data in measured])
        axes[0].set(xlabel="Seconds since first sample", ylabel="Deployment replicas", title="Actual local scaling: single exploratory runs")
        axes[0].legend()
        axes[1].set(ylabel="Client P95 latency (ms)", title="Same bounded synthetic HTTP profile; no statistical claim")
        figure.tight_layout()
        figure.savefig(args.folder / "comparison.png", dpi=160)
        plt.close(figure)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
