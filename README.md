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
.\scripts\deployment\start-local.ps1 -Mode reactive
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
[operational runbooks](docs/runbooks/operations.md).
The [delivery report](docs/delivery-report.md) records scope, phase status,
measured results, exact access commands and remaining work.

The verified four-mode smoke completed 5,040 requests with no failures.
Hybrid scaling consumed actual and predicted demand, but overprediction held
extra replicas; the experiment demonstrated no predictive efficiency benefit.
See the experiment report for latency measurements and limitations.

The local policy uses experimental capacity 10 RPS/pod and 1..6 replicas;
the original standalone illustration retains its separate 100 RPS/pod, 1..12
parameters. Capacity needs calibration. The container's synthetic model uses a
30-second horizon for short experiments; five minutes is configurable, not the
default. The winning seasonal baseline needs roughly ten minutes of telemetry.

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
