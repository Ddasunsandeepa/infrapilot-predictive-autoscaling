# InfraPilot AI

An experimental POC combining Terraform infrastructure provisioning with
Kubernetes workload forecasting and hybrid predictive/reactive autoscaling.

The first executable increment is a dependency-free Python forecasting baseline
and bounded capacity policy. No cloud resources are provisioned by this increment.
It is not yet a trained ML service or a deployed autoscaling platform.

Run from this directory with Python 3.10 or newer:

```powershell
python -m infrapilot
python -m unittest discover -s tests -v
```

The illustration compares 150 actual requests/second with an explicitly supplied
650 forecast: 2 reactive replicas versus 7 hybrid replicas at 100 requests/second
per pod. The 650 value is illustrative, not a model prediction. The independent
moving-average example demonstrates the initial forecasting baseline.

Read [the source review](docs/source-review.md) and
[the architecture and implementation plan](docs/architecture.md).

The supplied `day26`, `day27`, `day28`, and `keda` folders remain local reference
snapshots and are excluded from this repository. They are not required to run
the new code. Preserve their licenses if code is later copied into this project.
The new repository has no remote until a destination is chosen.
