# Technical demonstration (8 minutes)

Audience: engineers and technical reviewers. Goal: show a working, evidence-driven
predictive-autoscaling POC, and be explicit about what it does **not** show.

## Before the session (not on the clock, about 20 min)

Keep the laptop **on AC power with the lid open**. Closing the lid forces
Modern Standby and freezes the cluster.

```powershell
cd D:\projects\poc
.\scripts\setup\verify-environment.ps1 -RequirePlatform
.\scripts\deployment\start-local.ps1 -Mode hybrid -SkipBuild   # images already built
.\scripts\verification\verify-platform.ps1                     # includes API capacity check
.\.venv\Scripts\python.exe scripts\verification\verify_network_policies.py
.\scripts\deployment\start-demo.ps1                            # prints the forwards
```

Run each forward in its own terminal (they stop when the terminal closes):

```powershell
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/frontend 5173:8080
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/grafana 3000:80
```

Start one 15-minute periodic workload about **10 minutes before** presenting, so
the charts show two complete cycles and the forecaster has history:

```powershell
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot exec deploy/loadgen -- python -c "import urllib.request,json;print(urllib.request.urlopen(urllib.request.Request('http://localhost:8000/api/v1/start',data=json.dumps({'scenario':'periodic','duration':900,'peak_rps':40,'period_seconds':300,'delay_ms':500,'cpu_iterations':100000}).encode(),headers={'Content-Type':'application/json'})).read().decode())"
```

Open `http://127.0.0.1:5173`, plus `docs/phase2-benchmarks.md` (final results
section), `docs/assets/phase2-comparison.png` and `docs/security.md`.

## Script

| Time | Show | Say |
| --- | --- | --- |
| 0:00–1:00 | `docs/architecture.md`, Phase 2 diagram | Local kind cluster. KEDA scales a workload on actual demand **and** an ML forecast, taking the higher. Azure Terraform is validated but **not deployed**. Everything is read-only except the local load driver. |
| 1:00–2:00 | Dashboard → Overview | Live offered demand, forecast, ready vs desired replicas, health badge. The recommendation shows the calculation: demand ÷ **17 RPS/pod (measured)**, bounded 1..6. |
| 2:00–3:00 | Dashboard → Predictive analytics | Model trained on observed telemetry; validation table; *Live forecast decision* shows the model in use, freshness and admission reason in plain words. A rejected forecast means reactive-only scaling, and that is a normal state. |
| 3:00–4:00 | Dashboard → Autoscaling | Actual vs forecast demand over two cycles; desired vs ready replicas following the cycle (1 → 3 → 1). Point out rows where the forecast is *Unknown*: those were rejected by the admission guard. |
| 4:00–6:00 | `docs/phase2-benchmarks.md` final results + `phase2-comparison.png` | 4 modes × 2 seeded repetitions, all 8 trials valid. **Hybrid did not measurably beat reactive** (shortage 28 s vs 30 s, pod-hours −1.9 %, within noise). Explain why: HPA 10 % tolerance plus a short horizon, and the `excessive_uplift` guard rejecting forecasts on steep ramps. CPU HPA had the best latency but used 2.6× the pod-hours. Fixed 2 pods was cheapest on this short profile. |
| 6:00–7:00 | `docs/phase2-failures.md`, Dashboard → Infrastructure / Events | Injected faults: predictor down means reactive continues; monitoring outage freezes scaling and then the fallback engages; an unforecastable spike shed 29 % during reactive lag; liveness probes were killing busy pods (fixed, 0 restarts after). Show the real inventory and events behind a get/list-only token. |
| 7:00–8:00 | `docs/security.md` | Default-deny NetworkPolicies verified (13/13), with the kindnet fail-open caveat. Images: 0 critical; 53 unfixed Debian HIGH per Python image, scanned with the **2026-12-22 DB**; 13 Checkov exceptions. Close on what production still needs (AKS readiness list in `docs/infrastructure.md`). |

Optional (only if time allows): Dashboard → Experiments shows the published final
run `phase2-20261225T054001Z` next to the Dec 17 baseline.

## Rules for the presenter

- Quote only numbers that appear in the docs above; each traces to raw evidence in
  `results/`.
- Do not claim predictive benefit, cost savings, production readiness or Azure
  deployment.
- If the forecast shows *not admitted*, explain the reason shown; do not restart anything.
- If a forward drops (for example after a pod restart), rerun it. The dashboard shows
  *Unknown* or *Disconnected* rather than stale values.
- After the demo, leave the cluster in hybrid mode; stop the load with
  `...exec deploy/loadgen -- python -c "import urllib.request;urllib.request.urlopen(urllib.request.Request('http://localhost:8000/api/v1/stop',data=b'{}',headers={'Content-Type':'application/json'}))"`.
