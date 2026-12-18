# Actual local Kubernetes smoke comparison

Run: `20261217T065404Z`; runner: completed.

| Mode | Requests | Failures | P95 ms | Replica range | Approx pod-hours | Forecast MAE RPS |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| fixed | 1260 | 0 | 109.687 | 2.0–2.0 | 0.07278 | 5.500 |
| cpu | 1260 | 0 | 108.972 | 1.0–2.0 | 0.06792 | 0.000 |
| reactive | 1260 | 0 | 114.738 | 1.0–4.0 | 0.12611 | 9.333 |
| hybrid | 1260 | 0 | 111.205 | 1.0–4.0 | 0.12667 | 18.667 |

These measurements do not establish predictive performance or cost improvements.

- One sequential run per mode on one local cluster; no confidence intervals or enterprise generalization.
- Forecast history is shared and differs across sequential runs; forecast comparisons are exploratory.
- Capacity threshold10 RPS/pod is illustrative, not calibrated; below-capacity time is a policy proxy.
- Pod-hours approximate trapezoidal integration of sampled total Deployment replicas, excluding warmup.
- Forecast errors match unique generation timestamps + horizon to nearest offered-demand sample within8s.
- Latency percentiles use nearest rank on recorded client requests; pod-hours are not Azure billing.
- Synthetic training season600s differs from the load generator periodic scenario60s; no forecast-gain claim.

## Reproduction and interpretation

The completed run was executed on 2026-12-17 with Kubernetes1.32.8, KEDA2.18.1,
Prometheus3.4.1, and the original Python3.12.8/FastAPI0.115.6 application images.
Security updates applied afterward are not covered by these latency measurements.
All four modes completed1260 HTTP requests with1260 successes and0 failures each
(5040 total). Warmup15seconds at2RPS preceded each60second recovery scenario:
30seconds at40RPS, then30seconds at2RPS, followed by75seconds idle observation.
The same seed42,100ms processing delay and10000 CPU iterations were used.

```powershell
.\scripts\deployment\run-experiment.ps1 -Modes @('fixed','cpu','reactive','hybrid') -Duration 60 -WarmupSeconds 15 -RecoverySeconds 75 -PeakRps 40
.\.venv\Scripts\python.exe scripts/verification/summarize-experiment.py results/kubernetes-20261217T065404Z --plot
```

The first command creates a new timestamped result directory; use its actual path
in the second command. Raw CSV, request JSON and configuration remain locally in
`results/kubernetes-20261217T065404Z`. The committed summary is
[experiment-summary.json](assets/experiment-summary.json).

![Measured local comparison](assets/autoscaling-comparison.png)

The hybrid controller genuinely consumed two metrics. When actual demand was40RPS
and the forecast was0, its reactive trigger still requested more replicas. Later,
a valid40RPS forecast while actual demand was0 kept four replicas running. This
was overprediction from replaying earlier demand, not a beneficial prediction of
this workload. Hybrid therefore did not demonstrate a latency or resource benefit.
The request profile was light enough that fixed replicas also processed every
request successfully. Small latency differences cannot establish superiority.

The earlier independent reactive smoke demonstrated1→3→4→3→2→1 replica recovery;
its completed1260-request result was recovered after a concurrent executable
update interrupted its sampling runner. That partial runner is separate from the
successfully completed four-mode comparison above.

Forecast errors use only8–9 matched observations per mode. The CPU phase's0MAE
reflects this small, shared-history replay and must not be generalized. No actual
Azure billing, repeated-run confidence intervals, maximum-capacity saturation or
unschedulable-pod experiment is claimed. Calibrate capacity, align the seasonal
period with the workload, reset experimental history consistently, and repeat
runs before evaluating predictive improvements.

## Live failure checks — 2026-12-18

On the updated Python3.12.16/FastAPI0.166.0/Starlette1.10.0 stack, scaling the
forecast Deployment to zero made forecasts unavailable while a bounded45second,
40RPS actual workload still increased available application replicas1→3→4.
The optional forecast path remained neutral, and actual demand remained independent.
The forecast Deployment was restored to one replica and became ready again.

A first short exporter outage exposed missing actual demand as unknown, never a
valid zero, but did not activate fallback. Extending exporter unavailability to
70seconds produced failing metric counts0→1→2→3→4→5. Fallback became True after
four observed failures, and the HPA increased actual replicas2→3 using the
configured fallback recommendation. Both modified Deployments were restored to
one replica in finally blocks; final readiness is verified after security rollout.

See [failure-summary.json](assets/failure-summary.json). Raw timestamped snapshots
remain in `results/failures-20261218T042230Z`. Two preliminary attempts failed at
an API service-proxy POST and restored the deployments; these were not successful
load tests. The reusable runner now sends typed JSON through the local loadgen
container, avoiding the rejected proxy POST. No Prometheus restart, cloud scaling
or insufficient-node-capacity test was performed. The separate replica-bound
test below does not establish physical resource saturation.

## Replica bounds and monitoring connectivity — 2026-12-18

A separate bounded100RPS,60second workload on the final updated application stack
made the API's `capacity_limited` flag true. The HPA desired replica count rose
3→5→6 and stayed within its configured maximum6. This proves a policy bound;
it does not establish calibrated application performance saturation.

The Prometheus Service selector was temporarily changed to an unmatched label
and its exact original selector restored in a finally block. New API requests
reported missing monitoring measurements during isolation. Prometheus itself
continued running without a restart or deliberate data deletion. However, KEDA
continued reporting healthy scalers, zero failures and inactive fallback in all
seven snapshots. This isolation therefore did NOT prove KEDA's monitoring-outage
fallback path. Retained connections are a possible explanation, not a verified
cause. The previously verified missing-exporter fallback is a distinct test.

Raw snapshots: `results/limits-connectivity-20261218T043221Z`.
See [limits-connectivity-summary.json](assets/limits-connectivity-summary.json).

Final restoration was verified after the patched rollout: all application
Deployments Ready, forecast_valid=1, zero offered demand and one demo replica.
