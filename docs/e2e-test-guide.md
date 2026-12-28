# End-to-end test and demo guide

For: developers reviewing or demonstrating InfraPilot on the local kind cluster.
It covers how the system works, then 12 test cases with commands, expected
results, and what each result proves. All commands are PowerShell, run from
`D:\projects\poc`. Allow about 75 minutes for everything, or about 25 minutes for
the core path (TC-01 to TC-06).

## 1. How it works (5-minute read)

```
loadgen ──HTTP──▶ demo-app (1..6 pods)          Prometheus (5 s scrape)
   │ exports offered RPS          ▲                  ▲     │
   └──────────── scraped ─────────┼──────────────────┘     │ query_range
                                  │ scale                   ▼
                     HPA ◀── KEDA ScaledObject ◀── forecast-service (RF, +30 s)
                                  ▲   two triggers           │ admission guard
             platform-api (read-only) ──▶ React dashboard    ▼
                                                     forecast valid / reason
```

- **Workload.** `demo-app` answers each request after 500 ms of delay plus CPU work,
  with a 500m CPU limit per pod. Measured capacity is **17 RPS per pod**: 22 RPS
  passed in two repeats and 25 failed, so 20 % headroom gives 17. The evidence is
  in `docs/assets/calibration-20261222.json`.
- **Load generator.** A seeded open-loop generator that sends on a schedule rather
  than waiting for replies. It exports the *offered* demand separately from
  completed throughput, so a slow app can't hide demand.
- **Forecaster.** A Random Forest trained on observed telemetry predicts total RPS
  30 s ahead every ~15 s. An **admission guard** rejects implausible predictions,
  with a reason (`/api/v1/forecast/latest` → `admission_reason`):
  - `idle_demand_guard`: no traffic.
  - `abrupt_demand_recovery`: demand just dropped.
  - `outside_training_demand_range`: outside the 4–40 RPS range it was trained on.
  - `excessive_uplift`: more than 3× current demand.
  - Stale forecasts (over 45 s old) are ignored too.
- **Scaling (hybrid mode).** KEDA has two Prometheus triggers, `actual RPS` and
  `forecast RPS (or 0 if not admitted)`, each with target 17 per pod. The HPA takes
  the **max** of the two. Limits: 1..6 replicas; scale up by 2 pods per 15 s; scale
  down by 1 pod per 30 s after a 60 s stabilisation window. The HPA ignores ratios
  within ±10 %.
- **Failure design.**
  - **Predictor down or stale:** the forecast trigger becomes 0, so scaling is purely
    reactive and nothing errors.
  - **Prometheus unreachable:** the HPA holds the current count. After repeated
    failures KEDA's fallback raises replicas to 3, but never lowers them.
- **Read path.** `platform-api` holds the only Kubernetes token (get/list). The
  dashboard only reads and never fabricates values (it shows *Unknown*).
- **Security.** Pods run non-root with read-only filesystems and the `restricted`
  Pod Security standard. Default-deny ingress NetworkPolicies allow only the
  arrows above.
- **Other modes for comparison:** `fixed` (2 pods), `cpu` (CPU HPA) and `reactive`
  (actual trigger only).

**Measured result to keep in mind:** on the controlled benchmark, hybrid was **not**
measurably better than reactive. Partly this is the HPA's 10 % tolerance absorbing
the forecast's small lead; partly the uplift guard rejects forecasts on steep ramps.
See `docs/phase2-benchmarks.md`. These test cases show that the system *works and
fails safely*, not that prediction pays off.

## 2. One-time setup for the session

Open one terminal per tunnel and leave them running. Any free local port works;
these avoid ports that are often taken (5173, 3000, 8000):

```powershell
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/frontend 5174:8080
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/platform-api 8001:8000
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/loadgen 8002:8000
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/grafana 3001:80
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/prometheus-server 9090:80
```

In your working terminal, define these helpers (paste once per session):

