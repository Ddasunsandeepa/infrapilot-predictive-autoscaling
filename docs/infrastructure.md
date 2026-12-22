# Azure infrastructure

## Manual OIDC planning gate

`.github/workflows/azure-plan.yml` is a plan-only template, never executed in
this workspace. It cannot apply or destroy infrastructure. It runs only through
manual dispatch from main and uses Terraform's native GitHub OIDC integration.
Configure federation subject `repo:OWNER/REPO:environment:azure-dev` (or
`azure-staging`), audience `api://AzureADTokenExchange`, and the environment
secrets/variables named in that workflow. No persistent password is required.

**Before enabling it**, an administrator must create both GitHub environments,
require independent reviewers, prevent self-review/bypass, and restrict deployments
to protected main. Referencing an environment in YAML does not configure those
rules. Verify your GitHub plan supports required reviewers in your repository's
visibility; otherwise keep the workflow disabled. Use only an isolated approved
self-hosted runner labelled `infrapilot-azure` with state-network access; never
attach that privileged runner to untrusted PR workflows.

The planning identity needs read-only cloud discovery plus narrowly scoped state
blob access. Azure role-assignment creation and applies use a separate authorized
operator. Plans and full logs can contain sensitive data: this template writes
them with owner-only permissions to runner temporary storage, prints only the
plan hash, and removes them even on failure. It deliberately does not upload
GitHub artifacts. Failed plan diagnostics require an approved private logging
channel; the template does not expose their contents in public logs.

An actual deployment remains a separate manual change process: generate a saved
plan at the approved commit, review `terraform show` in an access-controlled
session, record its SHA-256 and approved commit, and apply those exact bytes with
the separate deployment identity after approval. Any future automated apply must
retrieve an immutable plan from approved private storage, verify approved commit
and hash, and enter a second protected deployment environment. Replanning after
approval is not equivalent to applying the reviewed saved plan.

Official references: [Azure OIDC federation](https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure-openid-connect)
and [GitHub environment protection](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

The independent Terraform implementation creates a resource group, VNet, AKS
subnet, user-assigned cluster identity with subnet-scoped Network Contributor,
private AKS with Entra authentication and local accounts disabled, and optional
Log Analytics. No cloud apply has been authorized or performed.

`modules/platform` composes networking, identity, monitoring and AKS modules.
`environments/dev` and `environments/staging` have separate backend keys; use
separate state accounts and approved identities if stronger isolation is needed.
Their identical VNet ranges assume independent networks, not peered environments.
`bootstrap` creates restricted state storage with encryption provided by Azure,
versioning, soft delete, shared keys disabled and accidental deletion protection.
Grant the operator Storage Blob Data Contributor at the state container scope.
Bootstrap's initial local state is sensitive; retain securely and migrate it to
approved remote storage after bootstrap. Do not commit state or backend secrets.

Terraform 1.11.4 and AzureRM 4.27.0 are explicit compatibility baselines rather
than claims of newest releases. AKS resource fields were checked against
[the versioned provider documentation](https://github.com/hashicorp/terraform-provider-azurerm/blob/v4.27.0/website/docs/r/kubernetes_cluster.html.markdown).
Review provider upgrades and security findings before an approved Azure apply.
Supply an explicit Kubernetes version supported in your region at deployment
time; no old tutorial Kubernetes version is silently deployed.

```powershell
terraform fmt -recursive infrastructure/terraform
terraform -chdir=infrastructure/terraform/environments/dev init -backend=false
terraform -chdir=infrastructure/terraform/environments/dev validate
```

After separate authorization, verified budget, regional quota and credentials:

```powershell
Copy-Item infrastructure/terraform/environments/dev/terraform.tfvars.example infrastructure/terraform/environments/dev/terraform.tfvars
# Fill actual approved identifiers, version and region in that ignored file.
terraform -chdir=infrastructure/terraform/environments/dev init -reconfigure -backend-config=backend.hcl.example
terraform -chdir=infrastructure/terraform/environments/dev plan -out=reviewed.tfplan
terraform -chdir=infrastructure/terraform/environments/dev apply reviewed.tfplan
# Separately review cleanup, then apply the exact destruction plan:
terraform -chdir=infrastructure/terraform/environments/dev plan -destroy -out=destroy.tfplan
terraform -chdir=infrastructure/terraform/environments/dev apply destroy.tfplan
```

Edit the backend example or use a private backend file before initialization.
Never upload saved plans to public artifacts. Use Azure CLI locally and OIDC
federation for CI, with environment-scoped identities and reviewed RBAC grants.
Assign permission to create role assignments only within the approved resource
group; this configuration does not grant CI subscription-wide Contributor.
Private AKS requires a runner with VNet connectivity and DNS access for kubectl.
Helm installation is deliberately separate from resource provisioning.

Cost categories include node VMs/disks, outbound networking/load balancer,
storage operations, private endpoint/DNS where added, and optional log ingestion.
No currency estimate or cloud deployment success is implied by validation.
The current POC uses a configurable fixed system node count; additional pools,
node autoscaling, production network policy and upgrade operations are future
hardening work.

## Platform changes required before running on AKS

Validated Terraform alone does not make the local platform cloud-ready. These local
shortcuts must be replaced; none has been exercised on Azure.

| Local today | Required on AKS |
| --- | --- |
| Images built locally and `kind load`ed | Push to a private registry (e.g. ACR), pull by digest; sign and scan in CI |
| `metrics-server --kubelet-insecure-tls` | Remove the flag; AKS ships metrics-server with verified kubelet TLS |
| Prometheus without persistence, 6 h retention | Persistent volume or Azure Managed Prometheus; the forecaster needs continuous history and loses it on restart |
| `allow-node-proxy*` NetworkPolicies for the kind node CIDR | Delete; operate through private cluster access instead of service proxying. Keep the rest of `kubernetes/security/network-policies.yaml` (Azure network policy is enabled in the module) |
| Capacity 17 RPS/pod measured on a laptop pod with 500m CPU | **Recalibrate on the target node SKU** with `calibrate_capacity.py`; KEDA thresholds come from `config/scaling-policy.json` |
| Forecast model trained on locally collected synthetic-periodic telemetry | Collect representative production-like demand; retrain and re-evaluate chronologically before enabling the forecast trigger |
| Loopback port-forwards for UI/API/Grafana | Authenticated ingress with TLS and Entra ID, or keep private access only |
| Grafana admin password in a Kubernetes Secret | Entra ID SSO; Secrets backed by Key Vault (CSI) if still needed |
| Single system node pool, fixed node count | User node pool for workloads; cluster autoscaler so pod scale-out can obtain nodes (KEDA scales pods, not nodes) |
| Load generator with start/stop controls (`INFRAPILOT_LOCAL_DEMO=true`) | Do not deploy, or deploy with controls disabled |
| KEDA fallback and HPA behaviour observed only on kind | Repeat the failure scenarios in `docs/phase2-failures.md` on AKS; add alerts on HPA `ScalingActive=False` and on desired > ready replicas |
