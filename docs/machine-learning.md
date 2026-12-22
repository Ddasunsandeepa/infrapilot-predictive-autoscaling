# Forecasting lifecycle

## Forecast admission hardening

The recovery guard rejects a positive forecast when the latest observed demand
falls below `FORECAST_RECOVERY_RATIO` (default0.5) times the recent mean and the
forecast exceeds the latest demand (with the idle floor). It reacts immediately
to `[40,40,40,40,40,0]`, preserving the raw forecast for diagnosis while excluding
it from scaling. This conservative guard may miss a real imminent rebound;
independent reactive demand remains active. Ordinary rising ramps remain eligible.

For explicitly controlled stale-forecast tests only, set
`FORECAST_REFRESH_PAUSE_FILE` to a trusted local sentinel path. Creating that file
pauses refresh without modifying the existing prediction/timestamp or stopping
metrics. Removing it resumes refresh. Disabled by default; there is no public
mutation endpoint. Forecast freshness still expires normally while paused.

For a separately labeled short benchmark, `FORECAST_MODEL_OVERRIDE=random_forest`
selects the already trained/evaluated RF in the same artifact. This does not
change the validation winner or retrain the model. The latest endpoint reports
`effective_model`, `validation_winner`, `model_override` and the effective minimum
history requirement (60 seconds for RF). Only evaluated whitelisted models are
accepted. This operational override is not a claim that RF outperformed the winner.

Alternatively configure `FORECAST_HISTORY_START_FILE=/tmp/forecast-history-start`
and initialize that file with a numeric Unix timestamp. The worker reads it each
refresh, allowing the local experiment runner to advance the boundary without a
pod restart. The file must exist and be finite/nonnegative; future boundaries
are rejected when fetching. Advancing it immediately makes older forecasts
ineligible. Writes should use an atomic temporary-file rename to avoid partial
reads; failures revoke admission rather than using an unvalidated boundary.

Raw demand predictions remain exposed even when policy rejects them. The existing
`infrapilot_forecast_valid` metric and API `valid` now mean fresh **and admitted**;
`infrapilot_forecast_available`/API `available` separately mean a fresh prediction
exists. `admission_reason` and `reactive_fallback_used` explain rejection. The
fallback indicator means the predictive input is neutralized; it does not prove
that an external reactive controller is healthy. No alternate model is silently
substituted. These are conservative uncalibrated heuristics, not statistical
confidence estimates or proof of forecast accuracy.

Defaults reject positive forecasts when all six recent demand samples are <=0.5
RPS (`FORECAST_IDLE_RPS`), forecast uplift beyond three times recent mean demand
(`FORECAST_MAX_UPLIFT_RATIO`), and mean demand outside the saved training range.
Older artifacts lack the training range, so that check is unavailable until a
new artifact is explicitly trained. These controls intentionally sacrifice
prediction of a spike from idle demand to prevent unsupported seasonal forecasts
holding replicas after recovery. Validate thresholds on independent comparable
runs before relaxing them. The independent reactive metric remains unchanged.

Set `FORECAST_HISTORY_START` to the run-start Unix timestamp to exclude earlier
experiment history without rebuilding or retraining. New isolated history must
warm up again, including the selected seasonal model's required observations.
Readiness now means a trusted model is loaded; prediction availability, admission
and freshness are separate diagnostic states so endpoints stay reachable during
warm-up or rejection. Query or inference failure immediately revokes admission
and retains the previous raw prediction and generation timestamp for diagnosis.

## Collect observed local measurements

With the local Prometheus port-forward running, choose a contiguous period when
the independent load exporter was being scraped. Unix timestamps are required:

```powershell
$end = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - 15
$start = $end - 3600
.\.venv\Scripts\python.exe -m infrapilot.forecasting.collect --start $start --end $end --output results/observed.csv
.\.venv\Scripts\python.exe -m infrapilot.forecasting.model --input-csv results/observed.csv --sample-seconds 10 --output results/observed-model.joblib
```