```powershell
$K = '.\.tools\kubectl.exe'; $C = @('--context','kind-infrapilot','-n','infrapilot')
function Start-Load([string]$Scenario='periodic',[int]$Duration=900,[int]$Peak=40,[int]$Period=300) {
  $body = @{scenario=$Scenario;duration=$Duration;peak_rps=$Peak;period_seconds=$Period;delay_ms=500;cpu_iterations=100000} | ConvertTo-Json
  Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8002/api/v1/start -ContentType 'application/json' -Body $body }
function Stop-Load { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8002/api/v1/stop -ContentType 'application/json' -Body '{}' }
function Get-Overview { $o = Invoke-RestMethod http://127.0.0.1:8001/api/v1/overview
  '{0:T} health={1} mode={2} actual={3} forecast={4} ({5}) desired={6} ready={7}' -f (Get-Date), $o.platform_health, $o.scaling_mode,
    $o.actual_rps.value, $o.forecast_rps.value, $o.forecast_state, $o.desired_replicas.value, $o.actual_replicas.value }
function Get-Forecast { Invoke-RestMethod http://127.0.0.1:8001/api/v1/forecast/latest | Select-Object demand_rps,valid,available,admission_reason,effective_model,generated_at }
function Watch-Platform([int]$Seconds=300) { $end=(Get-Date).AddSeconds($Seconds); while((Get-Date) -lt $end){ Get-Overview; Start-Sleep 10 } }
```

Only one load can run at a time; a second `Start-Load` returns HTTP 409. Before a
new test, run `Stop-Load` and wait until the pods have scaled back to 1. Fault
tests (TC-07 to TC-11) start their own load and require **hybrid** mode.

Note: `Get-Overview` reads the API's `{value: …}` metric fields. If the API shape
differs, `Invoke-RestMethod http://127.0.0.1:8001/api/v1/overview | ConvertTo-Json -Depth 5`
shows the raw response.

## 3. Test cases

Record PASS or FAIL for each. "Expected" values come from measured runs at 17 RPS/pod.

### TC-01: Platform health (2 min)

```powershell
.\scripts\verification\verify-platform.ps1
```
**Expected:**
- All Deployments are rolled out.
- `demo_scrape_up = 1` and `forecast_available = 1`.
- The last line is `Platform API capacity matches policy: capacity 17 RPS/pod`.
- `forecast_valid = 0` is correct when idle (`idle_demand_guard`).

**Proves:** the stack is deployed, scraping works, and the API uses the measured capacity.

### TC-02: Network security allow-list (1 min)

```powershell
.\.venv\Scripts\python.exe scripts\verification\verify_network_policies.py
```
**Expected:** 13 PASS lines and `{"checks": 13, "failures": 0}`, with both KEDA
scalers `Happy`.

**Proves:** five legitimate paths work and five illegitimate ones are blocked, such
as demo-app→Prometheus and frontend→demo-app.

**Negative control (optional):** delete the policies with
`& $K --context kind-infrapilot delete -f kubernetes/security/network-policies.yaml`
and rerun. The five "blocked" checks now FAIL as OPEN, which shows the test can
detect missing policies. Reapply with `apply -f` and rerun until you get 13/13.
If enforcement ever looks inconsistent, restart the kindnet agent
(`& $K --context kind-infrapilot -n kube-system rollout restart ds/kindnet`); it can
fail open (see `docs/security.md`).

### TC-03: Dashboard and API read path (3 min)

Open `http://127.0.0.1:5174` and click all six pages.

**Expected:**
- The badge reads **available**, and no page shows the red "Platform API
  unavailable" alert.
- **Overview:** six live metric cards.
- **Predictive analytics:** the model is `random_forest`, the training source is
  `observed-periodic.csv`, and a validation table is shown.
- **Infrastructure:** one node, the deployments with their image versions
  (api 0.2.2, forecast 0.3.0, frontend 0.2.2), and the pods.
- **Experiments:** `baseline` and `phase2` (Schema 2).
- **Events:** recent Kubernetes events.

API docs are at `http://127.0.0.1:8001/docs`.

**Proves:** the operational API reads live data from Prometheus, Kubernetes and the
forecaster, and the read-only UI renders it.

### TC-04: Hybrid autoscaling under periodic load (15 min, the main demo)

```powershell
Start-Load                       # periodic 4..40 RPS, 300 s cycle, 15 min
Watch-Platform 600               # or watch the Autoscaling page
& $K @C get hpa -w               # optional, in another terminal
```
**Expected per 5-minute cycle:**
- Demand rises from about 4 to about 40 RPS. Desired replicas go 1 → 2 → **3**:
  3 once demand passes about 37 RPS (2 × 17 + 10 %). Ready replicas follow within
  about 15 s.
