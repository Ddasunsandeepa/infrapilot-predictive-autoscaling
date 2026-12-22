"""Bounded local open-loop traffic driver with explicit scheduler diagnostics."""
import asyncio
from collections import Counter as Counts
from contextlib import asynccontextmanager
import json
import math
import os
from pathlib import Path
import random
import time
from urllib.parse import urlparse
from uuid import uuid4
import httpx
from fastapi import FastAPI, Response
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST
from pydantic import BaseModel, Field

registry = CollectorRegistry()
offered = Gauge('infrapilot_load_offered_rps', 'Scheduled offered requests per second; inspect scheduler diagnostics', registry=registry)
heartbeat = Gauge('infrapilot_load_generated_timestamp_seconds', 'Exporter heartbeat', registry=registry)
attempts = Counter('infrapilot_load_requests_total', 'Scheduled requests by observed outcome', ['outcome'], registry=registry)
emitted = Counter('infrapilot_load_emitted_total', 'Requests actually emitted to the workload', registry=registry)
latency = Histogram('infrapilot_load_latency_seconds', 'HTTP latency excluding generator drops', registry=registry)
TARGET = os.getenv('LOAD_TARGET', 'http://demo-app:8000').rstrip('/')
target = urlparse(TARGET)
if (target.scheme != 'http' or target.hostname not in {'demo-app', 'localhost', '127.0.0.1'}
        or target.username or target.password or target.path or target.query or target.fragment):
    raise ValueError('Load target must be the local HTTP demo-app or loopback origin')
state = {'running': False, 'summary': None, 'run_id': None, 'started_at': None}


class Scenario(BaseModel):
    scenario: str = Field(default='periodic', pattern='^(constant|ramp|periodic|spike|random|sustained|recovery)$')
    duration: int = Field(default=180, ge=10, le=1800)
    peak_rps: int = Field(default=40, ge=1, le=100)
    seed: int = 42
    delay_ms: int = Field(default=50, ge=0, le=1000)
    cpu_iterations: int = Field(default=1000, ge=0, le=100000)
    period_seconds: int = Field(default=600, ge=30, le=1800)


def rate(config, elapsed, rng):
    peak = config.peak_rps
    if config.scenario == 'ramp': return max(1, int(peak * elapsed / config.duration))
    if config.scenario == 'periodic': return max(1, int(peak * (0.55 + 0.45 * math.sin(2*math.pi*elapsed/config.period_seconds))))
    if config.scenario == 'spike': return peak if 0.4 < elapsed/config.duration < 0.7 else min(2, peak)
    if config.scenario == 'random': return rng.randint(1, peak)
    if config.scenario == 'recovery': return peak if elapsed < config.duration/2 else min(2, peak)
    return peak


