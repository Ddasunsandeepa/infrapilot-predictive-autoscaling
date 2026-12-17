# Local operational runbooks

Run all examples from `D:\projects\poc`. Kubernetes commands explicitly select
`kind-infrapilot` and namespace `infrapilot`; never remove the context argument
to work around a failure. These procedures describe diagnosis, not claims that
each outage has already been exercised on a running cluster.

## Docker unavailable

Run `docker version` and `docker info`. Confirm Docker Desktop is running its
Linux engine and the intended WSL2 backend is healthy with `wsl --status`.
An access-denied response may indicate sandbox or local permissions rather than
an absent installation. Do not reset Docker Desktop or prune shared volumes.
Start the approved local engine, rerun environment verification, then retry
cluster creation. A Docker failure does not authorize switching to another
Kubernetes context.

## Kubernetes node not ready

```powershell
kubectl --context kind-infrapilot get nodes -o wide
kubectl --context kind-infrapilot describe node infrapilot-control-plane
kubectl --context kind-infrapilot get pods -A
```

Inspect readiness conditions, memory/disk pressure and system pod events. Check
Docker's available memory and disk space. Recover the local engine or free only
known disposable project resources; cluster recreation requires the cleanup
confirmation described below.

## Pod crash loop or failed image load

```powershell
kubectl --context kind-infrapilot -n infrapilot get pods
kubectl --context kind-infrapilot -n infrapilot describe pod <pod-name>
kubectl --context kind-infrapilot -n infrapilot logs <pod-name> --previous
```

Use the actual pod name. Check image tags, kind image loading, module import
errors, readiness failures, resource limits and mount paths. Rebuild the affected
local image and reload it into cluster `infrapilot`; a changed local image is not
automatically visible inside kind. Never print environment secrets into reports.

## Prometheus unavailable or missing series

```powershell
kubectl --context kind-infrapilot -n infrapilot get pods,services
kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 service/prometheus-server 9090:80
```

In a separate terminal, inspect `http://127.0.0.1:9090/targets` and query
`up`, `infrapilot_load_offered_rps`, and
`infrapilot_forecast_generated_timestamp_seconds`. Check target discovery, named
ports and scrape paths. Load-generator offered demand is independent of application
successful throughput. Missing actual demand must remain an error, not become
zero. A successful HTTP response with an empty query result does not establish
that the workload is idle.

## Forecast unavailable or stale

```powershell
kubectl --context kind-infrapilot -n infrapilot logs deployment/forecast-service --tail=100
kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 service/forecast-service 8001:8000
```

Inspect `/health`, `/ready`, `/api/v1/forecast/latest`, `/api/v1/models/active`
and `/metrics` at `http://127.0.0.1:8001`. Liveness can pass while readiness
returns 503 because the model or current demand history is unavailable.

The default synthetic holdout selects seasonal naive with a 30-second horizon.
It requires 58 consecutive ten-second samples, roughly ten minutes of actual
telemetry after a fresh cluster. Random Forest was also genuinely trained and
evaluated. Do not replace missing telemetry with synthetic values to make the
service appear ready. A five-minute horizon is configurable but is a distinct
experiment that needs consistent training and evaluation.

Check Prometheus connectivity, offered-demand metric timestamps, contiguous
sampling and trusted model artifact availability. Forecasts older than 45 seconds
are invalid. Failed refreshes preserve the previous generation timestamp; do not
manually rewrite it. The hybrid query treats an absent or stale optional forecast
as neutral while retaining independent actual demand. This differs from a
Prometheus outage, which must remain a metric error.

## KEDA not scaling or HPA metric errors

```powershell
kubectl --context kind-infrapilot -n infrapilot get scaledobjects,hpa
kubectl --context kind-infrapilot -n infrapilot describe scaledobject
kubectl --context kind-infrapilot -n infrapilot describe hpa
kubectl --context kind-infrapilot -n infrapilot get events --sort-by=.lastTimestamp
```

Check the selected scaling mode, trigger query results and threshold units,
target Deployment name, KEDA operator health and HPA conditions. Exactly one
autoscaling owner should control the workload. Use `set-scaling-mode.ps1` to
transition modes; do not add an independent HPA alongside a ScaledObject.
CPU HPA also requires a working Metrics Server and CPU resource requests.
Check forecast freshness separately from metric-server availability. KEDA's
configured fallback is a bounded three-replica recommendation after repeated
metric errors; it is not proof that pods are running or demand can be served.

## Capacity saturation or unschedulable pods

```powershell
kubectl --context kind-infrapilot -n infrapilot get deployment demo-app
kubectl --context kind-infrapilot -n infrapilot get pods -o wide
kubectl --context kind-infrapilot -n infrapilot describe deployment demo-app
kubectl --context kind-infrapilot top nodes
kubectl --context kind-infrapilot -n infrapilot top pods
```

Distinguish desired replicas, ready replicas and Pending pods. Inspect scheduling
events for insufficient CPU/memory or placement constraints. Replica bounds do
not create node capacity. Reduce the offered workload or stop known optional
project components; increasing the replica maximum can worsen laptop exhaustion.
Do not change cloud node pools or provision GPUs as an automatic response.

## Terraform authentication failure

Use the documented environment root and authenticate with an approved Azure
identity. Confirm subscription and tenant without recording tokens or passwords.
CI should use federated identity; AKS uses managed identity. Backend access and
resource provisioning have different permission scopes. Provider validation is
not evidence of Azure authorization or successful deployment. Actual paid Azure
provisioning remains separately authorized and budgeted.

## Cleanup and recovery

Stop each port-forward with Ctrl+C in its own terminal. Cluster deletion:

```powershell
.\scripts\cleanup\stop-local.ps1 -ConfirmDelete
```

Type the requested project cluster name only after confirming the target.
Do not run global Docker prune commands or delete the parent repository.
Terraform cleanup requires reviewing a destroy plan against the exact approved
environment and state; do not execute tutorial destroy commands or destroy
unrelated Azure resources. Recreate a deleted local cluster through the documented
startup workflow and expect telemetry/model warm-up to begin again.
