"""Read-only operational API. Unavailable measurements remain unknown."""
import asyncio
import math
import os
import time
import httpx
from fastapi import FastAPI, Query

app = FastAPI(title='InfraPilot platform API', version='0.1.0')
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
    result['platform_health'] = 'degraded' if any(v['error'] for v in values) else 'available'
    result['scaling_mode'] = os.getenv('SCALING_MODE', 'unknown')
    return result


@app.get('/api/v1/history')
async def history(minutes: int = Query(default=15, ge=1, le=60)):
    now = time.time()
    async with httpx.AsyncClient(timeout=5) as client:
        try:
            response = await client.get(f'{PROM}/api/v1/query_range', params={
                'query': QUERIES['actual_rps'], 'start': now - minutes*60, 'end': now, 'step': 15})
            response.raise_for_status()
            body = response.json()
            if body.get('status') != 'success':
                raise ValueError('Prometheus query failed')
            return {'measurements': [{'timestamp': float(t), 'actual_rps': float(v)}
                                     for series in body['data']['result'] for t, v in series['values']], 'error': None}
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            return {'measurements': [], 'error': str(exc)}
