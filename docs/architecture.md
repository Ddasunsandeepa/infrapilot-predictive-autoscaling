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

## Implemented component boundaries

`infrapilot.demo` handles bounded workloads and completion/latency metrics.
`infrapilot.loadgen` exports independent offered demand and executes seeded local
synthetic scenarios. `infrapilot.forecasting.model` trains and compares a Random
Forest with statistical baselines on purged chronological splits. Its service
queries Prometheus and exports timestamped forecasts. `infrapilot.api` provides
read-only measurements, unknown states, forecast metadata and policy explanations.

```mermaid
sequenceDiagram
    participant L as Load generator
    participant P as Prometheus
    participant F as Forecast service
    participant K as KEDA/HPA
    participant D as Demo Deployment
    L->>D: Bounded synthetic requests
    P->>L: Scrape offered demand
    F->>P: Read contiguous historical offered demand
    F->>F: Infer with selected trusted local model
    P->>F: Scrape demand, generation time and validity
    K->>P: Query independent actual and fresh predicted demand
    K->>D: Set bounded replica recommendation
```

Forecast failure retains the prior timestamp; expired forecasts become neutral
only in the optional predictive trigger. Missing actual metrics remain errors.
Prometheus outages cannot be hidden by a zero default because the HTTP query
itself fails. KEDA fallback is configured separately from forecast neutrality.

Only cluster-local service names and loopback load targets are supported by the
load generator. The platform API mounts no Kubernetes token and makes no cluster
mutations. Container security and CI scanning do not establish production readiness.

## Initial inspection limits

Python, Docker, kubectl and Git were found on PATH during initial inspection.
Terraform, Helm and kind were not found. Docker daemon health, WSL configuration,
Kubernetes availability, Azure access and budget have not been verified.
This describes the initial inspection. Consult `implementation-status.md` for
subsequent runtime verification. No cloud deployment or cost savings are claimed.
