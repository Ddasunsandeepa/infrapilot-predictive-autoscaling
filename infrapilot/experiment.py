"""Collect a real cluster experiment through the local loadgen service.

Run after creating a loopback port-forward; never targets arbitrary workloads.
"""
import argparse
import csv
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen


def fetch(url, body=None):
    request = Request(url, data=None if body is None else json.dumps(body).encode(),
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def summarize(result):
    rows = result['requests']
    durations = sorted(row['latency_seconds'] for row in rows if row.get('latency_seconds') is not None)
    def percentile(p):
        return durations[min(len(durations)-1, int((len(durations)-1)*p))] if durations else None
    return {'kind': result['kind'], 'configuration': result['configuration'],
            'started_at': result['started_at'], 'ended_at': result['ended_at'],
            'completed_requests': len(rows), 'successful_requests': sum(r['outcome']=='success' for r in rows),
            'failed_requests': sum(r['outcome']!='success' for r in rows),
            'p50_seconds': percentile(.5), 'p95_seconds': percentile(.95), 'p99_seconds': percentile(.99)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8002)
    parser.add_argument('--mode', choices=['fixed', 'cpu', 'reactive', 'hybrid'], required=True)
    parser.add_argument('--duration', type=int, default=180)
    parser.add_argument('--peak-rps', type=int, default=40)
    parser.add_argument('--scenario', default='spike')
    args = parser.parse_args()
    base = f'http://127.0.0.1:{args.port}'
    fetch(base+'/api/v1/start', {'scenario': args.scenario, 'duration': args.duration,
                               'peak_rps': args.peak_rps, 'seed': 42})
    deadline = time.monotonic()+args.duration+120
    while fetch(base+'/api/v1/status')['running']:
        if time.monotonic() > deadline:
            raise TimeoutError('Workload did not complete within experiment deadline')
        time.sleep(2)
    result = fetch(base+'/api/v1/results')
    result['scaling_mode_label'] = args.mode
    summary = summarize(result)
    summary['scaling_mode_label'] = args.mode
    directory = Path('results')/f'{int(result["started_at"])}-{args.mode}'
    directory.mkdir(parents=True, exist_ok=True)
    (directory/'raw.json').write_text(json.dumps(result), encoding='utf-8')
    (directory/'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    with (directory/'requests.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=['timestamp', 'latency_seconds', 'outcome'], extrasaction='ignore')
        writer.writeheader()
        writer.writerows(result['requests'])
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
