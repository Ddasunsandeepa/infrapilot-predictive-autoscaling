# Implementation evidence

## Initial verification — 2026-12-17

- Root independently verified as `D:/projects/poc`, branch main, no commits/remotes.
- Parent metadata is outside the scope of all changes. Reference snapshots ignored.
- Existing Python demonstration and six unit tests independently verified.
- Python 3.12.0, Node 24.21.0, npm 11.19.0; Docker Engine 29.8.0 responds
  outside sandbox. WSL status initially permission denied; not treated as absent.
- Helm, kind, Terraform absent on PATH. Installing workspace-local tools only.
- User's implementation directive authorizes independent parallel workstreams.
- No Azure deployment or external repository operations authorized or attempted.

## Verified implementation

| Check | Command/evidence | Actual result |
| --- | --- | --- |
| Python suite | `.venv/Scripts/python -m unittest discover -s tests -v` | 37 passed on Dec 18; includes actual two-process HTTP integration and collection validation |
| Frontend tests | `node --experimental-strip-types frontend/tests/measurement.test.ts` | 3 passed |
| Frontend build | `npm run build` | TypeScript + Vite 6.4.6 production build passed |
| Frontend audit | `npm audit --audit-level=moderate` | 0 vulnerabilities after fixing critical Vite advisory |
| Terraform formatting | `.tools/terraform fmt -check -recursive infrastructure/terraform` | Passed |
| Terraform initialization | `init -backend=false -input=false` in bootstrap/dev/staging | Passed; signed azurerm 4.27.0 downloaded |
| Terraform validation | `validate` in bootstrap/dev/staging | All three passed; no cloud deployment implied |
| kind | `kubectl --context kind-infrapilot get nodes` | Single Ready node, Kubernetes 1.32.8 |
| Images | Docker build and kind load | All five images built and loaded; frontend/API rebuilt with current fixes |
| Monitoring | Live Prometheus service proxy queries | Offered demand, application counters and deployment replicas return real series |
| Grafana | Service `/api/health`, mounted dashboard files | Version 12.0.2, database ok, six dashboards provisioned |
| Metrics Server | `kubectl --context kind-infrapilot top nodes` | Working; sampled node usage 304m CPU / 1534Mi memory |

Workspace-local tools: kind 0.27.0, Helm 3.17.3, Terraform 1.11.4,
kubectl 1.32.8, checksum verified against official downloads. WSL2 runtime
confirmed; Docker reports 12 CPUs and approximately 15.5GiB available. Unrelated
pre-existing containers remain running and untouched.

## Initial live scaling smoke

Reactive KEDA responded to 40 offered RPS: sampled available replicas rose from
1 to 4, then recovered to 1 after demand returned to zero. Completed workload
JSON records 1260 successful requests, zero failures, p95 0.109673 seconds.
The runner was interrupted by an executable file lock during a concurrent
kubectl download; raw completed workload results were recovered separately.
This is a partial-run smoke observation, not a completed comparative benchmark.
Raw evidence: ignored `results/kubernetes-20261217T064701Z/`.

The container trained a real Random Forest and selected a seasonal baseline
using validation MAE. Synthetic held-out evaluation is in `machine-learning.md`.
Forecast readiness waits for about ten minutes of actual offered-demand history.
The four-mode comparison subsequently completed; see the final verification below.

## Resolved integration issues

- Quay image pulls failed certificate validation. Prometheus now uses the official
  Docker Hub image, preserving TLS verification. Optional config reload sidecar
  is disabled locally; changes require Helm upgrade/restart as documented.
- Vite 6.4.1 audit found a critical advisory. Patched to 6.4.6, rebuilt and audited
  successfully. No suppression used.
- Initial npm processes overlapped and failed; cleaned only generated local
  node_modules, performed a single install, and verified a clean build.
- Tool downloads now stage temporary files before replacing executables.

## Remaining verification and limitations

- Azure provisioning not attempted: requires explicit budget/account approval.
- Container and IaC scans were executed locally; unresolved vendor and configuration findings remain visible in `security.md`.
- CI workflows are local files, not proof of execution on GitHub.
- No demonstrated cost savings or predictive latency improvement.
- Capacity threshold 10 RPS/pod is illustrative and requires calibration.
- Current synthetic training period is ten minutes; loadgen periodic profile is
  one minute. Forecast quality on that different profile is not established.
- Dashboard overview is functional; rich events, inventory and experiment import
  views remain partial and explicitly say so.

## Resumed verification — 2026-12-18

- Rechecked the existing cluster: all original workloads were running; no
  replacement repository or cloud resources were created.
- Four-mode experiment `20261217T065404Z` is completed, not merely planned:
  5040 successful requests, zero failures. Summary and chart are committed under
  `docs/assets/`; raw measurements remain ignored in `results/`.
- Rebuilt all five service images; Python containers use 3.12.16-slim-trixie,
  FastAPI 0.166.0 and Starlette 1.10.0. Reconciled all Helm releases and ran
  `start-local.ps1 -Mode hybrid` successfully with all rollouts and live metric
  checks passing. This also verified reusing the existing cluster.
- Frontend now displays selected model, held-out evaluation and policy explanation
  from the running API. TypeScript and production build pass.
- Repeated Python suite: 37 passed in 18.071 seconds. Frontend measurement tests:
  three passed. Terraform fmt/init/validate passed again for all three roots.
- Live observed-data collection exported 91 actual historical measurements through
  a temporary loopback Prometheus forward, which was closed afterward. The
  interval was historical idle telemetry; no new forecasting-quality claim is
  based on those rows.
- Applied the available Debian security fixes and scanned all five application
  images. Final results: zero critical findings; each Python image has 49 high
  OS package/advisory matches across 13 advisory IDs with no advertised fix;
  frontend has nine high BusyBox matches. The Alpine updates are blocked by
  build-container certificate trust. No TLS bypass or scan suppression was used.
  Security gates remain failed, explicitly; see `docs/assets/security-summary.json`.
- Live forecast-service outage: actual 40 RPS still scaled replicas 1 to 4.
  Missing actual exporter: readings became unknown and KEDA fallback activated,
  scaling two replicas to three. A 100 RPS limit test reached six replicas and
  exposed `capacity_limited=true`, without exceeding the configured limit.
- Monitoring Service isolation caused missing API measurements, but did not
  induce KEDA errors; its full monitoring-outage fallback remains unverified.
- All services were restored. The final patched rollout completed successfully;
  all application Deployments are Ready, offered demand is zero, forecast validity
  is one, and the demo recovered to one replica. The live API reports `available`
  with hybrid mode. Prometheus was not restarted during the failure tests.

Final readiness: **locally demonstration-ready MVP**, with explicit security,
benchmark and advanced-dashboard limitations. This is not a production readiness
or Azure deployment claim.

Read [delivery-report.md](delivery-report.md) for the complete phase matrix,
startup/access commands, implementation boundaries and final readiness scope.
