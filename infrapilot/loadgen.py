"""Bounded in-cluster synthetic traffic driver and offered-demand exporter."""
import asyncio
from contextlib import asynccontextmanager
import json
import math
import os
from pathlib import Path
import random
import time
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Response
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST
from pydantic import BaseModel, Field

registry = CollectorRegistry()
offered = Gauge('infrapilot_load_offered_rps', 'Configured offered requests per second', registry=registry)
heartbeat = Gauge('infrapilot_load_generated_timestamp_seconds', 'Exporter heartbeat', registry=registry)
attempts = Counter('infrapilot_load_requests_total', 'Offered requests', ['outcome'], registry=registry)
latency = Histogram('infrapilot_load_latency_seconds', 'End-to-end request time', registry=registry)
TARGET = os.getenv('LOAD_TARGET', 'http://demo-app:8000')
if urlparse(TARGET).hostname not in {'demo-app', 'localhost', '127.0.0.1'}:
    raise ValueError('Load target must be the local demo-app or loopback')
state = {'running': False, 'summary': None}


class Scenario(BaseModel):
    scenario: str = Field(default='periodic', pattern='^(constant|ramp|periodic|spike|random|sustained|recovery)$')
    duration: int = Field(default=180, ge=10, le=1800)
    peak_rps: int = Field(default=40, ge=1, le=100)
    seed: int = 42
    delay_ms: int = Field(default=50, ge=0, le=1000)
    cpu_iterations: int = Field(default=1000, ge=0, le=100000)


def rate(config, elapsed, rng):
    peak = config.peak_rps
    if config.scenario == 'ramp': return max(1, int(peak * elapsed / config.duration))
    if config.scenario == 'periodic': return max(1, int(peak * (0.55 + 0.45 * math.sin(2*math.pi*elapsed/60))))
    if config.scenario == 'spike': return peak if 0.4 < elapsed/config.duration < 0.7 else 2
    if config.scenario == 'random': return rng.randint(1, peak)
    if config.scenario == 'recovery': return peak if elapsed < config.duration/2 else 2
    return peak


async def run(config):
    state['running'] = True
    rng = random.Random(config.seed)
    started = time.time()
    samples = []
    pending = set()
    semaphore = asyncio.Semaphore(128)
    async with httpx.AsyncClient(timeout=3, limits=httpx.Limits(max_connections=128)) as client:
        async def send():
            t = time.perf_counter()
            outcome = 'failed'
            try:
                async with semaphore:
                    response = await client.post(TARGET+'/api/v1/workload', json={
                        'delay_ms': config.delay_ms, 'cpu_iterations': config.cpu_iterations})
                    outcome = 'success' if response.is_success else 'failed'
            except httpx.HTTPError:
                pass
            duration = time.perf_counter()-t
            attempts.labels(outcome).inc()
            latency.observe(duration)
            samples.append({'timestamp': time.time(), 'latency_seconds': duration, 'outcome': outcome})
        try:
            for second in range(config.duration):
                rps = rate(config, second, rng)
                offered.set(rps)
                for _ in range(rps):
                    if len(pending) >= 256:
                        attempts.labels('generator_saturated').inc()
                    else:
                        task = asyncio.create_task(send())
                        pending.add(task)
                        task.add_done_callback(pending.discard)
                    await asyncio.sleep(1/rps)
            if pending:
                await asyncio.gather(*pending)
        finally:
            offered.set(0)
            state['running'] = False
            state['summary'] = {'kind': 'local synthetic HTTP workload', 'started_at': started,
                                'ended_at': time.time(), 'configuration': config.model_dump(), 'requests': samples}
            output = Path(os.getenv('RESULTS_DIR', '/tmp/results'))
            output.mkdir(parents=True, exist_ok=True)
            (output/'latest.json').write_text(json.dumps(state['summary']), encoding='utf-8')


@asynccontextmanager
async def lifespan(app):
    yield
    task = getattr(app.state, 'task', None)
    if task and not task.done():
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass


app = FastAPI(title='InfraPilot synthetic workload controller', lifespan=lifespan)


@app.get('/health')
@app.get('/ready')
def health(): return {'status': 'ok'}


@app.get('/metrics')
def metrics():
    heartbeat.set(time.time())
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


@app.get('/api/v1/status')
def status(): return {'running': state['running'], 'has_results': state['summary'] is not None}


@app.post('/api/v1/start')
async def start(config: Scenario):
    if state['running']:
        return Response('Scenario already running', status_code=409)
    state['running'] = True
    app.state.task = asyncio.create_task(run(config))
    return {'accepted': True, 'synthetic': True, 'configuration': config.model_dump()}


@app.get('/api/v1/results')
def results(): return state['summary'] or {'status': 'No completed experiment'}
