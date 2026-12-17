# Architecture and delivery plan

## Intended system

```mermaid
flowchart LR
    TF[Terraform] --> AKS[Azure AKS: later sandbox]
    Load[Synthetic load generator] --> App[Demo application]
    App --> Prom[Prometheus]
    Prom --> Forecast[Forecast service]
    Forecast -->|predicted total demand and freshness| Prom
    Prom -->|actual and predicted demand| KEDA[KEDA]
    KEDA --> HPA[Managed HPA]
    HPA -->|replicas| App
    Prom --> Grafana[Grafana]
```

Start on local kind before Azure. Terraform manages cloud resources; Helm and
Kubernetes manifests install platform services after the cluster exists. Do not
run Terraform on every scaling decision. Pod replicas and node capacity are
separate: forecasting pods cannot guarantee available nodes or GPU hardware.

## Scaling contract

- Forecast total requests/second at a documented horizon, initially five minutes.
  Collect equally spaced measurements and record timestamps, model version,
  forecast generation time and horizon.
- Expose predicted demand plus generation timestamp as Prometheus metrics.
  Reject stale forecasts in the metric query/service; stale data must not be
  re-exported with a fresh timestamp. Invalid inputs are errors, not zero demand.
- Use actual and valid predicted demand together. The Python prototype calculates
  `ceil(max(actual, forecast) / per_pod_capacity)`, bounded to 1..12 replicas.
  Calibrate capacity by load testing; 100 requests/second is only an illustration.
- Configure HPA stabilization and scale-rate limits in the deployment stage.
  The pure Python policy currently implements neither cooldown nor live control.
- Keep reactive measurements independent of the predictor. Missing forecasting
  data, missing actual demand and a Prometheus outage need distinct failure tests.
  Configure and test KEDA fallback deliberately; do not assume every metrics
  failure automatically becomes reactive-only scaling.
- Log decisions and capacity saturation. Replica limits can leave demand unmet.

## Delivery increments

1. **Started here:** source review, isolated Git repository, moving-average
   baseline, bounded capacity recommendations and meaningful unit tests.
2. **Local platform:** verify Docker/WSL; install kind and Helm; pin compatible
   versions; deploy a small instrumented app, Prometheus and Grafana. Record the
   laptop memory budget before adding Airflow.
3. **Reactive baseline:** fixed replicas, CPU HPA, then reactive KEDA, each in a
   separate run with identical seeded traffic and sufficient warm-up.
4. **Forecast service:** collect data; chronological train/test split; compare
   persistence, moving average, seasonal naive and Random Forest. Expose a
   FastAPI prediction endpoint and metrics with freshness and error reporting.
5. **Hybrid experiment:** install the dual-trigger ScaledObject; test spikes,
   underprediction, stale forecasts, predictor outage, monitoring outage and
   unschedulable replicas. Verify stabilization and recovery.
6. **Azure foundation:** create a reusable AKS module with managed identity,
   separate dev/staging state and authentication through approved identities.
   CI validates and scans; deployment applies a reviewed saved plan. Protect
   destruction and do not share state or credential artifacts publicly.
7. **Evaluation:** compare p95 latency, errors, scaling delay, forecast MAE,
   time below required capacity and pod-hours. Repeat runs and report variability.
   Pod-hours are a utilization proxy, not an Azure billing measurement.
8. **Extensions:** Airflow Celery worker queues, then GPU workload scheduling.
   Keep the existing incident-intelligence POC independent initially.

## Current limits

Python, Docker, kubectl and Git were found on PATH during initial inspection.
Terraform, Helm and kind were not found. Docker daemon health, WSL configuration,
Kubernetes availability, Azure access and budget have not been verified.
No cloud deployment, live scaling benchmark or cost savings have been demonstrated.
