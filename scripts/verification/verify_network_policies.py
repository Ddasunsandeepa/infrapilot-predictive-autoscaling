"""Verify ingress NetworkPolicies by connecting from inside real pods.

Each check execs a short connection attempt in a source pod. Allowed paths must
succeed; paths outside the allow-list must fail. Read-only: no resource changes.
Requires a CNI that enforces NetworkPolicy (kindnet does in kind >= 0.24).
"""
import json
import os
import sys

try:
    from .phase2_benchmark import ROOT, assert_local, kube
except ImportError:  # direct CLI entry point
    from phase2_benchmark import ROOT, assert_local, kube

PY = "import urllib.request,sys\ntry:\n urllib.request.urlopen(sys.argv[1],timeout=3).read(64); print('OPEN')\nexcept Exception as e:\n print('BLOCKED' if 'timed out' in str(e) or 'timeout' in type(e).__name__.lower() else 'ERROR '+type(e).__name__+': '+str(e)[:80])"

# (source deployment, URL, expected) — expected True means the path must be open.
CHECKS = [
    ("loadgen", "http://demo-app:8000/health", True),
    ("platform-api", "http://prometheus-server:80/-/ready", True),
    ("platform-api", "http://forecast-service:8000/health", True),
    ("forecast-service", "http://prometheus-server:80/-/ready", True),
    ("frontend", "http://platform-api:8000/health", True),
    ("demo-app", "http://prometheus-server:80/-/ready", False),
    ("demo-app", "http://forecast-service:8000/health", False),
    ("frontend", "http://demo-app:8000/health", False),
    ("loadgen", "http://platform-api:8000/health", False),
    ("forecast-service", "http://loadgen:8000/health", False),
]


def attempt(source, url):
    if source == "frontend":  # nginx Alpine image: BusyBox wget, no Python
        try:
            kube("-n", "infrapilot", "exec", f"deployment/{source}", "--", "wget", "-q", "-T", "3", "-O", "/dev/null", url, timeout=30)
            return "OPEN"
        except RuntimeError as exc:
            return "BLOCKED" if "timed out" in str(exc) or "timeout" in str(exc).lower() else f"ERROR {str(exc)[:80]}"
    return kube("-n", "infrapilot", "exec", f"deployment/{source}", "--", "python", "-c", PY, url, timeout=30).strip()


def main():
    os.environ["PATH"] = str(ROOT / ".tools") + os.pathsep + os.environ["PATH"]
    assert_local()
    results, failures = [], 0
    for source, url, expected in CHECKS:
        outcome = attempt(source, url)
        passed = (outcome == "OPEN") if expected else (outcome == "BLOCKED")
        failures += not passed
        results.append({"source": source, "url": url, "expected": "open" if expected else "blocked",
                        "observed": outcome, "passed": passed})
        print(f"{'PASS' if passed else 'FAIL'}  {source:17} -> {url:42} expected {'open' if expected else 'blocked':7} observed {outcome}")
    # Node-originated service-proxy paths used by the verification tooling.
    for name, path in (("platform-api", "/health"), ("loadgen", "/health"), ("forecast-service", "/health")):
        try:
            kube("get", "--raw", f"/api/v1/namespaces/infrapilot/services/{name}:8000/proxy{path}", timeout=30)
            ok = True
        except RuntimeError:
            ok = False
        failures += not ok
        results.append({"source": "apiserver-proxy", "url": f"{name}{path}", "expected": "open", "observed": "OPEN" if ok else "FAILED", "passed": ok})
        print(f"{'PASS' if ok else 'FAIL'}  {'apiserver-proxy':17} -> {name+path:42} expected open    observed {'OPEN' if ok else 'FAILED'}")
    scaler = json.loads(kube("-n", "infrapilot", "get", "scaledobject", "-o", "json"))["items"]
    health = scaler[0]["status"].get("health", {}) if scaler else {}
    print("KEDA scaler health:", json.dumps(health))
    print(json.dumps({"checks": len(results), "failures": failures}))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
