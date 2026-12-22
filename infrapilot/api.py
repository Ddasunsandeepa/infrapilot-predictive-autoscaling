"""Read-only operational API. Unavailable measurements remain unknown."""
import asyncio
import math
import os
import time
import httpx
from fastapi import FastAPI, Query
from .forecast_proxy import router
from .policy import recommend
from dataclasses import asdict
from .config import scaling_policy
from .operations import router as operations_router, get_scaling_mode

app = FastAPI(title='InfraPilot platform API', version='0.1.0')
app.include_router(router)
app.include_router(operations_router)
PROM = os.getenv('PROMETHEUS_URL', 'http://prometheus-server:80').rstrip('/')
QUERIES = {
    'actual_rps': 'max(infrapilot_load_offered_rps) and on() (max(up{job="infrapilot-load"}) == 1) and on() (time() - max(timestamp(infrapilot_load_offered_rps)) < 30)',
    'forecast_rps': 'max(infrapilot_forecast_demand_rps) and on() (max(infrapilot_forecast_valid) == 1) and on() (time() - max(infrapilot_forecast_generated_timestamp_seconds) < 45) and on() (max(up{job="infrapilot-forecast"}) == 1)',
    'actual_replicas': 'kube_deployment_status_replicas_available{namespace="infrapilot",deployment="demo-app"}',
    'desired_replicas': 'kube_deployment_spec_replicas{namespace="infrapilot",deployment="demo-app"}',
    'forecast_valid': 'max(infrapilot_forecast_valid)',
    'forecast_generated_at': 'max(infrapilot_forecast_generated_timestamp_seconds)',
}


async def measurement(client, query):
    try:
        response = await client.get(f'{PROM}/api/v1/query', params={'query': query})
        response.raise_for_status()
        data = response.json()
        if data.get('status') != 'success':
            raise ValueError('Prometheus query failed')
        values = data['data']['result']
        if len(values) != 1:
            raise ValueError('Measurement absent or ambiguous')
        value = float(values[0]['value'][1])
        if not math.isfinite(value):
            raise ValueError('Nonfinite measurement')
        return {'value': value, 'error': None}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return {'value': None, 'error': str(exc) or type(exc).__name__}


def forecast_state(result):
    """admitted | not_admitted (service says invalid) | unknown (cannot tell)."""
    if result['forecast_rps']['value'] is not None:
        return 'admitted'
    validity = result['forecast_valid']
    if validity['error'] is None and validity['value'] == 0:
        return 'not_admitted'
    return 'unknown'


@app.get('/health')
@app.get('/ready')
def health():
    return {'status': 'ok', 'mode': 'read-only'}


@app.get('/api/v1/overview')
async def overview():
    async with httpx.AsyncClient(timeout=3) as client:
        values = await asyncio.gather(*(measurement(client, q) for q in QUERIES.values()))
    result = dict(zip(QUERIES, values))
    result['generated_at'] = time.time()
    result['forecast_state'] = forecast_state(result)
    if result['forecast_state'] == 'not_admitted':
        # A rejected or stale forecast is an expected, explicitly signalled state:
        # scaling uses reactive demand only. It is not a monitoring failure.
        result['forecast_rps'] = {'value': None, 'error': 'Forecast not admitted; reactive demand only'}
    failures = [name for name, v in result.items()
                if isinstance(v, dict) and v.get('error')
                and not (name == 'forecast_rps' and result['forecast_state'] == 'not_admitted')]
    result['platform_health'] = 'degraded' if failures else 'available'
    result['degraded_measurements'] = failures
    result['scaling_mode'] = await get_scaling_mode()
    policy = scaling_policy()
    result['capacity_policy'] = policy
    actual = result['actual_rps']['value']
    forecast = result['forecast_rps']['value']
    if actual is not None:
        capacity = policy['capacity_per_pod_rps']
        decision = recommend(actual, forecast, per_pod=capacity, minimum=policy['minimum_replicas'], maximum=policy['maximum_replicas'])
        result['recommendation'] = {**asdict(decision), 'per_pod_rps': capacity,
            'explanation': f'Actual demand {actual:.1f} RPS; '+
                (f"forecast {result['forecast_state'].replace('_', ' ')}; using reactive demand only. " if forecast is None else f'valid forecast {forecast:.1f} RPS. ')+
                f'At {policy["calibration_status"]} capacity {capacity} RPS/pod, recommend {decision.replicas} replicas within {policy["minimum_replicas"]}..{policy["maximum_replicas"]}. '+
                'This calculation is separate from observed HPA decisions.'}
    else:
        result['recommendation'] = None
    return result


@app.get('/api/v1/history')
@app.get('/api/v1/scaling/history')
async def history(minutes: int = Query(default=15, ge=1, le=60)):
    now = time.time()
    expressions = {'actual_rps': QUERIES['actual_rps'], 'forecast_rps': QUERIES['forecast_rps'],
                   'ready_replicas': QUERIES['actual_replicas'], 'desired_replicas': QUERIES['desired_replicas']}
    points, errors = {}, {}
    async with httpx.AsyncClient(timeout=5) as client:
        async def query_range(name, expression):
          try:
            response = await client.get(f'{PROM}/api/v1/query_range', params={
                'query': expression, 'start': now - minutes*60, 'end': now, 'step': 15})
            response.raise_for_status()
            body = response.json()
            if body.get('status') != 'success' or len(body.get('data', {}).get('result', [])) != 1:
                raise ValueError('Prometheus query failed')
            for timestamp, raw_value in body['data']['result'][0]['values']:
                timestamp, value = float(timestamp), float(raw_value)
                if not math.isfinite(timestamp) or not math.isfinite(value) or value < 0:
                    raise ValueError('Invalid time-series observation')
                points.setdefault(timestamp, {'timestamp': timestamp})[name] = value
          except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            errors[name] = str(exc)
        await asyncio.gather(*(query_range(name, q) for name, q in expressions.items()))
    return {'measurements': [points[t] for t in sorted(points)], 'errors': errors,
            'error': errors.get('actual_rps'), 'bounds': scaling_policy()}
