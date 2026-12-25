# Phase 2 implementation evidence

## Initial independent inspection — 2026-12-21

- Repository root `D:/projects/poc`; clean `main` at `4b144d9`; six existing commits.
- No reference snapshot files are tracked. Tracked runtime code, Dockerfiles,
  workflows and scripts contain no tutorial or upstream-source path dependency.
  KEDA is installed through its supported Helm chart, independently of `keda/`.
- All platform Deployments were Ready except the forecast service, which was
  alive but reported insufficient seasonal history. No restart was performed.
- Reference relocation dry run records per-file SHA256, length and relative name;
  execution requires filesystem approval for the explicitly requested external
  destination. Licenses and attribution remain within their complete snapshots.

Implementation and executed validation will be recorded here as work proceeds.

## Reference cleanup verified

All 874 snapshot files were moved to `D:\reference-projects\InfraPilot\` after
filesystem approval. Per-file SHA256, byte lengths and relative names matched
after the move. Nothing was permanently deleted and no destination was overwritten.
The destination is outside the project and parent Git repository. Full evidence:
ignored `results/reference-relocation.json`.

A Git archive of baseline commit `4b144d9` was extracted without local snapshots,
environments, tools or results. Its original 37 tests passed in 16.630 seconds.
Its workload image built and ran successfully in a separate, network-isolated
container; `/health` returned status ok. That temporary container was removed;
the running platform was not replaced by the proof build.

## Capacity calibration

Six 30-second stages tested 10/25/40/60/80/100 scheduled RPS against one ready pod,
with no autoscaler and fixed profile: 500ms processing delay and 100000 CPU
iterations. The 10-RPS stage emitted all 300 requests with zero errors and measured
p95 550.643ms. At 25 RPS, p95 was 1745.707ms and errors 1.067%; higher stages also
failed. Generator underachievement at high stages was recorded, not hidden.

The capacity configuration now uses 8 RPS/pod: the highest passing sampled rate
minus 20% headroom. This coarse, single-run calibration is conservative and
specific to the captured image, resource limits, laptop and workload profile.
It is not a global throughput maximum. Raw evidence:
`results/calibration-20261221T024835Z/`, including the captured Deployment template.

## Continuation — 2026-12-22

Independent re-verification before changes: the running 0.2.0 images matched the
working-tree source by SHA-256 of every service module. 68 Python tests, 6 frontend
tests, the frontend build, three Terraform validations and the three cloud-safety
contract checks passed. The uncommitted Phase 2 work was committed in five
reviewed groups on branch `phase2-hardening` (history not rewritten).

| Area | Evidence | Outcome |
| --- | --- | --- |
| Earlier benchmark `phase2-20261221T030042Z` | 8 trials summarised; see `phase2-benchmarks.md` | Hybrid ≡ reactive; root cause: synthetic model out of range |
| Failure scenarios | 6 cases + 2 reruns; `phase2-failures.md` | Liveness restarts under load found and fixed (0 restarts after) |
| KEDA fallback | Monitoring-outage run | `currentReplicasIfHigher`; delayed engagement documented |
| Capacity | `calibration-20261222T091757Z`, 8 rates × 2 runs | 22 RPS pass, 25 fail → **17 RPS/pod** (was 8) |
| Forecast model | 30 min observed telemetry; chronological comparison | RF selected on validation; deployed without override (forecast 0.3.0) |
| API | Overview health | Rejected forecast no longer reported as `degraded` |
| Dashboard | Live data review | Misleading "selected model" label fixed; decision explanations, loading state, shortfall alert |
| Containers | Trivy with verified fresh DB | Frontend 9 HIGH → 0; Python images 53 HIGH, none fixable; CI gate now blocks on fixable findings |
| IaC | First local Checkov run | 24/17 → 32/13 after zero-cost fixes; remainder documented |
| Scanner integrity | Truncated DB produced false zero findings | Scan script now verifies DB before scanning |
| CI workflows locally | kubeconform, helm lint ×3, npm audit, Checkov, Trivy gate, Python/frontend suites | All pass except intended Checkov decisions |

Superseded: the 8 RPS/pod calibration and the synthetic-trained forecaster. Their
raw evidence is kept; results obtained with them are not comparable with later runs.

### Benchmark interrupted by laptop standby (recorded, not hidden)

Run `phase2-20261222T100204Z` completed `reactive-r1`, `hybrid-r1` and `cpu-r1`.
Windows then entered Modern Standby on idle timeout (Kernel-Power 506 at
10:33:44 UTC, exit 507 at 11:15:17 UTC). The cluster froze during `fixed-r1`'s
warmup; the runner timed out and failed safe (load stopped, forecast-history
boundary restored, cluster healthy afterwards). `cpu-r1` overlapped standby entry
but its generator shows no freeze (max scheduling lag 0.057 s, 0 late). For uniform
conditions the full comparison was **rerun** as `phase2-20261222T111749Z` under a
process-scoped keep-awake request. The partial run is retained as a pilot and is
not mixed into the reported means. Earlier standby periods (30 s at 09:30 and 25 s
at 09:42 UTC) overlapped telemetry collection. The collection's generator max lag
was 0.93 s and the exported Prometheus grid was contiguous, so that data was not
affected. `run-experiment.ps1` now holds the same keep-awake request.

### Second interrupted run and final benchmark (2026-12-22 to 2026-12-25)

Run `phase2-20261222T111749Z` completed `reactive-r1`; during `hybrid-r1` warmup the
lid was closed (Kernel-Power 506, reason *Lid*, 17:00:41 local). Windows then forced
standby (*Austerity Battery Drain Budget Exceeded*) until 18:50. The runner timed out
and failed safe. The process keep-awake request cannot override lid or battery
policy, so long runs now require AC power and an open lid.

Final run `phase2-20261225T054001Z` (05:40–07:10 UTC, on AC, NetworkPolicies
enforced): **8/8 trials completed and comparison-eligible**, with no standby or
clock-change events. Results and analysis are in `phase2-benchmarks.md`.

## Final validation (2026-12-25)

| Area | Evidence | Outcome |
| --- | --- | --- |
| Benchmark | `phase2-20261225T054001Z`, 8 valid trials | Hybrid ≈ reactive (no measurable benefit); CPU HPA best latency at 2.6× pod-hours; fixed cheapest |
| Forecast | Offline replay of admission on recorded series | Rejections explained (`excessive_uplift` on ramps; `abrupt_demand_recovery` in decline) |
| NetworkPolicies | `verify_network_policies.py` | Deny checks OPEN without policies; 13/13 after apply, after benchmark and after startup |
| NetworkPolicy cost | A/B, 3 fixed pods, 2 min to 40 RPS | 2584/2584 succeeded both ways; no measurable overhead |
| kindnet | Logs and behaviour | Failed open once after netlink overflow; restart fixed; documented limitation |
| Benchmark tooling | Enforcement test | Service-hairpin control path blocked; changed to pod loopback (+ test) |
| Dashboard | Chrome headless via playwright-core, 6 pages, live load | All API calls 200; 0 console errors; capacity text fixed (see next row) |
| API image | Browser check | `api` 0.2.1 embedded the superseded 8 RPS/pod; rebuilt as 0.2.2; `verify-platform` now checks it |
| Experiments view | `publish-reports.ps1` | Final summary published next to the Dec 17 baseline |
| Security scans | Trivy 0.59.1, DB 2026-12-22T07:12Z (newer DB download failed twice) | 0 critical; 53 HIGH unfixed per Python image; frontend 0; npm audit 0 |
| IaC and manifests | Terraform ×3, kubeconform, helm lint ×3, Checkov, CI contract | Pass; Checkov 32/13 (documented) |
| Tests | Python / frontend | 83 / 10 passed; frontend build OK |
| Startup | `start-local.ps1 -Mode hybrid -SkipBuild` | Exit 0; cluster left in hybrid 1..6 |
