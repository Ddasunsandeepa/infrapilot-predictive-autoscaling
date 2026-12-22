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
