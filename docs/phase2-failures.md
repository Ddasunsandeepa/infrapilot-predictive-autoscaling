# Phase 2 failure-scenario evidence

All runs used the local `kind-infrapilot` cluster in hybrid mode (actual + forecast
KEDA triggers, threshold 8 RPS/pod, 1..6 replicas), the `phase2_failures.py`
runner, and the 500 ms / 100,000-iteration workload profile. Each run snapshots the
ScaledObject, HPA, Deployment, pods, events, API overview and forecast state about
every 10 s. Raw evidence is in ignored `results/phase2-failure-<case>-<UTC>/`;
`scripts/verification/summarize_failures.py <folders>` regenerates the timelines.

These are single observations of each case. They show what the controllers did,
not statistically characterised behaviour. Seconds are elapsed from injection.

## First pass (2026-12-22, original probe settings)

| Case | Injection | Observed controller behaviour | Requests |
| --- | --- | --- | --- |
| Stale prediction | Forecast refresh paused; metrics still served; 16 RPS constant | Forecast became `unavailable_or_stale` after ~47 s (45 s freshness limit). No scaler failures. Scaling continued on actual demand: 1→2 replicas. The forecast had already been rejected by the idle guard before the pause, so this run verifies the stale transition, not removal of a previously admitted forecast. | Not recorded* |
| Predictor unavailable | `forecast-service` scaled to 0; 32 RPS constant | Forecast trigger query falls back to `vector(0)`: no scaler failures, no KEDA fallback. Reactive trigger scaled 1→3 (27 s)→4 (41 s); 4 ready by 54 s (= ⌈32/8⌉). Predictor returned Ready after restoration. | Not recorded* |
| Monitoring unreachable | Both scaler addresses pointed at a closed port; no load | KEDA counted one failure per ~25 s. HPA `ScalingActive=False` from ~26 s: replicas **held** at 1, no scaling possible. Fallback did **not** activate during the 90 s injection although the failure count reached 3–4; it activated right as the fault was removed and scaled the idle deployment to the fixed 3 replicas. | No load |
| Unexpected spike | 2→48 RPS for 36 s (40–70% of 120 s) | Forecast rejected (`outside_training_demand_range`) before the spike; briefly admitted at 15 RPS, below actual, so it never changed a decision. Reactive scaling 1→3 (78 s)→5 (91 s); 6 needed; the spike ended at ~84 s before 6 were requested. 5 replicas held ≥35 s after the spike (60 s scale-down stabilisation). | Not recorded* |
| Capacity saturation | 100 RPS constant for 120 s | 1→3 (12 s)→5 (37 s)→6 (49 s), then capped at 6. API reported `required_replicas=13`, `capacity_limited=true`. | Not recorded* |
| Unschedulable pods | Pod template CPU request above node allocatable; 32 RPS | New-revision pods `Pending` (`Insufficient cpu`). The rolling update kept 3 old pods serving. KEDA/HPA kept desiring 4 with no awareness that it could not schedule; only desired (4) vs available (3) shows it. | 2,880 / 0 errors, p95 535 ms |

\* The first-pass runner did not save the generator's outcome record. It now does.

### Defect found: liveness probes restarted busy pods

In every loaded case except the unschedulable one, demo-app probes timed out
(`context deadline exceeded`; Kubernetes default `timeoutSeconds: 1`). Liveness then
**restarted containers** (restart counts: stale 2, predictor 2, spike 1,
saturation 1), removing capacity exactly during high demand. The pods are limited
to 500m CPU; under load the health endpoint cannot answer within 1 s.

Fix (commit `8fc417f`): readiness `timeoutSeconds: 3`; liveness `timeoutSeconds: 5`,
`failureThreshold: 6` (~60 s unresponsive before restart). Readiness still removes an
overloaded pod from rotation quickly. A regression test guards the settings. The
demo image itself is unchanged. The probe change alters the pod template, so the
earlier calibration (template hash) no longer applies and capacity was re-measured.

### Second pass after the probe fix

| Case | Restarts (before → after) | Controller behaviour | Requests (generator record) |
| --- | --- | --- | --- |
| Unexpected spike, 2→48 RPS | 1 → **0** | 1→3 desired by 58 s, 3 ready 70 s, 5 ready 82 s, 6 desired 94 s; forecast (15 RPS, below actual) admitted during the spike, no effect | 1,313 success, **537 HTTP 429 (29%)**, p95 1.64 s |
| Saturation, 100 RPS scheduled | 1 → **0** | 2→4 (25 s)→6 (37 s); 6 ready at 50 s; capped; API `capacity_limited=true` | 5,204 success, 214 HTTP errors, 27 network errors; **6,330 generator-late + 225 generator-saturated of 12,000 scheduled** |

The spike result quantifies reactive lag. One pod received 48 RPS and shed load with
429 until replicas became ready (~25 s for three). An unexpected spike is by
definition not forecastable, so hybrid scaling cannot remove this cost. Faster
reaction needs headroom (higher minimum replicas) or a faster control loop, at the
price of idle capacity.

The saturation run is **generator-limited**. The load driver emitted only ~45 RPS
of the 100 RPS schedule, so its latency includes the driver's own scheduling delay.
It validates the replica cap and the API's capacity-limited signal, not throughput
at 100 RPS. A separately resourced load source is needed to test true saturation.

### Behaviour changes made from this evidence

- KEDA fallback now uses `behavior: currentReplicasIfHigher` (KEDA 2.18). A metrics
  outage can raise replicas to 3 but never scales a busy deployment *down* to 3.
  Fallback still engages only after three failed HPA metric reads (observed > 60 s);
  until then the HPA holds the current replica count. This is acceptable for a
  hold-steady default but means **no scale-up is possible during the first minute
  of a monitoring outage**. A production design would alert on
  `ScalingActive=False` and consider a lower `failureThreshold`.
- The API no longer reports `platform_health=degraded` merely because a forecast was
  deliberately rejected (`forecast_state=not_admitted`).
- The dashboard warns when desired replicas exceed ready replicas, the only
  available signal for unschedulable capacity.

## Remaining limits

- Prometheus itself was not crashed: its TSDB is not persistent, so a restart would
  erase the forecaster's history. The test exercises unreachable scaler targets.
- The unschedulable case is a stuck rollout of an unschedulable revision. A pure
  "scale-up beyond node capacity" case was not run on this single-node cluster.
- No cluster-autoscaler or node-capacity response exists locally; KEDA scales pods,
  not nodes.
