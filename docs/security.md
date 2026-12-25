# Security boundaries and remaining work

Cloud readiness hardening adds nonempty administrator-group UUID validation,
strict IPv4 runner allowlists (/24 or narrower) and a manual main-only OIDC
plan workflow. It has no apply/destroy commands or artifact upload. Three
offline regression checks cover manual dispatch/environment binding, plan
handling, and private AKS/no admin credentials. These are configuration
regression tests, not evidence that GitHub protection rules exist or Azure RBAC
has been approved. Both remain external prerequisites documented in
[infrastructure.md](infrastructure.md). No cloud operation was performed.

Containers use non-root users. Local services are exposed through loopback
port forwards. The dashboard is read-only and obtains values from the platform
API; unavailable values remain unknown. No arbitrary kubectl administration is
exposed by the dashboard. Kubernetes Secrets are base64 encodings, not encryption.

The Azure path uses managed identity, private AKS, disabled local accounts,
Entra RBAC, restricted state network access and scoped identity permissions.
Terraform state and plans remain sensitive even when no credentials are output.
CI runs validation without Azure credentials; there is no automatic cloud apply.

This is an isolated POC, not a production readiness claim. Remaining requirements
include current dependency/image vulnerability scan review, authenticated ingress,
enterprise identity integration, TLS, disaster recovery, private artifact registry,
managed key policies, threat modelling, signed builds and admission policy.
Browser access should remain local; nginx reverse proxies only the platform API.
No cloud resources should be provisioned until budget and privileges are approved.

## Executed scans and remediation

The initial API image was scanned using Trivy 0.59.1 against its downloaded
vulnerability database on 2026-12-17. The frozen Python 3.12.8 / Debian 12.9
image and its dependencies produced 9 critical, 141 high, 276 medium, 180 low
and 32 unknown package findings. These are package/advisory matches, not a
count of demonstrated exploitable application paths. Raw JSON is retained in
ignored `results/security/api-vulnerabilities-before.json`.

Remediation replaces that base with the official pinned Python
`3.12.16-slim-trixie` image and upgrades FastAPI to 0.166.0 / Starlette to 1.10.0.
All 37 Python tests pass after this dependency update and the collection addition.
Images were rebuilt, deployed and rescanned. Available Debian fixes upgraded
glibc, OpenSSL, zstd and account configuration packages. The final Python images
each have zero critical findings and 49 high package/advisory matches spanning
13 advisory IDs, with no fixed package version advertised by this database.
No high Python-package findings remain. Security gates intentionally fail while
these high findings remain; they are not suppressed or treated as a clean scan.

The frontend runtime was updated from Nginx 1.28.0 / Alpine 3.21 to
Nginx 1.30.9 / Alpine 3.24. Its scan fell from three critical and 74 high findings
to zero critical and nine high BusyBox package/advisory matches. Fixed BusyBox
packages are advertised, but update attempts through both official HTTPS mirrors
failed certificate validation inside the build container. TLS verification was
not disabled. The failed update layer was removed so the documented image build
remains functional. Configure the approved build CA trust and apply those updates
before exposing this service beyond the local POC.

The compact final results are in [security-summary.json](assets/security-summary.json).
Raw per-image JSON remains in ignored `results/security/`. Package security
updates use signed distribution repositories; build digests and scan artifacts
record the resolved images, while OS package revisions may change on later builds.

The frontend audit initially found a critical Vite development-server advisory.
Vite was patched from 6.4.1 to 6.4.6. Host and container production builds pass;
the subsequent npm audit reports zero findings for that dependency graph.

A Trivy Terraform scan completed with these findings left visible:

| Finding | Severity | Decision |
| --- | --- | --- |
| AVD-AZU-0010: trusted Microsoft services storage bypass disabled | High | Intentional default deny; enable only if an approved service requires bypass |
| AVD-AZU-0040: AKS monitoring absent in dev/staging | Medium, two matches | Monitoring remains optional to control sandbox cost; enable for enterprise deployment |

