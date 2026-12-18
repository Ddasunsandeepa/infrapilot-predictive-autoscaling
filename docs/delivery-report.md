# InfraPilot AI delivery report

## Delivered system

InfraPilot combines an instrumented workload, independent offered-demand exporter,
Prometheus/Grafana observability, a genuine forecasting pipeline and service,
KEDA-managed hybrid scaling, and a read-only React dashboard. A local single-node
kind cluster hosts the working system. Separate Azure Terraform roots validate
successfully; no Azure resources have been provisioned.

The working architecture is documented in [architecture.md](architecture.md).
Actual runtime and validation evidence is in
[implementation-status.md](implementation-status.md). Source snapshots remain
local ignored references. The parent Git repository was not altered.

## Phase status

| Directive phase | Status | Evidence / scope |
| --- | --- | --- |
| 1. Local foundation | Completed | Named kind cluster, pinned workspace tools, explicit context checks |
| 2. Instrumented application | Completed | Bounded HTTP workload, metrics, hardened running container |
| 3. Observability | Completed for MVP | Live queries, six provisioned dashboards, Metrics Server |
| 4. Synthetic load | Completed with documented stack adaptation | Seeded bounded Python HTTP driver exports independent offered demand; Locust/k6 not used |
| 5. Reactive scaling | Completed for smoke scope | Fixed, CPU HPA and reactive KEDA exercised separately |
| 6. Forecast pipeline | Completed for MVP | Trained RF, baseline selection, purged chronological evaluation; real telemetry collector |
| 7. Forecast service | Completed | Live timestamped inference, metrics, freshness and failure tests |
| 8. Hybrid scaling | Completed for basic integration; extended tests partial | Both triggers, exporter fallback and six-replica cap verified; full monitoring outage and unschedulable-pod trials remain |
| 9. API and frontend | Completed for basic dashboard; rich views partial | Live overview/history/model metadata and policy explanation; no full inventory/event/experiment-import UI |
| 10. Explainability | Completed for basic policy explanation | Demand/capacity calculation and RF importance metadata; SHAP deferred |
| 11. Azure Terraform | Completed for configuration scope | Bootstrap/dev/staging fmt/init/validate; paid deployment separately authorized |
| 12. CI/CD | Partially completed | Six local validation/security workflows; no remote CI execution or Azure apply workflow claimed |
| 13. Security | Partially completed | Container hardening and scans; vendor OS findings remain tracked |
| 14. Evaluation | Completed for smaller verified smoke scope | Four sequential modes, 5040 requests; rigorous repeated trials remain |
| 15. Airflow/HPC extensibility | Completed as design | Separate documented extension contracts, no Airflow/GPU deployment |
| 16. Automation | Completed for MVP | Setup, deployment, mode switching, verification, experiment and confirmed cleanup scripts |
| 17. Documentation | Completed for MVP | Architecture, evidence, ML, infrastructure, security, runbooks and demonstration |

The custom load driver was chosen to expose offered demand independently of
completed throughput, keep scenarios bounded to the local demo target and run
the workload plus exporter in one lightweight service. Its scheduling is not a
precision load-testing instrument; this deviation is explicit rather than
presented as a Locust or k6 implementation.

## Measured experiment

The completed comparison used the same 60-second synthetic recovery profile,
40-RPS peak, seed 42, 100ms delay and 10000 CPU iterations. Each mode processed
1260 requests with no failures. The original application images were used for
all four modes; subsequent security patches are not covered by those timings.

| Mode | P95 latency, ms | Sampled pod-hours |
| --- | ---: | ---: |
| Fixed | 109.687 | 0.07278 |
| CPU HPA | 108.972 | 0.06792 |
| Reactive KEDA | 114.738 | 0.12611 |
| Hybrid KEDA | 111.205 | 0.12667 |

Hybrid genuinely responded to both metrics. An inaccurate forecast held four
replicas after actual demand reached zero. No predictive performance, cost or
enterprise generalization benefit was demonstrated. These single sequential
runs share forecast history, use an uncalibrated capacity threshold and lack
confidence intervals. Read [the full comparison and chart](experiments.md).

## Changed components

- `infrapilot/`: workload, load generator, operational API, metadata proxy,
  forecasting/training/collection, experiment runner and original policy.
- `services/` and `frontend/`: container builds and a read-only React dashboard.
- `kubernetes/`, `helm/`, `monitoring/`: secure workloads, local cluster,
  observability and mutually exclusive scaling modes.
- `infrastructure/terraform/`: bootstrap, reusable modules, dev/staging and locks.
- `scripts/`: setup, deployment, verification, security, experiments and cleanup.
- `tests/`, `.github/workflows/`, dependency locks and `docs/`: verification,
  reproducible validation definitions, evidence, guidance and runbooks.

## Startup and access

From `D:\projects\poc` in PowerShell with Docker running:

```powershell
.\scripts\setup\verify-environment.ps1 -RequirePlatform
.\scripts\deployment\start-local.ps1 -Mode hybrid
.\scripts\verification\verify-platform.ps1
.\scripts\deployment\start-demo.ps1
```

If the existing images are already current, `start-local.ps1 -SkipBuild` avoids
rebuilding them. The final script prints loopback port-forward commands. Run each
needed forward in its own terminal:

```powershell
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/frontend 5173:8080
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/platform-api 8000:8000
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/prometheus-server 9090:80
.\.tools\kubectl.exe --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/grafana 3000:80
```

The corresponding local addresses are frontend `http://127.0.0.1:5173`, API
`http://127.0.0.1:8000/docs`, Prometheus `http://127.0.0.1:9090` and Grafana
`http://127.0.0.1:3000`. These listeners exist only while the forwards run.
The service endpoints themselves were checked through the Kubernetes service
proxy. Grafana's generated password retrieval command is in `start-demo.ps1`;
no password is embedded in this report.

Follow the [demonstration guide](demonstration.md). Use the
[runbooks](runbooks/operations.md) for failures. Cleanup requires the explicit
`-ConfirmDelete` switch plus typing the cluster name, and deletes only InfraPilot.

## Remaining boundaries

Unfixed vendor OS advisories, authenticated production ingress, enterprise RBAC,
network-policy enforcement, private registry/signing, disaster recovery and
full production security review remain. CI definitions have not run on a remote
repository. Paid Azure deployment requires approved subscription, credentials,
region/quota and budget. Repeated calibrated experiments, representative model
training and rich dashboard inventory/events/experiment history are future work.

This is a local MVP demonstration, not a production-ready or cloud-deployed
platform. The final verification record in `implementation-status.md` identifies
executed checks and any outstanding findings explicitly.

Final assessment: **locally demonstration-ready POC (MVP)**. All application
Deployments were verified Ready after patching and failure recovery. The Python
suite passed 37 tests; frontend tests passed three; all three Terraform roots
validated. All five application images have zero critical scan findings, while
remaining high OS findings keep the security gate failed. Detailed counts and
remediation boundaries are in [security.md](security.md).
