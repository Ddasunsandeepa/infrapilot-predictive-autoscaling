# Technical demonstration

Use a local laptop with the verified prerequisites. Startup can take several
minutes for image pulls; forecasting needs around ten minutes of live history
when the selected seasonal model is active. Prepare the cluster before presenting.

```powershell
.\scripts\setup\verify-environment.ps1
.\scripts\deployment\start-local.ps1 -Mode reactive
.\scripts\deployment\start-demo.ps1
```

The final command prints loopback port-forward commands; run the ones needed in
separate terminals. They do not create persistent public listeners.

1. Show `docs/architecture.md` and explain provisioning versus pod scaling.
2. Show `kubectl --context kind-infrapilot get nodes` and
   `kubectl --context kind-infrapilot -n infrapilot get pods,hpa,scaledobjects`.
3. Open the frontend through localhost:5173 and Grafana through localhost:3000
   after starting the documented forwards. Unknown measurements mean unavailable.
4. Start a synthetic spike through the experiment command in `docs/experiments.md`.
   Watch offered demand and replicas. Record what actually changes.
5. Show `/api/v1/models/active` and `/api/v1/model/evaluation` on the platform API.
   Explain that Random Forest was trained, but the selector may prefer a baseline.
6. Switch to hybrid using `set-scaling-mode.ps1 -Mode hybrid` once the forecast
   service is ready. Repeat the identical scenario. Show forecast freshness and
   the actual HPA state, separately from the API's policy recommendation.
7. Show recovery and explain stabilization, finite capacity, forecasting errors,
   and differences between this short smoke test and a repeated benchmark.
8. Show Terraform modules and CI definitions as code. Azure has not been deployed.

Only present measured comparisons recorded in the implementation status/report.
If cluster execution was blocked, present the tested local services and training
results and explicitly state that Kubernetes scaling remains unverified.
