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
