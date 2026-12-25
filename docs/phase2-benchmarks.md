# Phase 2 measurement protocol

The December17 comparison remains an exploratory single-run smoke test. Its
pod-hour figures covered only the first-to-last observer samples, not the entire
offered-load and recovery window. Resource queries occurred after each observer
timestamp, and forecast history carried between modes. Those results must not be
relabelled as controlled Phase2 evidence.

## Capacity calibration

Root first isolates one ready fixed application replica and removes its workload
autoscalers. The calibration helper refuses to proceed otherwise. It never
changes replica counts or autoscaler configuration itself.

```powershell
.\.venv\Scripts\python.exe scripts/verification/calibrate_capacity.py --execute
```

Six30second stages request10,25,40,60,80,100RPS with500ms delay and100000 CPU
iterations. A stage passes only with complete uncancelled request records,
observed emitted RPS at least95% of requested, at most1% errors including generator
rejections, and measured HTTP p95 at most750ms. Selected capacity is the highest
passing stage times0.8, rounded down. If every stage passes, this is a conservative
capacity below a tested lower bound, not the maximum sustainable capacity. One
stage per rate remains a small local calibration; repeat near the boundary and
investigate nonmonotonic pass/fail results before broader use.

The exact image and500ms/100000-iteration workload must match the benchmark.
An arbitrary10RPS threshold is no longer accepted as calibration evidence.

## Controlled comparisons

The PowerShell entrypoint delegates to `phase2_benchmark.py`. Root must supply the
completed calibration JSON and configure the live KEDA thresholds to match it.
Example arguments below are placeholders; substitute actual measured values.

```powershell
.\scripts\deployment\run-experiment.ps1 -Repetitions 2 -Modes @('fixed','cpu','reactive','hybrid') -Duration 90 -WarmupSeconds 90 -RecoverySeconds 60 -PeakRps 32 -CapacityPerPod <measured-capacity> -CalibrationEvidence results/<actual-calibration>/calibration.json
```

- Each trial uses the same seed, profile, processing delay and CPU work. Mode
  order is reproducibly shuffled per repetition to reduce fixed-order effects.
- Each trial holds exactly two ready replicas for an identical seeded prelude.
  Autoscalers are initialized before the prelude with temporary min=max=2. Main
  bounds are restored immediately after the measured workload is accepted;
  release time and original bounds are recorded. Original bounds are also
  restored on error. Fixed mode stays at two replicas throughout. A local
  `/tmp/forecast-history-start` boundary excludes previous trials from prediction
  input. The runner restores the original boundary in its finally block. It
  never clears Prometheus data or restarts Prometheus.
- Use an explicitly reported, evaluated model configuration. The default
  seasonal baseline needs about580seconds of history; a60second prelude is valid
  only for a model whose published minimum history allows it. An explicit RF
  override is a separate evaluated configuration, not a claim that RF won model
  selection. Raw availability and admission are recorded separately.
- The application pod template is hashed and must stay unchanged across trials.
  Do not build, reload, restart or reconfigure the workload during a comparison.
- Load completion is polled; the authoritative workload timestamps come from the
  generator, not from a controller's sleep or polling schedule. The measurement
  window is actual `started_at` through `offered_ended_at` plus configured
  recovery, avoiding different resource windows caused by variable HTTP-drain
  time. Drained `ended_at` is recorded separately. The offering-only endpoint
  `offered_ended_at` defines emitted RPS.
- After each trial, Prometheus query-range samples are collected on a common UTC
  grid, including an explicit query at the exact window endpoint. Raw responses
  and missing/ambiguous-query errors are saved.
- Scheduled offered demand is distinct from actual emitted attempts and
  successful throughput. Generator late/saturated ratio over1%, emission/scheduled
  ratio below95%, cancellation or incomplete/limited records invalidate a trial
  for comparison. Invalid raw observations remain available, but are excluded
  from repetition means.

For a completed result directory:

```powershell
.\.venv\Scripts\python.exe scripts/verification/summarize-experiment.py results/<actual-phase2-run> --plot
```

Reports include individual trials, mean and range across observed valid
repetitions, sample coverage, exact windows and raw scheduler diagnostics.
Pod-hours integrate deployment replica counts times UTC seconds divided by3600.
Missing boundaries, missing values and oversized gaps are never extrapolated or
bridged. Full-window pod-hours and time-weighted means are null unless coverage
is complete; covered partial integrals remain explicitly labelled separately.
CPU is in cores, memory means are MiB, HTTP latency is milliseconds. CPU rates
include a one-minute lookback, including some prelude near the window start.

