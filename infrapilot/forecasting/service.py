"""Read-only forecasting API. Only trusted local joblib artifacts may be loaded."""
import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
import json
import logging
import math
import os
import time
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
import joblib
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

from .model import predict

logger = logging.getLogger(__name__)


@dataclass
class ForecastState:
    demand: float | None = None
    generated_at: float = 0
    last_error: str | None = None

    def valid(self, now, ttl=45):
        return (self.demand is not None and math.isfinite(self.demand)
                and self.demand >= 0 and 0 <= now - self.generated_at <= ttl)


def fetch_history(base_url, query, sample_seconds, now=None):
    now = time.time() if now is None else now
    params = urlencode({"query": query, "start": now - 120 * sample_seconds,
                        "end": now, "step": sample_seconds})
    with urlopen(base_url.rstrip("/") + "/api/v1/query_range?" + params, timeout=5) as response:
        payload = json.load(response)
    results = payload.get("data", {}).get("result", [])
    if payload.get("status") != "success" or len(results) != 1:
        raise ValueError("Expected exactly one workload series")
    samples = results[0].get("values", [])
    if len(samples) < 6:
        raise ValueError("Insufficient workload history")
    timestamps = [float(item[0]) for item in samples]
    values = [float(item[1]) for item in samples]
    # Recover after an outage using the contiguous suffix rather than remaining
    # unavailable until every historical gap ages out of the query window.
    gaps = [i for i, (a, b) in enumerate(zip(timestamps, timestamps[1:]))
            if abs(b - a - sample_seconds) > 1]
    if gaps:
        timestamps, values = timestamps[gaps[-1] + 1:], values[gaps[-1] + 1:]
    if (not all(math.isfinite(v) and v >= 0 for v in values)
            or not all(math.isfinite(t) and t >= 0 for t in timestamps)
            or len(values) < 6
            or now - timestamps[-1] > 2 * sample_seconds
            or timestamps[-1] > now + 1
            or any(abs(b - a - sample_seconds) > 1 for a, b in zip(timestamps, timestamps[1:]))):
        raise ValueError("Stale, invalid or irregular observations")
    return values


def create_app(*, bundle=None, start_worker=True):
    state = ForecastState()
    registry = CollectorRegistry()
    demand = Gauge("infrapilot_forecast_demand_rps", "Predicted total offered demand", registry=registry)
    generated = Gauge("infrapilot_forecast_generated_timestamp_seconds", "Last successful generation time", registry=registry)
    horizon = Gauge("infrapilot_forecast_horizon_seconds", "Direct prediction horizon", registry=registry)
    valid = Gauge("infrapilot_forecast_valid", "Whether last successful forecast is fresh", registry=registry)
    errors = Counter("infrapilot_forecast_errors_total", "Failed forecast refreshes", registry=registry)
    duration = Histogram("infrapilot_forecast_duration_seconds", "Forecast refresh latency", registry=registry)
    loaded = {"bundle": bundle}

    async def refresh_once():
        started = time.monotonic()
        try:
            model = loaded["bundle"]
            meta = model["metadata"]
            values = await asyncio.to_thread(fetch_history,
                os.getenv("PROMETHEUS_URL", "http://prometheus-server.infrapilot.svc.cluster.local:80"),
                os.getenv("DEMAND_QUERY", "max(infrapilot_load_offered_rps) and on() "
                          "(time() - max(timestamp(infrapilot_load_offered_rps)) < 30)"),
                meta["sample_seconds"])
            predicted = await asyncio.to_thread(predict, model, values)
            state.demand, state.generated_at, state.last_error = predicted, time.time(), None
            demand.set(predicted)
            generated.set(state.generated_at)
            horizon.set(meta["horizon_seconds"])
        except Exception as error:
            state.last_error = str(error)
            errors.inc()
            logger.error(json.dumps({"event": "forecast_refresh_failed", "error": str(error)}))
        duration.observe(time.monotonic() - started)

    async def refresh():
        while True:
            await refresh_once()
            await asyncio.sleep(15)

    @asynccontextmanager
    async def lifespan(app):
        task = None
        if loaded["bundle"] is None:
            try:
                loaded["bundle"] = joblib.load(os.getenv("MODEL_PATH", "/models/model.joblib"))
            except Exception as error:
                state.last_error = str(error)
                logger.error(json.dumps({"event": "model_load_failed", "error": str(error)}))
        if loaded["bundle"] is not None and start_worker:
            task = asyncio.create_task(refresh())
        yield
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="InfraPilot Forecast Service", lifespan=lifespan)
    app.state.forecast = state
    app.state.refresh_once = refresh_once

    @app.get("/health")
    def health():
        return {"status": "alive"}

    @app.get("/ready")
    def ready():
        if loaded["bundle"] is None or not state.valid(time.time()):
            raise HTTPException(503, "No fresh forecast available")
        return {"status": "ready"}

    @app.get("/metrics")
    def get_metrics():
        valid.set(int(state.valid(time.time())))
        return Response(generate_latest(registry), media_type="text/plain; version=0.0.4")

    @app.get("/api/v1/forecast/latest")
    def latest():
        meta = loaded["bundle"]["metadata"] if loaded["bundle"] else {}
        return {"demand_rps": state.demand, "generated_at": state.generated_at,
                "valid": state.valid(time.time()), "last_error": state.last_error,
                "horizon_seconds": meta.get("horizon_seconds"),
                "model_version": meta.get("version"), "source": meta.get("source")}

    @app.get("/api/v1/models")
    @app.get("/api/v1/models/active")
    def models():
        if loaded["bundle"] is None:
            raise HTTPException(503, "No trusted model loaded")
        return loaded["bundle"]["metadata"]

    @app.get("/api/v1/model/evaluation")
    def evaluation():
        return models()["evaluation"]

    return app


app = create_app()