This read-only collector exports timestamp, offered demand, CPU cores, memory
bytes, in-flight work, p95 latency and available replicas. Missing optional metrics
are blank, never zero. Absent, irregular, negative or nonfinite demand aborts
collection. Query ranges are limited to 24 hours and sampling to at least ten
seconds. The actual-demand query checks exporter health and scrape freshness;
no synthetic values are substituted. The training CLI currently uses demand only;
optional columns are retained for analysis, not silently treated as model inputs.
The timestamp-free generic training CSV interface assumes equally spaced rows;
use the collector to validate the grid before training on observed data.

Train a genuine Random Forest and compare it with persistence, a six-sample
moving average and (where history permits) seasonal naive forecasting:

```powershell
python -m infrapilot.forecasting.model --output results/model.joblib
```

Default data is explicitly synthetic recurring traffic, seed 42. The default
30-second horizon (three ten-second samples) supports short laptop demonstrations;
it is not the proposed five-minute production horizon. Set `--horizon-steps 30`
with ten-second sampling to evaluate five minutes consistently. CSV input is
supported through `--input-csv`, with a `demand_rps` column, equally spaced rows,
oldest first. Input must describe offered demand rather than completed throughput.

Features are six historical demand observations and their mean, maximum,
standard deviation and trend. Labels are demand at the direct forecast horizon.
The chronological split uses 60% for training, 20% for model selection and a final
20% for held-out evaluation. Origins whose labels cross either split boundary
are purged. It does not randomly
shuffle time-series records. Metrics include MAE, RMSE, bias and the fractions of
underprediction and overprediction. The model with the lowest holdout MAE is
selected using validation MAE, while final test metrics are reported separately;
Random Forest is genuinely trained even if a simpler baseline wins.
Feature importance describes predictive association, not causality.

Artifacts include a trusted-local joblib bundle, a CSV snapshot of the training
series, and JSON metadata containing
configuration, feature names, provenance, evaluation, timestamps and version.
Joblib can execute code during loading: never load downloaded or untrusted models.
Generated artifacts belong in ignored `results/`, not source control.

The forecast API loads `MODEL_PATH` once at startup, queries Prometheus every
15 seconds, and exposes `infrapilot_forecast_demand_rps`, generation timestamp,
horizon, validity, errors and duration. The default demand query is
`max(infrapilot_load_offered_rps)` with a 30-second scrape timestamp freshness
guard, independently exported by the load generator.
It validates a single equally spaced finite nonnegative series with recent data.
Missing history or invalid predictions increment errors without refreshing the
old generation timestamp. A prediction expires after 45 seconds. Readiness
requires a loaded model and a fresh forecast; liveness does not depend on metrics.

The container trains a reproducible synthetic model during image construction.
This enables a self-contained demo; it does not demonstrate generalization to
enterprise workloads. Fit on recorded local runs and compare on later independent
runs before making claims about predictive scaling benefit.

For a direct host process after training, explicitly select the trusted artifact
and the local Prometheus port-forward:

```powershell
$env:MODEL_PATH = 'results/model.joblib'
$env:PROMETHEUS_URL = 'http://127.0.0.1:9090'
.\.venv\Scripts\python.exe -m uvicorn infrapilot.forecasting.service:app --host 127.0.0.1 --port 8001
```

The metadata proxy used by the platform API is read-only and permits only fixed
forecast/model paths. Its dependency failures return 503; stale forecasts retain
their original timestamps and validity flag rather than being relabeled fresh.

## Executed synthetic evaluation

The training command above was executed successfully on Python 3.12 in the project
virtual environment on 2026-12-17. It trained 80 Random Forest trees on 856 origins,
selected among models using 285 validation origins, and evaluated on 285 later
test origins. The synthetic series contains 1,440 ten-second observations.

