# Local deployment

Run from the repository root in PowerShell after the required tools and Docker
Engine are available:

```powershell
.\scripts\setup\verify-environment.ps1 -RequirePlatform
.\scripts\deployment\start-local.ps1 -Mode reactive
.\scripts\verification\verify-platform.ps1
.\scripts\deployment\start-demo.ps1
```

Startup builds five local images, loads them into the named kind cluster,
installs pinned monitoring/scaling Helm charts, provisions Grafana dashboards,
and deploys application services. Forecast readiness requires enough real
offered-demand history to produce a forecast. The seasonal baseline needs about
ten minutes of history; startup waits up to twelve minutes for forecast readiness.
Use `-SkipBuild` only when the required tagged images have already been built.

All Kubernetes commands explicitly address `kind-infrapilot`. Mutation scripts
also verify a loopback API server and the expected single node name. The scripts do not deploy to Azure.
Keep every port-forward listener on 127.0.0.1. Grafana generates its own local
admin password; `start-demo.ps1` prints the retrieval command without embedding
a password in source control.

## Scaling modes

```powershell
.\scripts\deployment\set-scaling-mode.ps1 -Mode fixed
.\scripts\deployment\set-scaling-mode.ps1 -Mode cpu
.\scripts\deployment\set-scaling-mode.ps1 -Mode reactive
.\scripts\deployment\set-scaling-mode.ps1 -Mode hybrid
```

The mode script removes the previous autoscaler before applying another. Fixed
mode uses two replicas; other modes use one to six. The example KEDA threshold
is 10 RPS per pod and MUST be calibrated under the chosen workload before any
performance claim. HPA scale-down stabilization is 60 seconds. No mode changes
Terraform or cloud node capacity.

Reactive demand comes from the load generator's independent offered-demand
gauge, rather than successful application throughput. Missing actual metrics
remain an error. Hybrid uses the same actual trigger plus a second forecast
trigger. The forecast query explicitly converts missing/invalid/stale optional
forecasts to zero, while retaining reactive demand. Forecast freshness is 45
seconds and the service's `up` metric must be one. A Prometheus connectivity
failure still fails the query; KEDA fallback is deliberately configured to three
replicas after three failures. Test fallback under real outages before relying
on it. HPA may preserve replicas during metric errors; fallback behavior is not
equivalent to a guarantee of availability.

## Monitoring

Six provisioned Grafana dashboards cover infrastructure, application performance,
workload health, scaling, forecasting, and actual/predicted comparisons. Missing
panels represent absent measurements; they must not be replaced with fabricated
data. Historical cross-run benchmark comparisons require the experiment reports.
Dashboard panels alone do not establish predictive scaling improvements.

Prometheus retains six hours on ephemeral storage. Application pods are scraped
individually, avoiding Service load balancing that could hide replica metrics.
The local installation uses the official Docker Hub `prom/prometheus:v3.4.1`
image because the kind runtime could not validate the Quay CDN certificate chain
in this environment. TLS verification remains enabled. The optional Quay-based
config reloader is disabled locally; restart the Prometheus Deployment after
changing its configuration so it reads the new file.
[Prometheus officially distributes Docker Hub images](https://prometheus.io/docs/prometheus/latest/installation/).
Metrics Server's insecure kubelet TLS setting is local-only, justified by kind
self-signed kubelet certificates. Do not reuse it for cloud clusters.

## Cleanup

```powershell
.\scripts\cleanup\stop-local.ps1 -ConfirmDelete
```

The script additionally requires typing `infrapilot` interactively. It deletes
only the named local kind cluster. It does not prune Docker or delete unrelated
images, volumes, clusters, Terraform state, or cloud resources.