Forecast MAE/RMSE/bias evaluate unique raw available predictions at the explicit
model target timestamp (last input evaluation time plus horizon), matched to
scheduled offered demand within half a sample step. Generation time remains a
separate freshness timestamp and is not substituted for the target.
Predictions rejected by admission remain in model-error evaluation, avoiding
selection of only admitted forecasts. Admission and scaling outcomes are separate
measurements. These proxies are not cloud billing or proof of enterprise gains.

The API can consume `summary.json` through its optional read-only
`infrapilot-experiment-reports` ConfigMap mounted at `/data/experiments`. Publication
is a separate explicit operation after reviewing the report; the runner does not
publish experimental results or change API configuration itself.

## Bounded failure preparation

`phase2_failures.py` requires `--execute`, the intended local cluster, a hybrid
ScaledObject, a duration15..180seconds and peak demand at most100RPS. It records
observations rather than automatically declaring success.

```powershell
.\.venv\Scripts\python.exe scripts/verification/phase2_failures.py scaler-prometheus-unreachable --execute --duration 90
```

This case temporarily changes both supported Prometheus scaler addresses to the
same Service's closed port1 and restores the exact original trigger array in
finally. Unlike the earlier Service-selector experiment, it forces new scaler
connections. It tests the scaler's unreachable-monitoring-target behavior, not a
Prometheus process crash. Prometheus and its TSDB remain untouched.

Other prepared cases cover predictor unavailability, a real unexpected spike,
bounded high demand, and deliberately unschedulable CPU requests exceeding the
local node's allocatable CPU. Unschedulable injection restores the exact original
container specification; it does not consume impossible physical CPU resources.
Each case saves API, HPA, ScaledObject, pod and event evidence, stops its load,
and restores modified configuration in finally. Restored configuration is not
the same as verified recovery; root must verify final readiness and conditions.
The stale-prediction case requires root to enable `FORECAST_REFRESH_PAUSE_FILE`
under `/tmp`. It creates a new sentinel exclusively, pauses refresh while metrics
remain served, and removes only its own sentinel in finally. It requires a fresh
raw prediction first and at least60seconds to cross the45second freshness limit.
This is kept separate from predictor process unavailability.

No new Phase2 runtime result is claimed merely because these helpers exist.

## Results: run `phase2-20261221T030042Z` (8 RPS/pod, step-recovery profile)

Four modes × two repetitions, shuffled order, `recovery` scenario (32 RPS for 45 s,
then 2 RPS for 45 s), 500 ms / 100,000-iteration profile, 90 s seeded prelude at two
replicas, 60 s recovery window, 5 s query-range grid. All eight trials were
comparison-eligible: every scheduled request was emitted (ratio 1.0), with no
generator rejections and complete records. Each trial carried 1,530 measured requests.

| Mode | Failures | P95 ms (r1 / r2) | Replicas | Pod-hours (each rep) | Scale-up to 4 ready | Back to 2 after drop |
| --- | ---: | --- | --- | --- | --- | --- |
| fixed | 0 | 523 / 534 | 2 | 0.0833 | n/a | n/a |
| CPU HPA | 0 | 526 / 574 | 2–6 | 0.210 / 0.201 | 30 s | not within window |
| reactive KEDA | 0 | 523 / 765 | 2–4 | 0.1417 | 15–20 s | 85–90 s |
| hybrid KEDA | 0 | 526 / 546 | 2–4 | 0.1417 | 15 s | 85 s |

Pod-hours integrate `kube_deployment_status_replicas` over the exact window
(`started_at` to `offered_ended_at` + 60 s = 150 s) on the 5 s grid, divided by
3600. Coverage was complete in every trial. They are replica-time, not node
allocation or billing.

**Hybrid was indistinguishable from reactive.** Scale-up and scale-down timing
matched within one 5 s sample, and pod-hours were identical. The cause was
measured, not assumed:

1. The deployed model was trained on a synthetic series spanning 2.0–17.7 RPS.
   Tree models cannot predict above their training range, so during the 32 RPS
   peak the raw forecast stayed at ~15 RPS, below actual demand. The policy uses
   `max(actual, forecast)`, so the forecast could never change a decision.