The IaC scanner reported unset deployment variables and skipped one incompatible
AWS policy while scanning this Azure-only code. Thus its result is a bounded
configuration review, not proof of complete security coverage. CI also defines
Checkov checks; Checkov has not been executed locally. No findings are suppressed.

Official version references: [Python image tags](https://hub.docker.com/_/python),
[FastAPI releases](https://pypi.org/project/fastapi/), and
[Starlette 1.10.0](https://pypi.org/project/starlette/1.10.0/).

## Phase 2 rescan (2026-12-22)

Trivy 0.59.1 with a freshly downloaded vulnerability database (`UpdatedAt`
2026-12-22T07:12Z), HIGH and CRITICAL only. Raw JSON: ignored
`results/security/*-20261222.json`.

| Image | Critical | High | Fix available | Notes |
| --- | ---: | ---: | ---: | --- |
| api 0.2.1, forecast 0.2.0, loadgen 0.2.0 | 0 | 53 | 0 | Same Debian trixie base; 16 advisory IDs |
| demo 0.1.0 | 0 | 53 | 0 | Older base layer; left unchanged as the calibration/benchmark target |
| frontend 0.2.0 | 0 | 9 | 9 | BusyBox `r31` |
| **frontend 0.2.1+** | **0** | **0** | — | BusyBox upgraded to `r35` |

**Frontend remediation.** No upstream nginx Alpine image ships the fixed BusyBox yet.
The build network intercepts TLS, so `apk` rejects the Alpine HTTPS mirrors. The
Dockerfile fetches the upgrade over HTTP for that one step. Alpine signs every
package index and `apk` verifies it against the keys bundled in the image
(`--allow-untrusted` is never used, and a test enforces this), so the integrity
guarantee comes from signatures, as with Debian apt. The image keeps its original
HTTPS repository file. The proper fix is to trust the organisation's TLS
inspection CA in the build environment.

**Unfixed Debian advisories (no fixed package published).** CVE-2025-69720 (ncurses),
CVE-2026-119373/119374/119379/119586/154739/154740 (libsqlite3), CVE-2026-146838
(glibc), CVE-2026-16742 (libsystemd/libudev), CVE-2026-54369 (libacl),
CVE-2026-76642/78408/78409/78410 (util-linux), CVE-2026-91094 (dpkg),
CVE-2026-9538 (perl-base). The services do not invoke sqlite, ncurses, util-linux,
perl or dpkg at runtime.

Compensating controls already in place (verified in manifests and tests): non-root
UID, `readOnlyRootFilesystem`, all capabilities dropped, no privilege escalation,
`RuntimeDefault` seccomp, restricted Pod Security admission on the namespace,
ClusterIP-only services reached through loopback port-forwards, and no service
account token except the platform API's short-lived projected, get/list-only
observer token. Recommended next step: move Python services to a minimal or
distroless runtime base, which removes most of these packages entirely, and
re-run the benchmark because that changes the measured image.

**Scanner integrity incident.** An interrupted database download left a 16 KB
`trivy.db`. Scans against it returned **zero findings** for images that have known
vulnerabilities. The false clean result was caught because the frontend's BusyBox
version had not changed. Treat a sudden drop to zero as suspect. Check the DB size
and `metadata.json` before accepting results; CI should fail if the DB is missing
or implausibly small.

## Checkov Terraform scan (first local run, 2026-12-22)

`bridgecrew/checkov:3.2.382`, same image and arguments as the CI workflow.
Initial result: 24 passed, 17 failed. Four zero-cost fixes were applied: AKS
`automatic_upgrade_channel = "patch"` and `node_os_upgrade_channel = "NodeImage"`,
the Azure Policy add-on, `max_pods = 50`, and an NSG (Azure default rules only) on
the AKS subnet, ordered before cluster creation. Result: **32 passed, 13 failed**.
Terraform validates in all three roots. Nothing has been applied to Azure.

Remaining findings are recorded decisions, not suppressions:

| Check | Decision |
| --- | --- |
| CKV_AZURE_170 paid AKS SKU | Free tier for the sandbox; use Standard (SLA) for enterprise |
| CKV_AZURE_232 system-only system pool | Needs a second (user) node pool: cost; required before shared use |
| CKV_AZURE_117 disk encryption set, CKV2_AZURE_1 storage CMK | Require Key Vault and key-management ownership; platform-managed keys in sandbox |
| CKV_AZURE_227 host encryption | Requires the `EncryptionAtHost` subscription feature; enable once registered |
| CKV_AZURE_226 ephemeral OS disks | Depends on VM size cache; validate with the chosen SKU before enabling |
| CKV_AZURE_172 Secrets Store CSI rotation | Not applicable: the CSI driver is not enabled; workload identity is used |
| CKV2_AZURE_33 state private endpoint, CKV_AZURE_59 public access | State account denies by default with a /24-or-narrower runner IP allowlist. A private endpoint needs a self-hosted runner inside the VNet: recommended for enterprise |
| CKV_AZURE_36 trusted Microsoft services bypass | Intentionally disabled (default deny) |
| CKV_AZURE_206 replication | Default redundancy; choose ZRS/GRS per data-protection requirement |
| CKV2_AZURE_21 / CKV_AZURE_33 storage logging | Diagnostic logging adds cost; enable with a Log Analytics destination for enterprise. Queue logging is not applicable (no queues) |

## CI container gate semantics

`containers.yml` previously failed on every HIGH/CRITICAL match, including Debian
advisories without a published fix, so it could never pass. It now (1) reports all
HIGH/CRITICAL findings without blocking and (2) **blocks on findings with a
published fix** (`--ignore-unfixed --exit-code 1`). Verified locally: all five
current images pass the blocking step, and the old frontend 0.2.0 fails it (9
fixable BusyBox findings). Unfixed advisories remain listed above for review.

## Namespace ingress NetworkPolicies (applied 2026-12-25)

`kubernetes/security/network-policies.yaml` sets default-deny ingress for the
`infrapilot` namespace and allows only the observed data paths:

| Destination | Allowed sources |
| --- | --- |
| demo-app :8000 | loadgen, Prometheus |
| loadgen :8000 | Prometheus |
| forecast-service :8000 | Prometheus, platform-api |
| platform-api :8000 | frontend |
| prometheus-server :9090 | forecast-service, platform-api, Grafana, `keda` namespace |
| kube-state-metrics :8080 | Prometheus |
| loadgen, forecast-service, platform-api :8000 and Prometheus :9090 | kind node network `172.18.0.0/16` (API-server service proxy; labelled `local-kind`; **replace on AKS**) |

Egress is not restricted (DNS, Kubernetes API and kubelet metrics are needed).
`kubectl port-forward` traffic enters the pod's own network namespace and is not
subject to NetworkPolicy, so local browser access is unaffected. `start-local.ps1`
applies the policies and runs `scripts/verification/verify_network_policies.py`.

**Verification method.** The verifier execs real connection attempts inside the
source pods: five paths must be open, five must be blocked, and three API-server
proxy paths must work. *Before* the policies were applied, all five deny checks
reported OPEN, which shows the test can tell the two states apart. *After* applying them:
13/13 passed, all Prometheus targets stayed up, both KEDA external metrics
resolved, and the dashboard and Grafana responded.

**Defect found by enforcement.** The benchmark tooling started load by calling
`http://loadgen:8000` from inside the loadgen pod, a hairpin through its own
Service, which the policies correctly deny. Control calls now exec in the target
pod and use loopback (`127.0.0.1`), with a regression test.

**Cost.** An A/B run (fixed 3 replicas, 2 min periodic load to 40 RPS) succeeded
on 2584/2584 requests both with and without the policies (p95 707 ms vs 783 ms, within
run-to-run noise). No measurable overhead at this rate.

**Local enforcement limitation (kindnet).** kindnet `v20250512` enforces policy in
userspace via an nfqueue with `flags bypass`. Shortly after the first apply,
kindnet logged `netlink receive: recvmsg: no buffer space available`. For a few
minutes, *allowed* frontend→API connections timed out; then *all* denied paths
became OPEN (fail-open). Restarting the kindnet DaemonSet restored correct
enforcement, which then held under load and through the final benchmark (see
re-verification below). Consequences: kind demonstrates policy *intent* and lets
the allow-list be tested, but it is not an enforcement guarantee. Production
must use an enforcing CNI with fail-closed behaviour (Azure CNI with Cilium or
Azure Network Policy Manager on AKS) and alert on policy-agent health.

**Re-verification after the final benchmark (2026-12-25 07:11 UTC).** 13/13 checks
passed, and kindnet logged no errors during the 90-minute benchmark. Both KEDA
scalers reported `Happy` with 0 failures.

## Final release scan (2026-12-25), based on the older verified database

**Database:** Trivy 0.59.1, vulnerability DB schema v2, `UpdatedAt`
**2026-12-22T07:12:42Z** (downloaded 2026-12-22T08:51Z, 1.96 GB, SHA-identical to the
copy verified on 2026-12-22). Two attempts to download a newer DB on 2026-12-25
failed on the network: `unexpected EOF`, then `context deadline exceeded`.
**These results do not include advisories published after 2026-12-22 07:12 UTC.**
The failed download also removed the cache's `metadata.json`; it was restored from
the verified copy before scanning. Rescan with a current DB before any release
beyond this POC.

| Image (deployed) | OS | Critical | High | With published fix |
| --- | --- | ---: | ---: | ---: |
| demo 0.1.0 | Debian 13.8 | 0 | 53 | 0 |
| forecast 0.3.0 | Debian 13.8 | 0 | 53 | 0 |
| api 0.2.2 | Debian 13.8 | 0 | 53 | 0 |
| loadgen 0.2.0 | Debian 13.8 | 0 | 53 | 0 |
| frontend 0.2.2 | Alpine 3.24.4 | 0 | 0 | 0 |

The 53 HIGH matches per Python image are the same 16 unfixed Debian advisory IDs
listed above. `npm audit` reported 0 vulnerabilities for the full frontend
dependency graph. The CI blocking gate, which fails on fixable findings, passes for all
deployed images. **This is not a clean security assessment:** 212 HIGH package matches
remain across four images, Checkov reports 13 recorded exceptions, and no
penetration test, threat model or dynamic testing has been performed.

`api` was rebuilt as 0.2.2 on 2026-12-25 with no code change. The 0.2.1 image had
been built before the capacity recalibration and embedded the superseded
8 RPS/pod policy, which the dashboard displayed. `verify-platform.ps1` now fails
if the running API's capacity differs from `config/scaling-policy.json`.

## Production security requirements (not met by this POC)

- Enforcing, fail-closed CNI policy engine (e.g. Azure CNI powered by Cilium) with
  egress policies and policy-agent health alerting. Replace the `local-kind`
  node-proxy policies.
- Authenticated ingress with TLS and Entra ID; no port-forward access.
- Minimal or distroless Python base images to remove the unfixed Debian packages,
  followed by a re-calibration because the measured image changes.
- Private registry, image signing and verification at admission (e.g. Ratify or
  Azure Policy), and SBOM publication.
- Trust the organisation's TLS-inspection CA in the build environment, so the
  frontend's HTTP-with-signature `apk` workaround can be removed.
- Resolve or formally accept the 13 Checkov exceptions (CMK and disk encryption
  sets, host encryption, private endpoint for state, Standard SKU, user node pool,
  storage logging and replication).
- Scheduled rescans with a current DB; CI must fail when the DB is stale or invalid.
- Threat model, secrets management through Key Vault and workload identity,
  audit logging to Log Analytics, backup and restore, and a security review.
