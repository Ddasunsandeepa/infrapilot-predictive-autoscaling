# InfraPilot AI

An experimental POC combining Terraform infrastructure provisioning with
Kubernetes workload forecasting and hybrid predictive/reactive autoscaling.

The system includes a bounded instrumented FastAPI workload, an independent
synthetic load generator, a real forecasting training pipeline and service,
and a read-only operational API. Kubernetes/Helm configuration integrates
Prometheus, Grafana, Metrics Server and KEDA. Check
[implementation evidence](docs/implementation-status.md) for actual deployment
and experiment outcomes; source configuration alone does not prove deployment.

Use Python 3.12, Docker Desktop with Linux containers and WSL2, Node/npm, Git,
kubectl, kind and Helm. Tools installed in `.tools` are picked up by scripts.
Local setup from this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m infrapilot
.\.venv\Scripts\python.exe -m infrapilot.forecasting.model --output results/model.joblib
# If the workspace-local infrastructure tools are missing:
.\scripts\setup\install-local-tools.ps1 -IncludeTerraform
.\scripts\setup\verify-environment.ps1 -RequirePlatform
.\scripts\deployment\start-local.ps1 -Mode hybrid
.\scripts\deployment\start-demo.ps1
```

The illustration compares 150 actual requests/second with an explicitly supplied
650 forecast: 2 reactive replicas versus 7 hybrid replicas at 100 requests/second
per pod. The 650 value is illustrative, not a model prediction. The independent
moving-average example demonstrates the initial forecasting baseline.

Read [the source review](docs/source-review.md) and
[the architecture and implementation plan](docs/architecture.md).

Use [deployment instructions](docs/deployment.md), the
[demonstration guide](docs/demonstration.md), [experiment commands](docs/experiments.md),
[ML methodology and measured evaluation](docs/machine-learning.md), and
[operational runbooks](docs/runbooks/operations.md),
[Phase 2 status](docs/phase2-status.md) and [failure tests](docs/phase2-failures.md).
The [delivery report](docs/delivery-report.md) records scope, phase status,
measured results, exact access commands and remaining work.

**Status: validated local POC release candidate (Phase 2, 2026-12-25).** Not
production-ready, and not deployed to Azure. The release-readiness assessment is
in [docs/delivery-report.md](docs/delivery-report.md).

Final controlled benchmark (`phase2-20261225T054001Z`): 4 modes × 2 seeded
repetitions, all 8 trials valid, 12,908 requests per mode.

| Mode | Failures | Mean p95 ms | Mean pod-hours | Ready capacity below demand |
| --- | ---: | ---: | ---: | ---: |
| Fixed 2 pods | 0 | 596 | 0.200 | 75 s |
| CPU HPA | 0 | 546 | 0.532 | 0 s |
| Reactive KEDA | 32 | 611 | 0.206 | 30 s |
| Hybrid KEDA | 0 | 685 | 0.202 | 28 s |

**Hybrid (forecast) scaling showed no measurable benefit over reactive KEDA** on
this profile. The reasons were measured and are explained in
[docs/phase2-benchmarks.md](docs/phase2-benchmarks.md). Capacity is measured at
**17 RPS/pod**, from repeated calibration with 20 % headroom, with 1..6 replicas.
The forecaster is a Random Forest trained on observed platform telemetry with a
30-second horizon; admission guards reject implausible forecasts, and scaling
then falls back to reactive.

Security: default-deny ingress NetworkPolicies are verified (13/13 checks). All
images have 0 critical findings; each Python image has 53 HIGH matches from
unfixed Debian advisories. Those results come from the 2026-12-22 vulnerability DB,
because a newer DB could not be downloaded. See [docs/security.md](docs/security.md).

Run modes individually (`fixed`, `cpu`, `reactive`, `hybrid`) using
`scripts/deployment/set-scaling-mode.ps1`. This removes the previous autoscaler
before activating the next. Keep offered-demand measurement independent from
the forecast service and completed-throughput measurement.

Administration is local through loopback port forwards. Containers are non-root
with bounded work and resource limits. Never commit state, kubeconfig or secrets.
Pinned dependencies still require vulnerability review before enterprise use.
This is an experimental POC; no production readiness or cost savings are claimed.

The supplied `day26`, `day27`, `day28`, and `keda` reference snapshots were
relocated intact to `D:\reference-projects\InfraPilot\`, outside both project
repositories. Their licenses and attribution are preserved; no runtime component
requires them. The original directory names remain ignored to prevent accidental
reintroduction. A per-file hash inventory verified the move.
The new repository has no remote until a destination is chosen.
