"""Read-only forecasting API. Only trusted local joblib artifacts may be loaded."""
import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
import json
import logging
import math
import os
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
import joblib
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

from .model import predict
from .admission import admit

logger = logging.getLogger(__name__)


def history_boundary():
    configured = os.getenv('FORECAST_HISTORY_START_FILE')
    value = Path(configured).read_text(encoding='utf-8').strip() if configured else os.getenv('FORECAST_HISTORY_START', '0')
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError('Invalid forecast history boundary')
    return result


def effective_bundle(bundle):
    override = os.getenv('FORECAST_MODEL_OVERRIDE', '')
    if not override:
        return bundle
    if override not in {'random_forest', 'persistence', 'moving_average', 'seasonal_naive_60'}:
        raise ValueError('Unsupported FORECAST_MODEL_OVERRIDE')
    if override not in bundle['metadata']['evaluation']:
        raise ValueError('Override model was not evaluated in this artifact')
    return {**bundle, 'metadata': {**bundle['metadata'], 'selected_model': override}}


@dataclass
class ForecastState:
    demand: float | None = None
    generated_at: float = 0
    last_error: str | None = None
    admitted: bool = True
    admission_reason: str = 'not_evaluated'
    input_timestamp: float | None = None
    target_timestamp: float | None = None

    def valid(self, now, ttl=45):
        return (self.demand is not None and math.isfinite(self.demand)
                and self.demand >= 0 and self.generated_at >= history_boundary()
                and 0 <= now - self.generated_at <= ttl)


class Observations(list):
    pass


def fetch_history(base_url, query, sample_seconds, now=None):
    now = time.time() if now is None else now
    history_start = history_boundary()
    if not math.isfinite(history_start) or history_start < 0 or history_start > now:
        raise ValueError('Invalid FORECAST_HISTORY_START')
    if history_start:
        query = f'({query}) and on() (max(timestamp(infrapilot_load_offered_rps)) >= {history_start})'
    params = urlencode({"query": query, "start": max(history_start, now - 120 * sample_seconds),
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
    result = Observations(values)
    result.timestamp = timestamps[-1]
    return result


def create_app(*, bundle=None, start_worker=True):
    state = ForecastState()
    registry = CollectorRegistry()
    demand = Gauge("infrapilot_forecast_demand_rps", "Predicted total offered demand", registry=registry)
    generated = Gauge("infrapilot_forecast_generated_timestamp_seconds", "Last successful generation time", registry=registry)
    horizon = Gauge("infrapilot_forecast_horizon_seconds", "Direct prediction horizon", registry=registry)
    valid = Gauge("infrapilot_forecast_valid", "Whether last successful forecast is fresh", registry=registry)
    available = Gauge('infrapilot_forecast_available', 'Fresh prediction exists irrespective of admission', registry=registry)
    input_time = Gauge('infrapilot_forecast_input_timestamp_seconds', 'Latest input observation evaluation timestamp', registry=registry)
    target_time = Gauge('infrapilot_forecast_target_timestamp_seconds', 'Input evaluation timestamp plus prediction horizon', registry=registry)
    errors = Counter("infrapilot_forecast_errors_total", "Failed forecast refreshes", registry=registry)
    duration = Histogram("infrapilot_forecast_duration_seconds", "Forecast refresh latency", registry=registry)
    loaded = {"bundle": bundle}

    async def refresh_once():
        pause_file = os.getenv('FORECAST_REFRESH_PAUSE_FILE')
        if pause_file and Path(pause_file).exists():
            return
        started = time.monotonic()
        try:
            model = effective_bundle(loaded["bundle"])
            meta = model["metadata"]
            values = await asyncio.to_thread(fetch_history,
                os.getenv("PROMETHEUS_URL", "http://prometheus-server.infrapilot.svc.cluster.local:80"),
                os.getenv("DEMAND_QUERY", "max(infrapilot_load_offered_rps) and on() "
                          "(time() - max(timestamp(infrapilot_load_offered_rps)) < 30)"),
                meta["sample_seconds"])
            predicted = await asyncio.to_thread(predict, model, values)
            state.admitted, state.admission_reason = admit(predicted, values, meta)
            state.demand, state.generated_at, state.last_error = predicted, time.time(), None
            state.input_timestamp = getattr(values, 'timestamp', None)
            state.target_timestamp = state.input_timestamp + meta['horizon_seconds'] if state.input_timestamp is not None else None
            if state.input_timestamp is not None:
                input_time.set(state.input_timestamp)
                target_time.set(state.target_timestamp)
            demand.set(predicted)
            generated.set(state.generated_at)
            horizon.set(meta["horizon_seconds"])
        except Exception as error:
            state.last_error = str(error)
            state.admitted = False
            state.admission_reason = 'refresh_failed'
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
        if loaded["bundle"] is None:
            raise HTTPException(503, "No trusted model loaded")
        return {"status": "ready"}

    @app.get("/metrics")
    def get_metrics():
        available.set(int(state.valid(time.time())))
        valid.set(int(state.valid(time.time()) and state.admitted))
        return Response(generate_latest(registry), media_type="text/plain; version=0.0.4")

    @app.get("/api/v1/forecast/latest")
    def latest():
        meta = loaded["bundle"]["metadata"] if loaded["bundle"] else {}
        try:
            effective = effective_bundle(loaded['bundle'])['metadata'] if loaded['bundle'] else {}
            boundary = history_boundary()
        except (ValueError, OSError) as error:
            raise HTTPException(503, str(error)) from error
        return {"demand_rps": state.demand, "generated_at": state.generated_at,
                "valid": state.valid(time.time()) and state.admitted,
                "available": state.valid(time.time()),
                "input_observation_timestamp": state.input_timestamp,
                "target_timestamp": state.target_timestamp,
                "admission_reason": state.admission_reason if state.valid(time.time()) else 'unavailable_or_stale',
                "reactive_fallback_used": not (state.valid(time.time()) and state.admitted),
                "confidence_method": 'uncalibrated_heuristic_admission',
                "history_start": boundary,
                "effective_model": effective.get('selected_model'),
                "validation_winner": meta.get('selected_model'),
                "model_override": os.getenv('FORECAST_MODEL_OVERRIDE') or None,
                "last_error": state.last_error,
                "horizon_seconds": meta.get("horizon_seconds"),
                "minimum_history_seconds": ((61 - meta.get('horizon_steps', 3)) if effective.get('selected_model') == 'seasonal_naive_60' else 6) * meta.get('sample_seconds', 10),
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