async def run(config):
    rng = random.Random(config.seed)
    samples, pending, profile, counts = [], set(), [], Counts()
    max_lag, cancelled, offered_end = 0., False, None

    def record(outcome, scheduled_at, began=None, duration=None):
        counts[outcome] += 1
        attempts.labels(outcome).inc()
        if len(samples) < 50000:
            samples.append({'scheduled_at': scheduled_at, 'started_at': began,
                'timestamp': time.time(), 'latency_seconds': duration, 'outcome': outcome})

    async with httpx.AsyncClient(timeout=3, limits=httpx.Limits(max_connections=128), follow_redirects=False) as client:
        started, origin = time.time(), time.monotonic()
        state['started_at'] = started
        async def send(scheduled_at):
            t, began, outcome = time.perf_counter(), time.time(), 'network_error'
            emitted.inc()
            counts['emitted'] += 1
            try:
                response = await client.post(TARGET+'/api/v1/workload', json={
                    'delay_ms': config.delay_ms, 'cpu_iterations': config.cpu_iterations})
                outcome = 'success' if response.is_success else 'http_error'
            except httpx.HTTPError:
                pass
            except asyncio.CancelledError:
                outcome = 'cancelled'
                raise
            finally:
                duration = time.perf_counter()-t
                latency.observe(duration)
                record(outcome, scheduled_at, began, duration)
        try:
            for second in range(config.duration):
                rps = rate(config, second, rng)
                offered.set(rps)
                profile.append({'timestamp': started+second, 'scheduled_rps': rps})
                for index in range(rps):
                    deadline = origin+second+index/rps
                    await asyncio.sleep(max(0, deadline-time.monotonic()))
                    lag = max(0, time.monotonic()-deadline)
                    max_lag = max(max_lag, lag)
                    counts['scheduled'] += 1
                    scheduled_at = started+second+index/rps
                    if lag > .25: record('generator_late', scheduled_at)
                    elif len(pending) >= 128: record('generator_saturated', scheduled_at)
                    else:
                        task = asyncio.create_task(send(scheduled_at))
                        pending.add(task)
                        task.add_done_callback(pending.discard)
            await asyncio.sleep(max(0, origin+config.duration-time.monotonic()))
            offered_end = time.time()
            offered.set(0)
            if pending: await asyncio.gather(*pending)
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            offered.set(0)
            offered_end = offered_end or time.time()
            if pending:
                for task in list(pending): task.cancel()
                await asyncio.gather(*list(pending), return_exceptions=True)
            active_seconds = offered_end-started
            state['summary'] = {
                'kind': 'local synthetic HTTP workload', 'run_id': state['run_id'],
                'started_at': started, 'offered_ended_at': offered_end, 'ended_at': time.time(),
                'configuration': config.model_dump(), 'requests': samples, 'profile': profile,
                'scheduler': {'scheduled': counts['scheduled'], 'emitted': counts['emitted'],
                    'outcomes': {key: counts[key] for key in ('success','http_error','network_error','cancelled','generator_late','generator_saturated')}, 'active_seconds': active_seconds,
                    'achieved_emitted_rps': counts['emitted']/active_seconds if active_seconds else None,
                    'max_lag_seconds': max_lag, 'record_limit_reached': counts['scheduled'] > 50000,
                    'records_complete': counts['scheduled'] == len(samples),
                    'cancelled': cancelled}}
            state['running'] = False
            output = Path(os.getenv('RESULTS_DIR', '/tmp/results'))
            try:
                output.mkdir(parents=True, exist_ok=True)
                (output/'latest.json').write_text(json.dumps(state['summary'], allow_nan=False), encoding='utf-8')
            except OSError as exc: state['summary']['persistence_error'] = str(exc)


@asynccontextmanager
async def lifespan(app):
    yield
    task = getattr(app.state, 'task', None)
    if task and not task.done():
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass


app = FastAPI(title='InfraPilot local synthetic workload controller', lifespan=lifespan)


def local_control_enabled():
    return os.getenv('INFRAPILOT_LOCAL_DEMO', 'false').lower() == 'true'


@app.get('/health')
@app.get('/ready')
def health(): return {'status': 'ok'}


@app.get('/metrics')
def metrics():
    heartbeat.set(time.time())
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


@app.get('/api/v1/status')
def status(): return {**{key: value for key, value in state.items() if key != 'summary'}, 'has_results': state['summary'] is not None}


@app.post('/api/v1/start')
async def start(config: Scenario):
    if not local_control_enabled(): return Response('Local demonstration controls disabled', status_code=403)
    if state['running']: return Response('Scenario already running', status_code=409)
    state.update(running=True, summary=None, run_id=str(uuid4()), started_at=None)
    app.state.task = asyncio.create_task(run(config))
    return {'accepted': True, 'synthetic': True, 'run_id': state['run_id'], 'configuration': config.model_dump()}


@app.post('/api/v1/stop')
async def stop():
    if not local_control_enabled(): return Response('Local demonstration controls disabled', status_code=403)
    task = getattr(app.state, 'task', None)
    if task and not task.done():
        task.cancel()
        try: await task
        except asyncio.CancelledError: pass
    state['running'] = False
    offered.set(0)
    return {'running': state['running'], 'run_id': state['run_id']}


@app.get('/api/v1/results')
def results(): return state['summary'] or {'status': 'No completed experiment'}
