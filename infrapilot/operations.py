"""Bounded, read-only Kubernetes inventory and local experiment evidence."""
import asyncio
import json
import os
from pathlib import Path
import re
import ssl

import httpx
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix='/api/v1')
NAMESPACE = 'infrapilot'
TOKEN_DIR = Path('/var/run/secrets/kubernetes.io/serviceaccount')
REPORT_DIR = Path(os.getenv('EXPERIMENT_REPORT_DIR', '/data/experiments'))
MAX_BYTES = 1024 * 1024


async def kube_get(path):
    """Paths are constants controlled by this module, never request parameters."""
    token = (TOKEN_DIR / 'token').read_text().strip()
    context = ssl.create_default_context(cafile=str(TOKEN_DIR / 'ca.crt'))
    async with httpx.AsyncClient(verify=context, timeout=4) as client:
        response = await client.get('https://kubernetes.default.svc' + path,
                                    headers={'Authorization': f'Bearer {token}'})
        response.raise_for_status()
        return response.json()


def parse_inventory(nodes, deployments, pods, scalers):
    return {
        'nodes': [{'name': n['metadata']['name'],
                   'status': next((c['status'] for c in n.get('status', {}).get('conditions', []) if c['type'] == 'Ready'), 'Unknown'),
                   'cpu_capacity': n.get('status', {}).get('capacity', {}).get('cpu'),
                   'memory_capacity': n.get('status', {}).get('capacity', {}).get('memory')}
                  for n in nodes.get('items', [])],
        'deployments': [{'name': d['metadata']['name'], 'desired': d.get('spec', {}).get('replicas'),
                         'ready': d.get('status', {}).get('readyReplicas', 0),
                         'available': d.get('status', {}).get('availableReplicas', 0),
                         'image': ', '.join(c.get('image', '') for c in d['spec']['template']['spec']['containers'])}
                        for d in deployments.get('items', [])],
        'pods': [{'name': p['metadata']['name'], 'phase': p.get('status', {}).get('phase', 'Unknown'),
                  'ready': next((c.get('status') == 'True' for c in p.get('status', {}).get('conditions', []) if c['type'] == 'Ready'), False),
                  'restarts': sum(c.get('restartCount', 0) for c in p.get('status', {}).get('containerStatuses', [])),
                  'node': p.get('spec', {}).get('nodeName')}
                 for p in pods.get('items', [])],
        'scalers': [{'name': s['metadata']['name'], 'type': s.get('kind', 'Unknown'),
                     'conditions': s.get('status', {}).get('conditions', [])}
                    for s in scalers]}


@router.get('/infrastructure')
async def infrastructure():
    result = {'available': False, 'error': None, 'environment': os.getenv('INFRAPILOT_ENVIRONMENT', 'unknown'),
              'namespace': NAMESPACE, 'nodes': [], 'deployments': [], 'pods': [], 'scalers': []}
    try:
        nodes, deployments, pods, hpa, keda = await asyncio.gather(*[kube_get(path) for path in [
            '/api/v1/nodes', '/apis/apps/v1/namespaces/infrapilot/deployments',
            '/api/v1/namespaces/infrapilot/pods',
            '/apis/autoscaling/v2/namespaces/infrapilot/horizontalpodautoscalers',
            '/apis/keda.sh/v1alpha1/namespaces/infrapilot/scaledobjects']])
        for item in hpa.get('items', []): item.setdefault('kind', 'HorizontalPodAutoscaler')
        for item in keda.get('items', []): item.setdefault('kind', 'ScaledObject')
        result.update(parse_inventory(nodes, deployments, pods, hpa.get('items', []) + keda.get('items', [])))
        result['available'] = True
    except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
        result['error'] = 'Kubernetes inventory unavailable; check observer credentials, RBAC and API connectivity'
    return result


async def get_scaling_mode():
    try:
        deployment = await kube_get('/apis/apps/v1/namespaces/infrapilot/deployments/demo-app')
        annotations = deployment.get('metadata', {}).get('annotations', {})
        mode = annotations.get('infrapilot.ai/scaling-mode', 'unknown')
        return mode if mode in {'fixed', 'cpu', 'reactive', 'hybrid'} else 'unknown'
    except (OSError, httpx.HTTPError, ValueError, TypeError):
        return 'unknown'


@router.get('/events')
async def events():
    try:
        data = await kube_get('/api/v1/namespaces/infrapilot/events?limit=200')
        rows = [{'timestamp': e.get('lastTimestamp') or e.get('eventTime') or e['metadata'].get('creationTimestamp'),
                 'type': e.get('type'), 'reason': e.get('reason'), 'message': e.get('message'),
                 'resource': e.get('involvedObject', {}).get('name'), 'count': e.get('count', 1)} for e in data.get('items', [])]
        return {'available': True, 'error': None, 'events': sorted(rows, key=lambda e: e['timestamp'] or '', reverse=True)}
    except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
        return {'available': False, 'error': 'Kubernetes events unavailable', 'events': []}


def report_path(identifier):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', identifier):
        raise HTTPException(400, 'Invalid report identifier')
    base = REPORT_DIR.resolve()
    path = base / (identifier + '.json')
    # ConfigMap entries are symlinks into a revision directory inside the mount.
    if not path.resolve().is_relative_to(base):
        raise HTTPException(400, 'Invalid report path')
    return path


def load_report(identifier):
    path = report_path(identifier)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise HTTPException(413, 'Report exceeds 1 MiB limit')
        with path.open('rb') as handle:
            content = handle.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES: raise HTTPException(413, 'Report exceeds 1 MiB limit')
        def reject_constant(value):
            raise ValueError('Nonfinite JSON number')
        data = json.loads(content, parse_constant=reject_constant)
        if not isinstance(data, dict): raise ValueError('Report must be an object')
        return data
    except FileNotFoundError:
        raise HTTPException(404, 'Report not found')
    except (OSError, ValueError, RecursionError):
        raise HTTPException(422, 'Report unreadable or invalid JSON')


@router.get('/experiments')
def experiments():
    if not REPORT_DIR.is_dir(): return {'reports': [], 'error': 'No experiment report directory available'}
    rows, errors = [], []
    try:
        paths = sorted(REPORT_DIR.glob('*.json'))[:20]
        for path in paths:
            try: rows.append({'id': path.stem, 'summary': load_report(path.stem)})
            except HTTPException: errors.append(path.name)
    except OSError:
        return {'reports': [], 'error': 'Experiment report directory unreadable'}
    return {'reports': rows, 'error': 'Some reports were invalid or oversized' if errors else None}


@router.get('/experiments/{identifier}')
def experiment(identifier: str):
    return {'id': identifier, 'summary': load_report(identifier)}
