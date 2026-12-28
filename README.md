# InfraPilot AI — Predictive Autoscaling for Kubernetes

**Hybrid ML-driven autoscaling proof of concept.** A Random Forest demand
forecaster, gated by safety rules, drives [KEDA](https://keda.sh) alongside
reactive scaling. It is benchmarked under controlled load against CPU-based HPA
and fixed replicas on a local Kubernetes (kind) cluster.

![Status](https://img.shields.io/badge/status-validated%20local%20POC-blue)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![Kubernetes](https://img.shields.io/badge/kubernetes-kind-326CE5?logo=kubernetes&logoColor=white)
![KEDA](https://img.shields.io/badge/KEDA-2.18-blueviolet)
![Terraform](https://img.shields.io/badge/terraform-AKS%20(not%20deployed)-7B42BC?logo=terraform&logoColor=white)

> **Status:** validated local POC release candidate (Phase 2, 2026-12-25).
> Not production-ready and not deployed to Azure. See the
> [release-readiness report](docs/delivery-report.md).

---

## Why

Reactive autoscalers act only after load has already arrived, and new pods take
time to become ready. InfraPilot asks whether a short-horizon demand forecast
can add capacity *before* a spike, and how to do that safely when the forecast
is wrong.

## How it works

```mermaid
flowchart LR
    LG[Load generator] -->|HTTP| APP[Demo workload<br/>FastAPI]
    APP -->|metrics| PROM[(Prometheus)]
    PROM -->|recent demand| FC[Forecast service<br/>Random Forest, 30 s horizon]
    FC -->|admitted forecast| PROM
    PROM -->|actual + forecast triggers| KEDA[KEDA ScaledObject]
    KEDA -->|HPA, max of triggers| APP
    PROM --> API[Platform API<br/>read-only] --> UI[React dashboard]
    PROM --> GRAF[Grafana]
```

1. **Telemetry.** Prometheus scrapes request rate, latency and replica state
   from an instrumented FastAPI workload.
2. **Forecasting.** A Random Forest trained on observed cluster telemetry
   predicts demand 30 s ahead, refreshing about every 15 s.
3. **Admission guards.** Rules reject implausible forecasts: abrupt recovery,
   idle demand, demand outside the training range, excessive uplift, and stale
   predictions.
4. **Hybrid scaling.** KEDA scales on the max of the *actual* and *admitted
   forecast* triggers at a measured 17 RPS/pod, within 1–6 replicas. When the
   forecast is unavailable or rejected, scaling falls back to reactive.
5. **Observability.** A read-only platform API, a React dashboard and Grafana
   dashboards expose forecasts, decisions and experiment results.

## Results

Final controlled benchmark `phase2-20261225T054001Z`: 4 modes × 2 seeded
repetitions, all 8 trials valid, 12,908 requests per mode.

| Mode | Failures | Mean p95 (ms) | Pod-hours | Capacity below demand |
| --- | ---: | ---: | ---: | ---: |
| Fixed 2 pods | 0 | 596 | 0.200 | 75 s |
| CPU HPA | 0 | 546 | 0.532 | 0 s |
| Reactive KEDA | 32 | 611 | 0.206 | 30 s |
| **Hybrid KEDA** | **0** | 685 | 0.202 | 28 s |

![Phase 2 comparison](docs/assets/phase2-comparison.png)

**Honest reading:** on this workload, hybrid scaling performed the same as
reactive KEDA. The difference is within noise, so no measurable benefit is
claimed. CPU HPA avoided shortages, but used 2.6× the pod-hours. The causes were
measured:
- the HPA's 10% tolerance absorbs the forecast's lead;
- the admission guards reject forecasts during the sharpest ramps.

Both are analysed in [docs/phase2-benchmarks.md](docs/phase2-benchmarks.md).

## Tech stack

| Area | Technology |
| --- | --- |
| Workloads and services | Python 3.12, FastAPI, scikit-learn |
| Orchestration | Kubernetes (kind), Helm, KEDA, Metrics Server |
| Observability | Prometheus, Grafana, kube-state-metrics |
| Dashboard | React, TypeScript, Vite |
| Infrastructure as code | Terraform: AKS, VNet, Log Analytics, managed identity |
| Security | Default-deny NetworkPolicies, non-root containers, Trivy, Checkov |

## Repository layout

```text
infrapilot/        Core Python package: forecasting, admission guards, policy
services/          demo-app, forecast-service, loadgen, platform-api
frontend/          React operations dashboard
kubernetes/        Manifests, KEDA scaling modes, NetworkPolicies
helm/ monitoring/  Charts, Prometheus rules, Grafana dashboards
infrastructure/    Terraform for Azure (AKS), validated but not applied
scripts/           Setup, deployment, experiments and verification
tests/             Unit and contract tests
docs/              Architecture, benchmarks, security, runbooks
```

## Quick start (local)

**Prerequisites:** Windows with Docker Desktop (WSL2), Python 3.12, Node/npm,
kubectl, kind and Helm.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests

# Optional: install workspace-local tooling
.\scripts\setup\install-local-tools.ps1 -IncludeTerraform
.\scripts\setup\verify-environment.ps1 -RequirePlatform

# Create the kind cluster and deploy everything in hybrid mode
.\scripts\deployment\start-local.ps1 -Mode hybrid
.\scripts\verification\verify-platform.ps1
```

Switch modes with `scripts/deployment/set-scaling-mode.ps1` (`fixed`, `cpu`,
`reactive` or `hybrid`). For a guided walkthrough with 12 test cases, see the
[end-to-end test guide](docs/e2e-test-guide.md).

## Documentation

| Topic | Document |
| --- | --- |
| Architecture and design | [architecture.md](docs/architecture.md) |
| Benchmark methodology and results | [phase2-benchmarks.md](docs/phase2-benchmarks.md) |
| ML methodology and evaluation | [machine-learning.md](docs/machine-learning.md) |
| Failure-injection tests | [phase2-failures.md](docs/phase2-failures.md) |
| Security posture and findings | [security.md](docs/security.md) |
| Deployment and infrastructure | [deployment.md](docs/deployment.md), [infrastructure.md](docs/infrastructure.md) |
| 8-minute demo script | [demonstration.md](docs/demonstration.md) |
| End-to-end test guide | [e2e-test-guide.md](docs/e2e-test-guide.md) |
| Operations runbook | [runbooks/operations.md](docs/runbooks/operations.md) |
| Release-readiness report | [delivery-report.md](docs/delivery-report.md) |

## Security

- Default-deny ingress NetworkPolicies with an explicit allow-list, verified by
  13/13 automated checks.
- Containers run as non-root, with resource limits and bounded work.
- Control endpoints are local-demo only; the platform is read-only by default.
- Image scan: 0 critical findings. Each Python image has 53 HIGH findings from
  unfixed Debian advisories, based on the 2026-12-22 vulnerability database.
  This is **not** a clean security assessment.
- Local limitation: kind's default CNI can fail open under netlink pressure.

Details and production requirements are in [docs/security.md](docs/security.md).

## Limitations and next steps

- Runs on a single-node local cluster; the Azure Terraform is validated but has
  never been applied.
- The model was trained on about 30 minutes of synthetic periodic traffic.
  Realistic production traffic data is needed.
- The benchmark used 2 repetitions per mode, which is indicative, not
  statistically conclusive.
- Next steps:
  - deploy to an AKS dev cluster;
  - tune the forecast horizon to pod readiness time;
  - put authenticated ingress and TLS in front of the platform;
  - refresh vulnerability scanning;
  - run CI on the remote repository.

## License

Released under the [MIT License](LICENSE).
