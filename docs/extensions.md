# Airflow, HPC and GPU extension points

These are future integration designs. The current POC does not require Airflow,
NVIDIA drivers, a GPU cluster, Slurm or changes to the separate Airflow Support
Intelligence project.

## Airflow workers

Use CeleryExecutor worker demand as the scaling target: queued/pending task count,
task arrival rate, scheduled DAG arrivals and observed worker service time.
Forecast demand in task units and convert it into workers using measured task
concurrency and processing time; an HTTP RPS threshold cannot be reused directly.
Separate scheduler, broker and database capacity constraints from worker capacity.
Include task startup delay and queue-wait latency in evaluation.

The official Airflow Helm chart provides a KEDA integration for Celery workers.
Use its supported extension points and ensure one autoscaler owns each worker
Deployment. Do not attach a second HPA or ScaledObject to an already scaled worker
set. Verify the selected chart version and query semantics before implementation.
Scheduled DAG metadata can improve forecasts, but only information available at
prediction time belongs in features. Late or dynamically triggered tasks remain
an independent reactive-scaling use case.

The incident-intelligence POC may later consume InfraPilot events or provide
runbook links through an explicit API contract. It remains independently deployable
and its confidential incident data is not required for InfraPilot training.

## GPU workload capacity

NVIDIA DCGM Exporter could supply GPU utilization and memory measurements to
Prometheus. Combine these with inference request rate, queue depth, batch size,
model loading time and per-model service time. GPU demand forecasts must account
for device type, memory fit, scheduling constraints and the measured inference
capacity of each worker. GPU memory utilization alone does not establish demand.

Kubernetes GPU workers require compatible drivers, a device plugin and available
allocatable GPU resources. Requesting additional replicas does not create physical
GPU capacity; pods can remain Pending. Provisioning GPU nodes is a separate cloud
or infrastructure operation with its own authorization, quota and budget controls.
No laptop GPU driver changes are needed for the core POC.

## HPC and Slurm

A future read-only adapter could collect queue age, queued jobs, requested CPU/GPU
hours and scheduler resource availability from an approved Slurm environment.
Forecast queue pressure independently from available physical capacity. Slurm
remains the scheduling authority; Kubernetes HPA is not a drop-in Slurm job
controller. Any automated submission, cancellation, node activation or priority
changes require an explicit operational policy and an approved integration.

## Integration contract

Each adapter should provide timestamped demand, units, source freshness,
per-worker capacity assumptions, forecast horizon and provenance. It must expose
missing/invalid telemetry distinctly from zero demand. Reuse forecasting and
capacity-policy interfaces while implementing workload-specific calibration and
failure tests. Report queue delay, job failures, utilization and actual resource
consumption on the target system before claiming efficiency improvements.