2. Forecast MAE was 10.7–11.9 RPS with negative bias (underprediction) in all trials.
3. After demand fell, the stale-high forecast (~15 RPS) was **rejected** by the new
   `abrupt_demand_recovery` guard. The Phase 1 defect (forecast holding replicas
   after recovery) did not recur. The remaining 85–90 s hold comes from HPA
   scale-down stabilisation (60 s window, 1 pod per 30 s), identical in reactive mode.

**The 8 RPS/pod capacity was too conservative.** Fixed mode at two replicas served
the 32 RPS peak (16 RPS/pod) with zero failures and p95 ~530 ms. Recalibration on
2026-12-22 (finer stages, two repeats, corrected probes) measured 17 RPS/pod; see
`docs/assets/calibration-20261222.json`.

The reactive r2 p95 of 765 ms is a single outlier, so two repetitions cannot
separate it from noise. **No mode showed a measurable latency or reliability
advantage on this profile, and the forecast provided no benefit.** This run is not
comparable with later runs: capacity, probe settings and pod template differ.

## Final results: run `phase2-20261225T054001Z` (17 RPS/pod, periodic profile)

**This is the reference comparison for Phase 2.** Raw evidence is in ignored
`results/phase2-20261225T054001Z/`, and the tracked copy of the summary is
[assets/phase2-experiment-summary.json](assets/phase2-experiment-summary.json)
with the chart [assets/phase2-comparison.png](assets/phase2-comparison.png). The same
summary is published to the dashboard's Experiments view.

### Protocol

- Four modes × two repetitions, reproducibly shuffled order
  (reactive, hybrid, cpu, fixed | cpu, fixed, reactive, hybrid).
- Seeded `periodic` scenario: 4–40 RPS, 300 s cycle, 300 s measured load, 60 s
  recovery, giving a 360 s window per trial. Each trial had 6,454 scheduled requests.
  The demo workload profile was 500 ms delay and 100,000 CPU iterations.
- Each trial was preceded by a 300 s seeded prelude at exactly two ready replicas,
  with temporary autoscaler bounds of 2..2. The main bounds (1..6) were restored as
  the measured load started.
- Capacity: 17 RPS/pod from `calibration-20261222T091757Z` (22 RPS passed both
  repeats and 25 failed both; 20 % headroom). The KEDA thresholds match.
- Forecast model `20261222T100045493805Z` (Random Forest, observed telemetry, 30 s
  horizon), with an isolated forecast-history boundary per trial.
- NetworkPolicies were enforced throughout; the laptop was on AC power with a
  keep-awake request, and no standby or clock-change events occurred during the run.

### Validity checks (all eight trials passed)

| Check | Result |
| --- | --- |
| Generator emission / scheduled | 1.00 in every trial; 0 late, 0 saturated, 0 cancelled; max scheduling lag 5–160 ms |
| Records complete, no record limit | Yes, all trials |
| Prometheus coverage of window (replicas, CPU, memory) | 100 % in all trials (5 s grid) |
| Measurement window | 360.0 s in all trials, from generator timestamps |
| Workload pod template | One SHA-256 (`4dfec74f…`) across all trials, equal to the calibration template |
| Forecast-history isolation | 8 distinct boundaries; same model version in all trials |
| `comparison_eligible` | True for 8/8 |

### Results (mean of two repetitions, range in brackets)

| Mode | Failed requests (of 12,908) | p95 ms | p99 ms | Pod-hours | Ready capacity < demand, s | Longest shortage, s | Unserved demand at capacity, request-s | Replica-hours above need |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| Fixed (2 pods) | 0 | 596 (574–618) | 765 (667–864) | 0.200 (0.200–0.200) | 75 (75–75) | 75 | 270 | 0.053 |
| CPU HPA | 0 | **546** (545–546) | **606** (600–612) | 0.532 (0.523–0.540) | **0** | 0 | 0 | 0.349 |
| Reactive KEDA | 32 (0 / 32) | 611 (568–653) | 1379 (638–2121) | 0.206 (0.204–0.208) | 30 (30–30) | 20 | 82 (70–95) | 0.044 |
| Hybrid KEDA | 0 | 685 (590–781) | 891 (752–1031) | **0.202** (0.195–0.208) | 28 (25–30) | 18 (15–20) | 72 (70–75) | **0.038** |

Shortage, unserved demand and excess are computed against the *calibrated*
capacity: ready replicas × 17 RPS is compared with offered demand on the 5 s grid.
Because 17 already includes 20 % headroom, a "shortage" by this measure is not an
SLO breach. Fixed mode shows this: it spent 75 s per trial below calibrated
capacity at the 40 RPS peak (20 RPS/pod), yet served every request.

