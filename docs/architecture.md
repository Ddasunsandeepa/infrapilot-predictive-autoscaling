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

## Phase 2 architecture (as deployed locally, verified 2026-12-25)

```mermaid
flowchart LR
    subgraph ns[namespace infrapilot · Pod Security restricted]
      LG[loadgen<br/>seeded open-loop driver<br/>exports offered RPS] -->|HTTP| APP[demo-app<br/>500 ms + CPU work<br/>500m CPU limit]
      PROM[(Prometheus<br/>5 s scrape, 6 h, no PV)]
      LG -. scrape .-> PROM
      APP -. scrape .-> PROM
      KSM[kube-state-metrics] -. scrape .-> PROM
      FC[forecast-service<br/>model from observed telemetry<br/>+ admission guard] -->|query_range history| PROM
      FC -. scrape: demand, available,<br/>valid, generated/target time .-> PROM
      API[platform-api<br/>read-only] -->|instant + range queries| PROM
      API -->|metadata| FC
      API -->|get/list via observer SA<br/>short-lived projected token| K8S[(Kubernetes API)]
      API -->|read-only mount| CM[experiment-report ConfigMap]
      UI[frontend nginx] -->|/api| API
      GRAF[Grafana] --> PROM
    end
    subgraph keda[namespace keda]
      KEDA[KEDA operator + metrics API]
    end
    KEDA -->|actual trigger| PROM
    KEDA -->|forecast trigger, or vector 0| PROM
    KEDA --> HPA[HPA<br/>1..6 replicas<br/>up 2 pods/15 s, down 1 pod/30 s after 60 s]
    HPA -->|replicas| APP
    CFG[config/scaling-policy.json<br/>17 RPS/pod measured] -->|threshold| KEDA
    CFG --> API
```

### Forecast path and its guards

```mermaid
flowchart TD
    H[Contiguous offered-demand history<br/>since trial boundary] --> P[Model predicts total RPS<br/>at +30 s]
    P --> A{Admission heuristics}
    A -->|recent drop| R1[rejected: abrupt_demand_recovery]
    A -->|idle| R2[rejected: idle_demand_guard]
    A -->|outside training range| R3[rejected: outside_training_demand_range]
    A -->|> 3x current| R4[rejected: excessive_uplift]
    A -->|passes| OK[valid = 1]
    OK --> Q{KEDA forecast query:<br/>valid AND age < 45 s AND target up}
    R1 & R2 & R3 & R4 --> Z[forecast trigger = 0]
    Q -->|yes| F[replicas >= ceil forecast / 17]
    Q -->|no| Z
    Z --> ACT[replicas = ceil actual / 17]
    F --> MAX[HPA takes max of both triggers]
    ACT --> MAX
```

Failure semantics, as verified in `docs/phase2-failures.md`:

- **Predictor down or stale:** the forecast trigger evaluates to 0 (`or vector(0)`);
  no scaler error and no fallback; reactive scaling continues unchanged.
- **Monitoring unreachable:** both triggers error and the HPA holds the current
  replica count (`ScalingActive=False`). After three failed reads KEDA fallback
  applies `currentReplicasIfHigher` with a floor of 3: it never scales a busy
  workload down during an outage.
- **Unschedulable capacity:** KEDA/HPA keep the desired count; nothing in the
  control loop reacts. The API and dashboard surface desired > ready.
- **Demand above 6 × 17 RPS:** capped at 6 replicas; the API reports
  `capacity_limited` with the required count.

Security boundaries: only the platform API holds a Kubernetes token (get/list on
pods, events, deployments, HPAs and ScaledObjects in the namespace, plus nodes);
all other pods set `automountServiceAccountToken: false`. Ingress NetworkPolicies
(`kubernetes/security/network-policies.yaml`) restrict each service to its known
callers. Load-generator controls require `INFRAPILOT_LOCAL_DEMO=true`.
On kind these policies are enforced by kindnet's userspace nfqueue agent, which
fails *open* if its queue listener stops. A restart restored enforcement; see
`docs/security.md`. Treat local enforcement as a test of the allow-list, not a
guarantee.

Measured control-loop behaviour (`docs/phase2-benchmarks.md`): the HPA's default
10 % tolerance, a 15 s sync and 15 s forecast refresh leave a 30 s forecast very
little effective lead. On the periodic benchmark, hybrid scaled at the same time
as reactive KEDA. Its forecast was also rejected by `excessive_uplift` on steep
ramps from low demand.
