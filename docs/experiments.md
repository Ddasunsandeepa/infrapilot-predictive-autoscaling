# Reproducible local experiments

All generated traffic and model training data are synthetic. Training metrics do
not establish scaling improvements. Run modes sequentially on the same cluster.

```powershell
.\scripts\deployment\set-scaling-mode.ps1 -Mode fixed
kubectl --context kind-infrapilot -n infrapilot port-forward --address 127.0.0.1 svc/loadgen 8002:8000
```

In another terminal:

```powershell
.\.venv\Scripts\python.exe -m infrapilot.experiment --mode fixed --scenario spike --duration 180 --peak-rps 40
```

Repeat with `cpu`, `reactive`, `hybrid`, selecting the matching mode first. The
runner labels the mode supplied; independently verify the controller through
`kubectl --context kind-infrapilot -n infrapilot get hpa,scaledobjects`.
Wait for replicas and metrics to settle between trials. Use identical parameters
and repeated trials before drawing conclusions. Capture replicas throughout:

```powershell
kubectl --context kind-infrapilot -n infrapilot get deployment demo-app --watch
```

The runner writes raw JSON, per-request CSV and latency summaries under ignored
`results/`. It measures completed HTTP requests including failures; generator
saturation is separately visible in metrics. Offered RPS is the configured
schedule, not a guarantee of precisely timed arrivals. The loadgen and exporter
share a process, so saturation can affect timing. The application counter measures
completed workload requests, not offered demand. No Azure costs are measured.

The initial capacity threshold is experimental and must be calibrated before
interpreting replica efficiency. The demo delay is largely I/O wait; CPU HPA may
respond weakly unless CPU iterations are increased within the allowed bound.