**Forecast accuracy (raw predictions at their target time, all modes).**
MAE 2.9–3.9 RPS, RMSE 7.1–8.4 RPS, bias +2.7 to +2.9 RPS (over-prediction), 23–24
evaluable pairs per trial. The forecast service runs in every mode, but only
hybrid uses it for scaling.

### Interpretation, including negative results

1. **Hybrid did not measurably outperform reactive.** Its shortage was 28 s
   against 30 s, about one 5 s sample, and pod-hours were −1.9 %. Both differences
   are within the noise of two repetitions. Its mean p95 was *worse* (685 vs 611 ms),
   and hybrid-r1's p95 of 781 ms exceeded the 750 ms SLO used for calibration,
   with 0 failures. Reactive-r2 had 32 failures (31 HTTP errors and 1 network
   error), all in the 45–75 s window while the third pod was starting. None of
   these latency or failure differences is consistent across repetitions, so none
   is attributed to the mode.
2. **Why the forecast changed so little (measured).**
   - On the first ramp the admitted forecast led actual demand by 3–8 RPS. For
     example at t+15 s: forecast 30.5, actual 26.0. But with 2 replicas the forecast
     must exceed 2 × 17 × 1.1 = 37.4 RPS before the HPA's default 10 % tolerance
     allows a scale-up. In the 15 s-spaced samples inspected, the forecast crossed
     that threshold at most one sample before actual demand did. Desired replicas
     reached 3 by the t+60 s sample in both modes.
   - On the second ramp the forecast was **rejected** by the `excessive_uplift`
     guard: it predicted 19–22 RPS while the 60 s mean was 5–7 RPS, beyond the
     3× limit. That is the moment a forecast would help most. During the smooth
     decline into the trough, `abrupt_demand_recovery` also rejected forecasts.
     Replaying `admission.admit()` on the recorded series reproduced every recorded
     rejection in hybrid-r1.
   - With a 30 s horizon, a 15 s forecast refresh, input lag and a 15 s HPA sync,
     the effective lead is short. It shortened the ramp shortage by at most one
     5 s sample (25–30 s in hybrid against 30 s in reactive).
3. **CPU HPA had the best latency and zero shortage, at 2.6× the pod-hours.**
   It scaled to 6 replicas in every trial, because CPU utilisation from the
   CPU-heavy profile crossed its target long before request capacity ran out.
   That trade-off depends on the CPU target. It is not evidence that CPU scaling
   is better in general.
4. **Fixed 2 pods was cheapest (0.200 pod-hours) and served all requests.** It
   used 20 RPS/pod at the peak, which is inside the 22 RPS calibration pass. On
   this short profile, autoscaling bought scale-*down* during troughs (reactive
   and hybrid fell to 1 replica) but not lower total cost than fixed at 2.
5. Two repetitions establish no statistical significance. This is one local
   laptop, one workload profile and one synthetic periodic shape.

**Conclusion.** The predictive path works end-to-end: forecasts are generated,
evaluated, admitted or rejected with explicit reasons, and consumed by KEDA.
On this profile it produced **no measurable benefit** over reactive KEDA. Three
changes could let a forecast help: a longer horizon matched to pod start-up,
uplift limits tuned on validation data rather than fixed at 3×, and workloads
with slower scale-up. Each would need its own controlled evaluation.

### Earlier and interrupted runs (pilot evidence, excluded from the comparison above)

| Run | Status | Reason excluded |
| --- | --- | --- |
| `phase2-20261221T030042Z` | Complete | 8 RPS/pod capacity, synthetic-trained model, older probes (see section above) |
| `phase2-20261222T100204Z` | 3 of 8 trials | Laptop Modern Standby (idle timeout) froze the cluster during `fixed-r1` warmup |
| `phase2-20261222T111749Z` | 1 of 8 trials | Lid closed at 17:00 local; Windows forced standby ("battery drain budget exceeded"), which a keep-awake request cannot prevent. `hybrid-r1` warmup timed out; the runner restored bounds and history |

The completed pilot trials agree with the final run. For example, reactive-r1 of
`111749Z` recorded 6,454 requests, 0 failures, p95 568 ms and 0.191 pod-hours.
Their raw evidence is kept in `results/` but is not averaged with the final run.
Long benchmarks require AC power and the lid open.
