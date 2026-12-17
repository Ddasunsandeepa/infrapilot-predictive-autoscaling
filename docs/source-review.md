# Review of the supplied projects

Review scope: repository structure, Terraform entry points and key modules,
pipeline definitions, application entry point, Kubernetes deployment configuration,
and KEDA's README and Prometheus scaler implementation. This is an architecture
and integration review, not an exhaustive audit of every KEDA scaler or dependency.

## Terraform tutorial family

| Folder | Existing responsibility | Use in InfraPilot |
| --- | --- | --- |
| day26 | Modular AKS, service principal, Key Vault; dev/staging; Azure pipelines | Reference for module boundaries and separate environment state |
| day27 | Goal tracker: Node frontend, Go API, PostgreSQL; Azure networking and VM scale sets | Optional later benchmark application; VM scale sets are a separate deployment model |
| day28 | AKS, Argo CD, Key Vault, external secrets and three-tier manifests | Reference for eventual GitOps delivery and secret integration |

Concrete findings:

- `day26/provider.tf` declares Terraform >=1.9, while pipelines install 1.5.7.
  Provider requirements in the parent folder do not automatically configure the
  `day26/dev` and `staging` Terraform roots.
- `day26/pipeline/create.yaml` uses `terraform/dev` and `terraform/test`, which
  do not match the supplied folder layout. Init and apply also run in separate
  jobs without an explicit saved-plan handoff in this file.
- `day26/dev/main.tf` grants a service principal subscription-wide Contributor,
  creates a persistent password, and writes kubeconfig using `local_file`.
  The reusable platform should prefer managed identity for AKS and federated CI
  authentication; avoid writing cluster credentials into the source tree.
- `day26/output.tf` references resources/modules belonging to the environment
  roots. Terraform does not merge those separate directories automatically.
- `day27/infra/main.tf` is a VMSS architecture, not a Kubernetes workload scaler.
  Reusing its full infrastructure alongside AKS would add cost and complexity.
- `day28/dev/provider.tf` uses AKS admin certificates for Helm/Kubernetes.
  `day28/dev/kubernetes-resources.tf` configures Argo CD as an Internet-facing
  LoadBalancer, permits all source addresses, and enables insecure serving.
- `day28` couples cluster provisioning, Helm resources, sleeps and shell
  provisioners. Separate infrastructure creation from platform installation so
  cluster credentials and CRDs exist before dependent resources are planned.
- Existing tfvars and backend names are tutorial configuration, not confirmed
  values for your Azure account. Do not execute them as the new POC deployment.

## KEDA

`keda/` is the upstream autoscaler implementation, not a forecasting application.
Its Go code contains the operator/controllers, scalers, metrics adapter, CRDs,
webhooks and tests. `pkg/scalers/prometheus_scaler.go` already accepts a Prometheus
endpoint, query and threshold. We can use that interface without modifying KEDA.
Install an explicitly pinned upstream release when building the cluster stage;
the supplied source snapshot's release provenance has not been established.

Use one KEDA ScaledObject with actual and predicted demand triggers for each
target Deployment. Do not attach an independent HPA to the same target during
hybrid experiments. A forecast measures total incoming workload, so thresholds
must represent capacity per pod with compatible external AverageValue semantics.

Official interface references:

- [KEDA Prometheus scaler](https://keda.sh/docs/2.18/scalers/prometheus/)
- [Kubernetes HPA algorithm and multiple metrics](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)

## Git boundary

Before initialization, Git resolved this folder to `D:/projects`; `poc/` was
untracked there. No nested `.git` entries were found within the supplied POC.
A new local repository at `D:/projects/poc` isolates this work without deleting
the parent repository or its history. Upstream snapshots are locally retained
and ignored rather than imported as thousands of unrelated project files.
