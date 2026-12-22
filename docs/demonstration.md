# Technical demonstration (8 minutes)

Audience: engineers and technical reviewers. Goal: show a working, evidence-driven
autoscaling platform, and be explicit about what it does **not** yet show.

## Before the session (not on the clock, ~15 min)

```powershell
.\scripts\setup\verify-environment.ps1 -RequirePlatform
.\scripts\deployment\start-local.ps1 -Mode hybrid -SkipBuild   # images already built
.\scripts\verification\verify-platform.ps1
```

Open four terminals with the loopback forwards printed by `start-demo.ps1`
(frontend 5173, API 8000, Prometheus 9090, Grafana 3000). Let the platform run for
at least 10 minutes so the forecaster has history. Run one periodic cycle in the
background so the charts have data:

```powershell
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot exec deploy/loadgen -- python -c "import urllib.request,json;print(urllib.request.urlopen(urllib.request.Request('http://localhost:8000/api/v1/start',data=json.dumps({'scenario':'periodic','duration':900,'peak_rps':40,'period_seconds':300,'delay_ms':500,'cpu_iterations':100000}).encode(),headers={'Content-Type':'application/json'})).read().decode())"
```

## Script

| Time | Show | Say |
| --- | --- | --- |
| 0:00–1:00 | `docs/architecture.md` Phase 2 diagram | Terraform provisions Azure (validated, **not deployed**). Locally, KEDA scales a workload on actual demand **and** a forecast, taking the higher. Everything is read-only except the local load driver. |
| 1:00–2:00 | Dashboard → Overview | Live offered demand, ready vs desired replicas, health badge. The recommendation text shows the calculation: demand ÷ **17 RPS/pod (measured)**, bounded 1..6. |
| 2:00–3:00 | Dashboard → Predictive analytics | *Live forecast decision*: model in use vs validation winner, admission reason in plain words, freshness. Rejected forecasts fall back to reactive scaling. |
| 3:00–4:00 | Dashboard → Autoscaling | Actual vs forecast demand and desired vs ready replicas over time. Point at a ramp: when the forecast leads, hybrid requests capacity earlier. |
| 4:00–5:00 | `docs/assets/calibration-20261222.json` | Capacity was measured: two runs at each of 8 rates; 22 RPS passed, 25 failed; 20% headroom → 17. The earlier value of 8 was coarse and is superseded. |
| 5:00–6:30 | `docs/phase2-benchmarks.md` results | Controlled comparison: seeded identical load, shuffled order, isolated forecast history, exact windows. Show the measured table **including where hybrid did not help**. |
| 6:30–7:30 | `docs/phase2-failures.md` | Six injected faults. Highlights: liveness probes were killing busy pods (fixed: 0 restarts after); monitoring outage freezes scaling for about a minute; an unforecastable spike shed 29% of requests during reactive lag. |
| 7:30–8:00 | Dashboard → Infrastructure / Events; `docs/security.md` | Real inventory through a get/list-only token. Security status: 0 critical; frontend 0 high; 53 unfixed Debian advisories documented with compensating controls. Close on the AKS readiness checklist in `docs/infrastructure.md`. |

## Rules for the presenter

- Only quote numbers that appear in the docs above; each traces to raw evidence in
  `results/`.
- Do not claim cost savings, production readiness or Azure deployment.
- If the forecast shows *Not used*, that is a legitimate state: explain the reason
  shown rather than restarting anything.
- If a forward drops, rerun it; the dashboard shows *Unknown* rather than stale values.
