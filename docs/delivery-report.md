# InfraPilot AI: Phase 2 release-readiness report

Date: 2026-12-25 · Branch: `phase2-hardening` (not merged, not pushed) · Scope:
local kind cluster on one Windows laptop. No Azure resources were provisioned.

## Assessment

**InfraPilot qualifies as a validated local POC release candidate.** It does not
qualify as production-ready, cloud-validated or evidence of predictive benefit.

- Every component in the directive runs locally, and each claim below is backed by
  an executed check whose raw evidence is in `results/` (ignored) or `docs/assets/`
  (tracked).
- The controlled benchmark is complete and valid (8/8 trials), and it is reported
  with its negative result: **hybrid predictive scaling did not measurably beat
  reactive KEDA** on the tested profile.
- Startup is reproducible from the documented scripts and was re-verified on
  2026-12-25, followed by a real-browser check of all six dashboard pages
  against live data.
- Known limitations are documented, not hidden: an old vulnerability DB, unfixed
  OS advisories, Checkov exceptions, kindnet fail-open behaviour, two repetitions
  only, and one laptop.

## What is delivered (and verified)

| Capability | Verified by |
| --- | --- |
| Instrumented workload, seeded open-loop load generator exporting offered RPS | Benchmark records: 0 late requests, emission ratio 1.00, lag ≤ 160 ms |
| Prometheus, Grafana, kube-state-metrics, Metrics Server | All scrape targets `up`; Grafana `/api/health` 200 |
| Forecast service (RF on observed telemetry, 30 s horizon) with admission guards | Live forecasts; offline replay of `admit()` reproduces recorded rejections |
| KEDA hybrid scaling: max(actual, forecast) ÷ 17 RPS/pod, 1..6 | ScaledObject `Happy`; scaling 1 → 3 → 1 observed in benchmark and demo |
| Four scaling modes (fixed, CPU HPA, reactive, hybrid) | `set-scaling-mode.ps1`; 8-trial benchmark |
| Measured capacity: 17 RPS/pod | `calibration-20261222T091757Z`, 8 rates × 2 repeats, monotonic |
| Read-only platform API and React dashboard (6 views) | Headless Chrome: all API calls 200, no console errors, live values |
| Failure behaviour (6 injected faults) | `docs/phase2-failures.md` |
| Default-deny ingress NetworkPolicies | 13/13 checks before and after benchmark; deny checks shown OPEN without policies |
| Azure Terraform (bootstrap, dev, staging), CI workflows | fmt/validate pass; Checkov 32 passed / 13 documented exceptions; CI defined, **not run remotely** |

## Final benchmark (`phase2-20261225T054001Z`)

Seeded periodic load (4–40 RPS, 300 s cycle) for 300 s plus 60 s recovery; two
repetitions per mode; shuffled order; an isolated forecast history per trial;
the pod template is identical to calibration. Full protocol, validity checks and
analysis: [phase2-benchmarks.md](phase2-benchmarks.md).

| Mode | Failures / 12,908 | p95 ms (mean, range) | Pod-hours | Ready capacity < demand | Forecast MAE RPS |
| --- | ---: | --- | ---: | ---: | ---: |
| Fixed 2 | 0 | 596 (574–618) | 0.200 | 75 s | 3.03 |
| CPU HPA | 0 | 546 (545–546) | 0.532 | 0 s | 3.41 |
| Reactive KEDA | 32 | 611 (568–653) | 0.206 | 30 s | 3.42 |
| Hybrid KEDA | 0 | 685 (590–781) | 0.202 | 28 s | 2.95 |

Findings:

- **Hybrid ≈ reactive.** Hybrid's shortage was 2 s shorter and its pod-hours 1.9 %
  lower, both within noise. Its p95 was worse, and one hybrid trial exceeded the
  750 ms SLO.
- **Causes were measured, not assumed.** The HPA's 10 % tolerance absorbs a 3–8 RPS
  forecast lead. On steep ramps from low demand, the `excessive_uplift` guard
  rejects the forecast. A 30 s horizon gives little lead in practice.
- **CPU HPA traded 2.6× the pod-hours for the best latency and zero shortage.**
- **Fixed 2 pods was cheapest** and served every request at 20 RPS/pod, inside the
  calibrated pass rate.

