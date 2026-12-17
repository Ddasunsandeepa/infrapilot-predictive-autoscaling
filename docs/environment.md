# Local environment and version choices

Use a Linux Docker Engine through Docker Desktop/WSL2. Allocate approximately
4 CPUs and 6 GB RAM to Docker for the single-node demonstration, while leaving
Windows sufficient headroom. This is a starting budget, not a measured guarantee.
The stack disables node-exporter, Alertmanager and persistent storage locally.
Monitoring data disappears when its pods restart.

The chosen repeatable compatibility set is:

| Component | Version | Reason |
| --- | --- | --- |
| kind | 0.27.0 | Pinned CLI supporting Kubernetes 1.32; node image digest from 0.30.0 release |
| Kubernetes | 1.32.8 | Compatible with KEDA 2.18 series; node image digest pinned |
| kubectl | 1.32.8 | Matches the local API server minor version |
| Helm | 3.17.3 | Helm 3 chart interfaces used by these scripts |
| Prometheus chart | 27.20.0 | Verified published chart, Prometheus 3.4.1 |
| Grafana chart | 9.2.10 | Verified published chart, Grafana 12.0.2 |
| KEDA chart | 2.18.1 | Official published chart and matching app |
| Metrics Server chart | 3.12.2 | Kubernetes metrics API; insecure kubelet TLS only for local kind |

These are reproducibility pins, not claims that they are the newest releases or
free of vulnerabilities. Scan/update before enterprise deployment. Upstream chart
dependency constraints may include ranges; archive resolved chart packages for
strict offline reproducibility. No upstream KEDA source is rebuilt.

Run `scripts/setup/verify-environment.ps1 -RequirePlatform` before startup.
Missing tools can be placed in `.tools` in this repository; scripts add that
directory to their process PATH. Download official Windows amd64 binaries and
verify published checksums before use. Do not make system-wide PATH changes.

The reproducible downloader checks SHA256 against official release checksums:

```powershell
.\scripts\setup\install-local-tools.ps1 -IncludeTerraform
```

Official sources:

- [kind 0.30.0 and node digests](https://github.com/kubernetes-sigs/kind/releases/tag/v0.30.0)
- [Prometheus 27.20.0 chart](https://github.com/prometheus-community/helm-charts/tree/prometheus-27.20.0/charts/prometheus)
- [Grafana 9.2.10 chart](https://github.com/grafana/helm-charts/tree/grafana-9.2.10/charts/grafana)
- [KEDA 2.18 deployment](https://keda.sh/docs/2.18/deploy/)
- [Helm releases](https://github.com/helm/helm/releases/tag/v3.18.6)

Actual environment verification and deployment outcomes belong in
`docs/implementation-status.md`. The presence of a deployment manifest is not
evidence that the corresponding service has run.
