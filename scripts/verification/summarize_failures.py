"""Tabulate saved failure-injection snapshots into an evidence timeline.

Reads only the raw snapshots written by phase2_failures.py. Reports what was
observed; it does not decide whether behaviour was acceptable.
"""
import argparse
import json
from pathlib import Path


def condition(obj, kind):
    for item in (obj or {}).get("status", {}).get("conditions", []) or []:
        if item.get("type") == kind:
            return item.get("status"), item.get("reason")
    return None, None


def row(snapshot, started_at):
    scaler, hpa, workload = snapshot.get("scaler", {}), snapshot.get("hpa", {}), snapshot.get("workload", {})
    pods = [p for p in snapshot.get("pods", {}).get("items", []) if p["metadata"]["name"].startswith("demo-app-")]
    health = scaler.get("status", {}).get("health", {}) or {}
    forecast, overview = snapshot.get("forecast", {}), snapshot.get("overview", {})
    recommendation = overview.get("recommendation") or {}
    able = condition(hpa, "ScalingActive")
    return {
        "elapsed_s": round(snapshot["timestamp"] - started_at),
        "offered_rps": (overview.get("actual_rps") or {}).get("value"),
        "forecast_rps_admitted": (overview.get("forecast_rps") or {}).get("value"),
        "forecast_raw": forecast.get("demand_rps"),
        "forecast_reason": forecast.get("admission_reason") or forecast.get("error"),
        "scaler_failures": {k: v.get("numberOfFailures") for k, v in health.items()} or None,
        "keda_fallback": condition(scaler, "Fallback")[0],
        "hpa_scaling_active": able[0],
        "hpa_desired": hpa.get("status", {}).get("desiredReplicas"),
        "spec_replicas": workload.get("spec", {}).get("replicas"),
        "available": workload.get("status", {}).get("availableReplicas", 0),
        "pending_pods": sum(p.get("status", {}).get("phase") == "Pending" for p in pods),
        "api_recommendation": recommendation.get("replicas"),
        "api_capacity_limited": recommendation.get("capacity_limited"),
        "platform_health": overview.get("platform_health"),
    }


def summarize(folder):
    folder = Path(folder)
    config = json.loads((folder / "configuration.json").read_text(encoding="utf-8"))
    started = config["started_at"]
    names = sorted((p for p in folder.glob("snapshot-*.json")),
                   key=lambda p: (p.stem != "snapshot-baseline", p.stem == "snapshot-restored",
                                  int(p.stem.split("-")[1]) if p.stem.split("-")[1].isdigit() else 0))
    rows = []
    for path in names:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        rows.append({"label": path.stem.removeprefix("snapshot-"), **row(snapshot, started)})
    warnings = set()
    for path in names:
        for event in json.loads(path.read_text(encoding="utf-8")).get("events", {}).get("items", []):
            stamp = event.get("lastTimestamp") or event.get("eventTime") or ""
            if event.get("type") == "Warning":
                warnings.add((stamp, event.get("reason"), event.get("involvedObject", {}).get("name"),
                              (event.get("message") or "")[:160]))
    return {"case": config["case"], "status": config["status"],
            "configuration_restored": config.get("configuration_restored"),
            "started_at": started, "ended_at": config.get("ended_at"), "timeline": rows,
            "load_outcome": config.get("load_outcome"),
            "warning_events": [dict(zip(("time", "reason", "object", "message"), w)) for w in sorted(warnings)]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    for folder in args.folders:
        result = summarize(folder)
        (Path(folder) / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        if args.json:
            print(json.dumps(result, indent=2))
            continue
        print(f"\n## {result['case']} — runner status {result['status']}, restored={result['configuration_restored']}")
        columns = ["label", "elapsed_s", "offered_rps", "forecast_raw", "forecast_rps_admitted", "forecast_reason",
                   "scaler_failures", "keda_fallback", "hpa_scaling_active", "hpa_desired", "spec_replicas",
                   "available", "pending_pods", "api_recommendation", "api_capacity_limited"]
        print(" | ".join(columns))
        for item in result["timeline"]:
            print(" | ".join(str(round(item[c], 2) if isinstance(item[c], float) else item[c]) for c in columns))
        outcome = result.get("load_outcome") or {}
        if outcome.get("scheduler"):
            print(f"  load outcomes: {outcome['scheduler'].get('outcomes')} p95={outcome.get('p95_seconds')}")
        relevant = [w for w in result["warning_events"] if w["time"] >= time_iso(result["started_at"])]
        for warning in relevant[-8:]:
            print(f"  WARN {warning['time']} {warning['reason']} {warning['object']}: {warning['message']}")


def time_iso(seconds):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


if __name__ == "__main__":
    main()