Interrupted runs (`100204Z`, `111749Z`, both stopped by laptop standby) and the
superseded 8 RPS/pod run (`030042Z`) are kept as pilot evidence and excluded
from the comparison.

## Validation executed on 2026-12-25

| Check | Result |
| --- | --- |
| Python unit and integration tests | 83 passed (`python -m unittest discover -s tests`) |
| Frontend tests / production build | 10 passed / build OK |
| CI security contract (`ci-security-contract.py`) | OK |
| Terraform fmt + init + validate (3 roots) | Pass |
| kubeconform (strict) | 26 valid, 0 invalid, 3 skipped (KEDA CRDs without schema) |
| Helm lint (prometheus, grafana, keda with project values) | 3/3 pass |
| Checkov 3.2.382 | 32 passed, 13 failed (documented decisions) |
| Trivy 0.59.1 (DB 2026-12-22T07:12Z, **older verified DB**) | 0 critical everywhere; 53 HIGH, none fixable, per Python image; frontend 0 |
| npm audit | 0 vulnerabilities |
| NetworkPolicy verification | 13/13 after apply, after benchmark and after startup |
| `start-local.ps1 -Mode hybrid -SkipBuild` + `verify-platform.ps1` | Exit 0: Helm upgrades, manifests, RBAC and policies applied; hybrid selected; capacity check passed; policies 13/13. Health briefly `degraded` while the ScaledObject was recreated, then `available` |
| Real browser (Chrome headless): 6 pages | All live; 0 console errors; 0 failed API calls |

## Defects found and fixed in this final pass

- The `api` 0.2.1 image embedded the superseded 8 RPS/pod policy, so the dashboard
  recommended 5 replicas where 3 was correct. It was rebuilt as `api` 0.2.2 with no
  code change. `verify-platform.ps1` now fails on any mismatch with the policy.
- The NetworkPolicies broke the benchmark's load-control path, which was a
  Service hairpin into its own pod. Control calls now use pod loopback, with a test.
- kindnet failed open once after a netlink buffer overflow. A DaemonSet restart
  restored enforcement. This is documented as a local-environment limitation.

## Startup and access

```powershell
cd D:\projects\poc
.\scripts\setup\verify-environment.ps1 -RequirePlatform
.\scripts\deployment\start-local.ps1 -Mode hybrid            # add -SkipBuild if images exist
.\scripts\verification\verify-platform.ps1
.\.venv\Scripts\python.exe scripts\verification\verify_network_policies.py
.\scripts\deployment\start-demo.ps1
```

`start-local.ps1` builds or loads images, installs the Helm charts, applies the
manifests, RBAC and NetworkPolicies, selects the mode, and runs both
verifications. Then run each loopback forward in its own terminal:

```powershell
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/frontend 5173:8080
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/platform-api 8000:8000
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/prometheus-server 9090:80
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/grafana 3000:80
```

Dashboard `http://127.0.0.1:5173`, API `http://127.0.0.1:8000/docs`, Prometheus
`http://127.0.0.1:9090`, Grafana `http://127.0.0.1:3000` (the password retrieval
command is printed by `start-demo.ps1`). Keep the laptop on AC power with the
lid open during long runs.

The 8-minute demonstration script is in [demonstration.md](demonstration.md).

## Remaining requirements before enterprise deployment

- **Evidence:** more repetitions and workload shapes, a horizon matched to pod
  start-up, tuned admission limits, and testing on AKS nodes instead of one laptop.
- **Security:** rescan with a current DB, use distroless or minimal Python bases
  (then recalibrate), an enforcing fail-closed CNI with egress policy,
  authenticated TLS ingress, image signing and admission control, Key Vault and
  workload identity, the 13 Checkov exceptions resolved or accepted, and a threat
  model. See [security.md](security.md).
- **Platform:** persistent Prometheus storage, HA components, user node pool,
  Standard SKU; AKS-specific replacements in [infrastructure.md](infrastructure.md).
- **Delivery:** CI has never run on a remote repository. Azure deployment needs an
  approved subscription, credentials, budget and RBAC. Nothing was applied to Azure.