- At the peak, the recommendation reads "capacity 17 RPS/pod, recommend 3 replicas".
- As demand falls, replicas step down to 1. The first step comes only after the
  60 s stabilisation window.
- `forecast_state` alternates between `admitted` and `not_admitted`. On the steep
  rise from 4 RPS, expect `excessive_uplift`; while demand is falling, expect
  `abrupt_demand_recovery`.
- **Autoscaling page:** the forecast curve (orange) tracks or slightly leads actual
  demand (green), and the replica chart steps 1→3→1.
- **Grafana** (`http://127.0.0.1:3001`; password via `.\scripts\deployment\start-demo.ps1`):
  the *Autoscaling Behaviour*, *Forecasting Performance* and *Predictive Reactive Comparison* dashboards show the
  same data.

**Pass if:** replicas reach 3 at the peak and return to 1 in the trough, the
health badge stays available, and the demo-app pods show 0 restarts
(`& $K @C get pods`).

**Proves:** the full loop (offered load → metrics → forecast and admission → KEDA →
HPA → pods → dashboard).

Run `Stop-Load` when done, or let it finish.

### TC-05: Forecast service contract (2 min, during TC-04)

```powershell
Get-Forecast
Invoke-RestMethod http://127.0.0.1:8001/api/v1/models/active | Select-Object selected_model,horizon_seconds,training_demand_range,source
```
**Expected:**
- `available = True` and `effective_model = random_forest`.
- `generated_at` is within about 15–30 s of now.
- `valid` is True or False, with a matching `admission_reason`.
- The training range is `4, 40` and the horizon is 30.

**Proves:** the forecast is fresh and versioned, and every rejection is explained.

### TC-06: Mode switching (10 min)

Switch modes with idle load, starting each run with `Start-Load -Duration 300`:

```powershell
.\scripts\deployment\set-scaling-mode.ps1 -Mode fixed      # replicas stay at 2
.\scripts\deployment\set-scaling-mode.ps1 -Mode cpu        # CPU HPA; expect it to scale higher (up to 6)
.\scripts\deployment\set-scaling-mode.ps1 -Mode reactive   # KEDA, actual trigger only
.\scripts\deployment\set-scaling-mode.ps1 -Mode hybrid     # restore (required for TC-07..11)
& $K @C get scaledobject,hpa
```
**Expected:**
- Exactly one autoscaler exists per mode (none in fixed), and the dashboard's
  *Scaling context* shows the mode.
- In `cpu` mode, replicas climb to 6, because the CPU-heavy profile crosses the
  CPU target early. That is the 2.6× pod-hours seen in the benchmark.

**Proves:** the four strategies are isolated and switchable.

### TC-07: Predictor outage, reactive scaling continues (about 3 min)

```powershell
.\.venv\Scripts\python.exe scripts\verification\phase2_failures.py predictor-unavailable --execute --duration 120 --peak-rps 40
```
**Expected:**
- forecast-service is scaled to 0, and both KEDA triggers stay `Happy`: the
  forecast trigger reads 0 through `or vector(0)`, and fallback is not engaged.
- desired replicas reach **3** (⌈40/17⌉) from actual demand alone.
- The predictor is restored automatically and returns Ready.

**Proves:** the ML component is optional for safety; losing it degrades scaling to
reactive, not to broken.

### TC-08: Stale forecast detection (about 3 min)

```powershell
.\.venv\Scripts\python.exe scripts\verification\phase2_failures.py stale-prediction --execute --duration 90 --peak-rps 16
```
**Expected:**
- The forecast refresh is paused while metrics are still served.
- After about 47 s the forecast is treated as unavailable or stale (older than the
  45 s freshness limit), and scaling continues on actual demand. 16 RPS fits in
  one pod at 17 RPS/pod, so replicas may stay at 1. The point is the stale
  transition and the absence of errors.
- The pause sentinel is removed automatically.

**Proves:** stale predictions can't drive scaling.

### TC-09: Unexpected spike, measuring reactive lag (about 3 min)

```powershell
.\.venv\Scripts\python.exe scripts\verification\phase2_failures.py unexpected-spike --execute --duration 120 --peak-rps 48
```
**Expected:**
- Load jumps 2 → 48 RPS for about 36 s, and the forecast can't anticipate it.
- Replicas scale to about 3, but during the lag one pod sheds load with HTTP 429,
  and p95 rises above 750 ms.
