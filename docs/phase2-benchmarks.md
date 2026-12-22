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
