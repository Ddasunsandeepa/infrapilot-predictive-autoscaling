"""Bounded benchmark application with independent per-process metrics."""
import asyncio
import time
from fastapi import FastAPI, Response
from pydantic import BaseModel, Field
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST

registry = CollectorRegistry()
requests = Counter('infrapilot_requests_total', 'Completed workload requests', ['outcome'], registry=registry)
latency = Histogram('infrapilot_request_duration_seconds', 'Workload latency', registry=registry)
inflight = Gauge('infrapilot_inflight_requests', 'Active workload requests', registry=registry)
app = FastAPI(title='InfraPilot benchmark', version='0.1.0')
slots = asyncio.Semaphore(32)


class Work(BaseModel):
    delay_ms: int = Field(default=50, ge=0, le=1000)
    cpu_iterations: int = Field(default=1000, ge=0, le=100000)


@app.get('/health')
@app.get('/ready')
def health():
    return {'status': 'ok', 'version': '0.1.0'}


@app.get('/api/v1/status')
def status():
    return {'status': 'ready', 'version': '0.1.0', 'max_concurrent': 32}


@app.get('/metrics')
def metrics():
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


@app.post('/api/v1/workload')
async def workload(work: Work):
    started = time.perf_counter()
    inflight.inc()
    try:
        try:
            await asyncio.wait_for(slots.acquire(), timeout=0.1)
        except TimeoutError:
            requests.labels('rejected').inc()
            return Response('Capacity exhausted', status_code=429)
        try:
            checksum = await asyncio.to_thread(lambda: sum(i * i % 997 for i in range(work.cpu_iterations)))
            await asyncio.sleep(work.delay_ms / 1000)
        finally:
            slots.release()
        requests.labels('success').inc()
        return {'processed': True, 'checksum': checksum}
    finally:
        latency.observe(time.perf_counter() - started)
        inflight.dec()