- The run's `configuration.json` → `load_outcome` shows success and error counts.
- **0 pod restarts.**

**Proves:** fail-safe overload behaviour, with load shed instead of crashes, and it
quantifies the cost of reactive lag. This is a known limit; the remedy is headroom,
not prediction.

### TC-10: Monitoring outage (about 3 min, no load)

```powershell
.\.venv\Scripts\python.exe scripts\verification\phase2_failures.py scaler-prometheus-unreachable --execute --duration 90
```
**Expected:**
- KEDA failure counts rise, the HPA condition shows `ScalingActive=False`, and
  replicas are **held**: no flapping, no scale to 0.
- KEDA's fallback (`currentReplicasIfHigher`, 3 replicas) may engage around or just
  after restoration. It never scales down.
- The triggers are restored automatically.

**Proves:** monitoring loss freezes scaling safely. The documented gap is that no
scale-up is possible for about the first minute of an outage.

### TC-11: Unschedulable capacity (about 3 min)

```powershell
.\.venv\Scripts\python.exe scripts\verification\phase2_failures.py unschedulable-cpu --execute --duration 90 --peak-rps 40
```
**Expected:**
- The new pods are `Pending` (`Insufficient cpu`), and the old pods keep serving.
- desired replicas are greater than ready replicas. The dashboard shows "desired
  replica(s) not ready" and the Events page shows `FailedScheduling`.
- The template is restored automatically.

**Proves:** the platform surfaces capacity problems that Kubernetes itself won't
alarm on.

After TC-07 to TC-11, summarise the evidence:

```powershell
.\.venv\Scripts\python.exe scripts\verification\summarize_failures.py (Get-ChildItem results -Directory -Filter 'phase2-failure-*' | Sort-Object Name | Select-Object -Last 5).FullName
```

Then confirm the cluster is clean: `& $K @C get pods,scaledobject`. Expect all pods
Running and the hybrid ScaledObject at 1..6.

Optional, `saturation` at 100 RPS: replicas cap at 6. At 17 RPS/pod, 100 RPS needs
exactly 6, so the API's `capacity_limited` flag will **not** turn on. The generator
also can't emit a full 100 RPS on a laptop. This case only checks the cap.

### TC-12: Automated suites (3 min)

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
cd frontend; npm test; npm run build; cd ..
.\.venv\Scripts\python.exe scripts\verification\ci-security-contract.py
.\scripts\verification\validate-terraform.ps1
```
**Expected:** 83 Python tests OK; 10 frontend tests pass; the build succeeds; the
contract prints OK; the 3 Terraform roots are valid. The Terraform step needs
network access for provider downloads.

## 4. Optional: full controlled benchmark (about 90 min)

```powershell
.\scripts\deployment\run-experiment.ps1 -Repetitions 2 -Modes @('fixed','cpu','reactive','hybrid') -Duration 300 -WarmupSeconds 300 -RecoverySeconds 60 -PeakRps 40 -Scenario periodic -PeriodSeconds 300 -CapacityPerPod 17 -CalibrationEvidence results/calibration-20261222T091757Z/calibration.json
```
Keep the laptop **on AC power with the lid open**; closing it forces standby and
invalidates the run. Then summarise it with
`.\.venv\Scripts\python.exe scripts\verification\summarize-experiment.py results/<run> --plot`
and compare with `docs/phase2-benchmarks.md`.

## 5. Troubleshooting

| Symptom | Fix |
| --- | --- |
| A port-forward says the port is in use | Pick another local port (left-hand number) |
| Dashboard *Disconnected* or *Unknown* | A tunnel died (pods restarted); rerun it |
| `Start-Load` returns 409 | A load is already running; `Stop-Load` |
| Fault script: "Expected a single hybrid ScaledObject" | `set-scaling-mode.ps1 -Mode hybrid` |
| NetworkPolicy checks inconsistent | Restart `ds/kindnet`, rerun TC-02 |
| Everything frozen after a break | The laptop slept; check `docker ps`, then rerun TC-01 |

## 6. What this does not show

- No predictive advantage was measured.
- No Azure deployment. Terraform is validated only.
- Not production security: the old vulnerability DB and 53 unfixed HIGH OS
  advisories per Python image remain.
- A single node with no node autoscaling.
- Two benchmark repetitions on one laptop.

See `docs/delivery-report.md` for the full readiness assessment.