| Model | Test MAE (RPS) | Test RMSE (RPS) | Test bias (RPS) |
| --- | ---: | ---: | ---: |
| Random Forest | 0.8590 | 1.6803 | 0.0351 |
| Persistence | 2.2109 | 3.9581 | 0.0683 |
| Moving average | 3.4256 | 4.7298 | 0.1330 |
| Seasonal naive, period 60 samples | 0.6210 | 0.7588 | 0.0134 |

Seasonal naive won validation MAE (0.5110 RPS versus Random Forest 0.7560), so the
default artifact selects that baseline. This is a measured forecasting result on
synthetic data, not a Kubernetes autoscaling or latency improvement measurement.
The selected seasonal model needs 58 history samples for a three-step horizon,
roughly ten minutes of live telemetry after a new Prometheus deployment. Forecast
readiness deliberately remains false until sufficient real history is available.
Use the metadata JSON for full precision, model version and split boundaries.

Verification: `.venv\Scripts\python.exe -m unittest discover -s tests -p
test_forecasting.py -v` completed with nine passing tests. They cover trained
inference, chronological boundary purging, invalid values, missing history,
freshness, real loopback HTTP parsing, API responses and metrics, successful
refresh, and failure preserving the prior prediction timestamp.

Implementation interfaces were checked against the official
[scikit-learn 1.6 RandomForestRegressor API](https://scikit-learn.org/1.6/modules/generated/sklearn.ensemble.RandomForestRegressor.html).

## Observed-telemetry evaluation (2026-12-22) — deployed model

**Why the synthetic model was replaced.** The previous artifact trained on a
synthetic series spanning 2.0–17.7 RPS. Benchmarks peaked at 32–48 RPS. A Random
Forest averages training targets and cannot predict above that range, so live
forecasts plateaued near 15 RPS. They stayed below actual demand and never
influenced `max(actual, forecast)`. The admission guard also correctly rejected
them as `outside_training_demand_range`.

**Data.** `scripts/verification/collect_training_series.py` drove the live load
generator through a 30-minute `periodic` profile (peak 40 RPS, 300 s cycle, seed 42,
500 ms / 100,000-iteration requests). It then exported the offered-demand series
Prometheus **actually scraped**, on a 10 s grid, rejecting gaps. Result: 181 regular
samples, 4–40 RPS, committed as `config/training/observed-periodic.csv`. The
generator emitted 38,528 of 38,706 scheduled requests (0.46% generator-late).

**Method.** Unchanged: direct 3-step (30 s) horizon, chronological 60/20/20 split,
origins purged so no training label falls in validation and no validation label
falls in test. The model is selected on validation MAE only and evaluated once on
test. 100 training, 33 validation and 34 test origins.

| Model | Validation MAE | Test MAE | Test RMSE | Test bias |
| --- | ---: | ---: | ---: | ---: |
| **Random Forest (selected)** | **0.378** | 0.509 | 0.693 | +0.140 |
| Seasonal naive, 60 samples (600 s = 2 cycles) | 1.152 | 0.029 | 0.171 | +0.029 |
| Persistence | 6.909 | 7.176 | 7.959 | −0.941 |
| Moving average (6) | 12.212 | 11.716 | 13.138 | −1.069 |

Seasonal naive scored better on test than the selected Random Forest. Switching
after seeing test results would leak test information, so the validation winner is
deployed. Both are within about 0.5 RPS of a 4–40 RPS signal. The 6-sample `trend`
feature carries 67% of Random Forest importance.

**Interpretation limits.** The workload is a deterministic sine wave, so
near-perfect predictability is expected and **says nothing about real traffic**.
With only ~6 cycles of history the test set covers about one cycle. The point of
this step was a model that is *in range* and *current* for the benchmark workload,
which makes the hybrid comparison meaningful. It does not show that this model
predicts production demand. Full metadata: `docs/assets/model-observed-evaluation.json`.
The forecast image (0.3.0) retrains deterministically from the committed CSV at
build time. The image's metadata reproduces test MAE 0.509.
