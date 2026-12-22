"""Summarize recorded Kubernetes measurements without inventing missing values."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
from statistics import fmean, stdev


def percentile(values, fraction):
    return sorted(values)[math.ceil(fraction * len(values)) - 1] if values else None


def number(row, key):
    value = row.get(key)
    try:
        parsed = float(value) if value not in (None, "") else None
    except (ValueError, TypeError):
        return None
    return parsed if parsed is not None and math.isfinite(parsed) else None


def integrate_window(samples, key, start, end, *, maximum_gap_seconds=15):
    """Trapezoidal integral, clipping brackets to the requested UTC-second window.

    Never extrapolates boundary values or bridges missing/oversized gaps. A
    partial observed integral is not a full-window resource estimate.
    """
    if not all(math.isfinite(v) for v in (start, end, maximum_gap_seconds)) or end <= start or maximum_gap_seconds <= 0:
        raise ValueError("Require a finite increasing window and positive maximum gap")
    points = [(number(row, "timestamp"), number(row, key)) for row in samples]
    if any(t is None for t, _ in points):
        raise ValueError("Every sample needs a finite timestamp")
    if any(b[0] <= a[0] for a, b in zip(points, points[1:])):
        raise ValueError("Sample timestamps must strictly increase")
    integral = covered = 0.0
    for (ta, va), (tb, vb) in zip(points, points[1:]):
        left, right = max(start, ta), min(end, tb)
        if right <= left or va is None or vb is None or tb-ta > maximum_gap_seconds:
            continue
        if va < 0 or vb < 0:
            raise ValueError("Resource samples must be nonnegative")
        at_left = va + (vb-va) * (left-ta)/(tb-ta)
        at_right = va + (vb-va) * (right-ta)/(tb-ta)
        integral += (at_left+at_right)/2 * (right-left)
        covered += right-left
    complete = math.isclose(covered, end-start, abs_tol=1e-6)
    return {"observed_integral_value_seconds": integral if covered else None,
            "full_window_integral_value_seconds": integral if complete else None,
            "covered_seconds": covered, "window_seconds": end-start,
            "coverage_fraction": covered/(end-start), "complete": complete}


def capacity_episodes(samples, capacity, start, end, maximum_gap_seconds):
    """Compare offered demand with *ready* capacity at the calibrated rate.

    Uses step (left-value) integration between consecutive in-window samples that
    both carry demand and available replicas; gaps above maximum_gap_seconds are
    skipped, never bridged. A shortage episode is a run of samples where
    ceil(demand/capacity) exceeds available replicas; its duration is the
    scale-up lag the workload experienced at that capacity.
    """
    rows = []
    for row in samples:
        t = number(row, "timestamp")
        demand, ready = number(row, "actual_rps"), number(row, "available_replicas")
        if t is not None and start <= t <= end and demand is not None and ready is not None:
            rows.append((t, demand, ready))
    rows.sort()
    shortage = deficit = excess = covered = 0.0
    episodes, current = [], None
    for (t, demand, ready), (t2, _, _) in zip(rows, rows[1:]):
        dt = t2 - t
        if dt <= 0 or dt > maximum_gap_seconds:
            if current is not None:
                episodes.append(current)
                current = None
            continue
        covered += dt
        required = math.ceil(demand / capacity) if demand > 0 else 0
        if required > ready:
            shortage += dt
            deficit += (demand - ready * capacity) * dt
            current = (current or 0.0) + dt
        else:
            excess += max(0.0, ready - max(required, 1)) * dt
            if current is not None:
                episodes.append(current)
                current = None
    if current is not None:
        episodes.append(current)
    window = end - start
    return {"window_seconds": window, "covered_seconds": covered,
            "coverage_fraction": covered / window if window > 0 else None,
            "seconds_ready_capacity_below_demand": shortage,
            "unserved_demand_request_seconds_at_capacity": deficit,
            "shortage_episodes": len(episodes),
            "mean_shortage_episode_seconds": fmean(episodes) if episodes else 0.0,
            "max_shortage_episode_seconds": max(episodes) if episodes else 0.0,
            "excess_replica_hours_above_need": excess / 3600,
            "basis": "ready replicas x calibrated capacity vs offered demand; step integration, minimum 1 replica needed"}


def summarize_phase2(folder, config):
    """Summarize exact per-trial windows; unknown full-window values stay null."""
    output = {"schema_version": 2, "environment": "local-kubernetes", "run_id": config["run_id"],
              "runner_status": config["status"], "trials": [], "modes": {}}
    plot_rows = []
    capacity = config["arguments"]["capacity_per_pod"]
    gap = config["arguments"].get("sample_seconds", 5) * 2.5
    for trial in config["trials"]:
        directory = folder / trial["trial_id"]
        item = {**trial}
        if trial.get("status") != "completed":
            output["trials"].append(item)
            continue
        with (directory / "measurements.csv").open(encoding="utf-8-sig") as handle:
            samples = list(csv.DictReader(handle))
        result = json.loads((directory / "profile-load.json").read_text(encoding="utf-8-sig"))
        requests = result.get("requests")
        if not isinstance(requests, list):
            output["trials"].append({**item, "status": "incomplete", "error": "Missing request observations"})
            continue
        times = [number(request, "latency_seconds") for request in requests]
        times = [t for t in times if t is not None and t >= 0]
        start, end = trial["measurement_start"], trial["measurement_end"]
        resources = {name: integrate_window(samples, name, start, end, maximum_gap_seconds=gap)
                     for name in ("total_replicas", "namespace_cpu_cores", "namespace_memory_bytes")}
        pods = resources["total_replicas"]
        integral = pods["full_window_integral_value_seconds"]
        # A configured rate is not the rate the generator actually achieved.
        active_end = result.get("offered_ended_at")
        observed_active = active_end-start if active_end is not None else None
        scheduler = result.get("scheduler", result.get("diagnostics", {}))
        scheduled, emitted = scheduler.get("scheduled"), scheduler.get("emitted")
        late = scheduler.get("outcomes", {}).get("generator_late", 0)
        saturated = scheduler.get("outcomes", {}).get("generator_saturated", 0)
        emission_ratio = emitted/scheduled if emitted is not None and scheduled else None
        generator_rejection_ratio = (late+saturated)/scheduled if scheduled else None
        profile = result.get("profile", [])
        expected_slots = sum(item["scheduled_rps"] for item in profile) if profile else None
        generator_valid = (scheduler.get("records_complete") is True and not scheduler.get("record_limit_reached")
                           and not scheduler.get("cancelled") and scheduled == len(requests)
                           and expected_slots is not None and expected_slots == scheduled
                           and emission_ratio is not None and emission_ratio >= .95
                           and generator_rejection_ratio is not None and generator_rejection_ratio <= .01)
        sample_counts = [number(row, "total_replicas") for row in samples]
        sample_counts = [n for n in sample_counts if n is not None]
        matched, seen = [], set()
        tolerance = config["arguments"].get("sample_seconds", 5)/2 + .01
        for row in samples:
            generated, predicted, arrival = (number(row, name) for name in ("forecast_generated_at", "raw_forecast_rps", "forecast_target_at"))
            if None in (generated, predicted, arrival) or generated in seen:
                continue
            seen.add(generated)
            if not start <= arrival <= end:
                continue
            valid = [r for r in samples if number(r, "actual_rps") is not None]
            nearest = min(valid, key=lambda r: abs(float(r["timestamp"])-arrival), default=None)
            if nearest is not None and abs(float(nearest["timestamp"])-arrival) <= tolerance:
                matched.append(predicted-float(nearest["actual_rps"]))
        item.update(status="measured", requests=len(requests), successes=sum(r.get("outcome") == "success" for r in requests),
                    failures=sum(r.get("outcome") != "success" for r in requests),
                    latency_observation_count=len(times),
                    p50_ms=percentile(times, .5)*1000 if times else None,
                    p95_ms=percentile(times, .95)*1000 if times else None,
                    p99_ms=percentile(times, .99)*1000 if times else None,
                    full_window_pod_hours=integral/3600 if integral is not None else None,
                    approximate_pod_hours_in_sampled_window=integral/3600 if integral is not None else None,
                    resource_coverage=resources, min_replicas=min(sample_counts) if sample_counts else None,
                    max_replicas=max(sample_counts) if sample_counts else None,
                    measurement_seconds=end-start, observed_offering_seconds=observed_active,
                    requested_peak_rps=config["arguments"]["peak_rps"],
                    achieved_attempt_rps=emitted/observed_active if emitted is not None and observed_active and observed_active > 0 else None,
                    observed_scheduled_rps=scheduled/observed_active if scheduled is not None and observed_active and observed_active > 0 else None,
                    emission_to_scheduled_ratio=emission_ratio, generator_rejection_ratio=generator_rejection_ratio,
                    expected_scheduled_slots=expected_slots,
                    comparison_eligible=generator_valid,
                    scheduler=scheduler, calibrated_capacity_per_pod=capacity,
                    forecast_pairs=len(matched), approximate_forecast_mae_rps=fmean(abs(v) for v in matched) if matched else None,
                    approximate_forecast_rmse_rps=math.sqrt(fmean(v*v for v in matched)) if matched else None,
                    approximate_forecast_bias_rps=fmean(matched) if matched else None,
                    capacity_comparison=capacity_episodes(samples, capacity, start, end, gap))
        for name, unit in (("namespace_cpu_cores", 1), ("namespace_memory_bytes", 1024**2)):
            measurement = resources[name]
            value = measurement["full_window_integral_value_seconds"]
            output_name = "time_weighted_mean_namespace_memory_mib" if name == "namespace_memory_bytes" else "time_weighted_mean_namespace_cpu_cores"
            item[output_name] = value/(end-start)/unit if value is not None else None
        output["trials"].append(item)
        plot_rows.extend({**row, "mode": trial["trial_id"]} for row in samples)
    # Summaries over repetitions never turn unknown observations into zero.
    for mode in sorted({t["mode"] for t in config["trials"]}):
        measured_trials = [t for t in output["trials"] if t["mode"] == mode and t["status"] == "measured"]
        trials = [t for t in measured_trials if t["comparison_eligible"]]
        aggregate = {"status": "measured" if trials else "incomplete", "repetition_count": len(trials),
                     "generator_invalid_repetitions": len(measured_trials)-len(trials)}
        for field in ("p50_ms", "p95_ms", "p99_ms", "full_window_pod_hours", "approximate_forecast_mae_rps"):
            values = [t[field] for t in trials if t.get(field) is not None]
            aggregate[field] = fmean(values) if values else None
            aggregate[field+"_observed_repetitions"] = len(values)
            aggregate[field+"_range"] = [min(values), max(values)] if values else None
            aggregate[field+"_sample_stddev"] = stdev(values) if len(values) >= 2 else None
        aggregate.update(requests=sum(t["requests"] for t in trials), failures=sum(t["failures"] for t in trials),
                         min_replicas=min((t["min_replicas"] for t in trials if t["min_replicas"] is not None), default=None),
                         max_replicas=max((t["max_replicas"] for t in trials if t["max_replicas"] is not None), default=None),
                         approximate_pod_hours_in_sampled_window=aggregate["full_window_pod_hours"])
        output["modes"][mode] = aggregate
    output["limitations"] = [
        "Resource windows use authoritative workload timestamps and UTC Prometheus query-range samples; no boundary extrapolation or bridging missing segments.",
        "Full-window pod-hours and time-weighted means are null unless all intervals are observed; covered partial integrals remain in resource_coverage.",
        "Prometheus samples approximate replica-seconds, not physical node allocation or Azure billing.",
        "Mode ordering is reproducibly shuffled; each trial has identical seeded warmup and an independent forecast-history boundary.",
        "CPU rate uses a one-minute lookback, which includes prelude observations near the window start.",
        "Forecast errors use the explicit model target timestamp (last input evaluation time plus horizon), not generation time plus horizon, matched within half a sample step.",
        "Forecast error evaluates raw available predictions, including predictions rejected by admission, to avoid selecting only admitted forecasts.",
        "Achieved attempt rate requires the scheduler active-window endpoint; missing scheduler data is not inferred from requested RPS.",
        "Two or a few repetitions do not establish statistical significance or enterprise generalization.",
    ]
    return output, plot_rows


def summarize(folder):
    configuration = json.loads((folder / "configuration.json").read_text(encoding="utf-8-sig"))
    if "trials" in configuration:
        return summarize_phase2(folder, configuration)
    with (folder / "replicas.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    summary = {"schema_version": 2, "environment": "local-kubernetes", "run_id": configuration["run_id"],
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
        start, end = float(samples[0]["timestamp"]), float(samples[-1]["timestamp"])
        pod_integral = integrate_window(samples, "total_replicas", start, end,
                                        maximum_gap_seconds=configuration.get("maximum_sample_gap_seconds", 15))
        pod_seconds = pod_integral["observed_integral_value_seconds"]
        below_seconds = 0
        for a, b in zip(samples, samples[1:]):
            dt = float(b["timestamp"]) - float(a["timestamp"])
            count_a, count_b = number(a, "total_replicas"), number(b, "total_replicas")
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
            "approximate_pod_hours_in_sampled_window": pod_seconds / 3600 if pod_seconds is not None else None,
            "pod_hours_coverage": pod_integral,
            "full_window_pod_hours": pod_integral["full_window_integral_value_seconds"] / 3600 if pod_integral["complete"] else None,
            "measurement_window": {"start": start, "end": end, "source": "legacy first/last CSV samples; excludes unobserved boundaries"},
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
        p95_text = f"{data['p95_ms']:.3f}" if data.get('p95_ms') is not None else "unavailable"
        lines.append(f"| {mode} | {data['requests']} | {data['failures']} | {p95_text} | {data['min_replicas']}–{data['max_replicas']} | {hours_text} | {mae_text} |")
    lines += ["", "These measurements do not establish predictive performance or cost improvements.", "", *[f"- {item}" for item in summary["limitations"]], ""]
    (args.folder / "report.md").write_text("\n".join(lines), encoding="utf-8")
    if args.plot:
        os.environ.setdefault("MPLCONFIGDIR", str(args.folder.resolve() / ".matplotlib"))
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        figure, axes = plt.subplots(2, 1, figsize=(10, 7))
        for mode in sorted({row["mode"] for row in rows}):
            samples = [row for row in rows if row["mode"] == mode]
            if not samples:
                continue
            start = float(samples[0]["timestamp"])
            axes[0].plot([float(r["timestamp"])-start for r in samples],
                         [number(r, "total_replicas") for r in samples], label=mode)
        measured = [(mode, values) for mode, values in summary["modes"].items() if values["status"] == "measured" and values.get("p95_ms") is not None]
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
