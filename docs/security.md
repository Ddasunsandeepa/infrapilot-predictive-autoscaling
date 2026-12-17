# Security boundaries and remaining work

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
