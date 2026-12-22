"""Record an observed demand series from the live local pipeline for model training.

Drives the local load generator with a bounded recurring profile, then exports the
offered-demand series that Prometheus actually scraped (not the generator's
schedule) on a regular grid. Missing or irregular samples fail the export rather
than being filled in. Mutates nothing except starting/stopping local synthetic load.
"""
import argparse
import csv
import json
import os
import subprocess
import time

try:
    from .phase2_benchmark import ROOT, CONTEXT, assert_local, service, wait_load, write
except ImportError:  # direct CLI entry point
    from phase2_benchmark import ROOT, CONTEXT, assert_local, service, wait_load, write

import sys
sys.path.insert(0, str(ROOT))
from infrapilot.forecasting.collect import QUERIES, collect  # noqa: E402

PROXY_PORT = 8011
PROMETHEUS = (f"http://127.0.0.1:{PROXY_PORT}/api/v1/namespaces/infrapilot/"
              "services/prometheus-server:80/proxy")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--duration", type=int, default=1800)
    parser.add_argument("--period-seconds", type=int, default=300)
    parser.add_argument("--peak-rps", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--step", type=int, default=10)
    parser.add_argument("--output", default="config/training/observed-periodic.csv")
    args = parser.parse_args()
    if (not args.execute or not 600 <= args.duration <= 1800 or not 30 <= args.period_seconds <= 1800
            or not 1 <= args.peak_rps <= 100 or args.step != 10):
        parser.error("Use --execute, duration600..1800, period30..1800, peak1..100 and step10")
    os.environ["PATH"] = str(ROOT / ".tools") + os.pathsep + os.environ["PATH"]
    assert_local()
    folder = ROOT / "results" / ("training-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    folder.mkdir(parents=True)
    profile = {"scenario": "periodic", "duration": args.duration, "peak_rps": args.peak_rps,
               "period_seconds": args.period_seconds, "seed": args.seed,
               "delay_ms": 500, "cpu_iterations": 100000}
    write(folder / "profile.json", profile)
    accepted = service("loadgen", "/api/v1/start", profile)
    try:
        result = wait_load(folder, "collection", args.duration + 120, interval=15,
                           expected_run_id=accepted["run_id"])
    except BaseException:
        service("loadgen", "/api/v1/stop", {})
        raise
    write(folder / "scheduler.json", result.get("scheduler", {}))
    # Start one full step after the first scrape can exist; end at offering end.
    start = (int(result["started_at"]) // args.step + 2) * args.step
    end = (int(result["offered_ended_at"]) // args.step) * args.step
    time.sleep(30)  # allow the final scrapes to land
    proxy = subprocess.Popen(["kubectl", "--context", CONTEXT, "proxy", f"--port={PROXY_PORT}"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        rows = collect(PROMETHEUS, start, end, args.step)
    finally:
        proxy.terminate()
        proxy.wait(timeout=10)
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", *QUERIES], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    write(folder / "export.json", {"output": args.output, "rows": len(rows), "start": start, "end": end,
                                   "profile": profile, "run_id": accepted["run_id"]})
    print(json.dumps({"rows": len(rows), "output": args.output, "evidence": str(folder)}))


if __name__ == "__main__":
    main()
