"""Collect observed Prometheus measurements; never fabricate missing demand."""
import argparse
import csv
import json
import math
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

QUERIES = {
    'demand_rps': 'max(infrapilot_load_offered_rps) and on() (max(up{job="infrapilot-load"}) == 1) and on() (time() - max(timestamp(infrapilot_load_offered_rps)) < 30)',
    'cpu_cores': 'sum(rate(container_cpu_usage_seconds_total{namespace="infrapilot",pod=~"demo-app-.*",container!=""}[1m]))',
    'memory_bytes': 'sum(container_memory_working_set_bytes{namespace="infrapilot",pod=~"demo-app-.*",container!=""})',
    'inflight': 'sum(infrapilot_inflight_requests)',
    'p95_latency_seconds': 'histogram_quantile(0.95,sum by(le)(rate(infrapilot_request_duration_seconds_bucket[1m])))',
    'replicas': 'kube_deployment_status_replicas_available{namespace="infrapilot",deployment="demo-app"}',
}


def query(base, expression, start, end, step):
    params = urlencode(dict(query=expression, start=start, end=end, step=step))
    with urlopen(base.rstrip('/') + '/api/v1/query_range?' + params, timeout=10) as response:
        payload = json.load(response)
    if payload.get('status') != 'success':
        raise ValueError('Prometheus query failed')
    result = payload.get('data', {}).get('result', [])
    if not result:
        return {}
    if len(result) != 1:
        raise ValueError('Expected one aggregate series')
    values = {}
    for timestamp, value in result[0]['values']:
        timestamp, value = float(timestamp), float(value)
        if not math.isfinite(timestamp) or timestamp in values:
            raise ValueError('Invalid or duplicate timestamp')
        values[timestamp] = value
    return values


def collect(base, start, end, step=10):
    if (not all(math.isfinite(v) for v in (start, end, step))
            or start < 0 or end <= start or end - start > 86400
            or step < 10 or (end - start) / step > 8640):
        raise ValueError('Require a positive range <=24 hours and step >=10 seconds')
    demand = query(base, QUERIES['demand_rps'], start, end, step)
    expected = [start + i * step for i in range(int((end - start) // step) + 1)]
    if set(demand) != set(expected):
        raise ValueError('Demand observations missing or irregular; collect a contiguous interval')
    if any(not math.isfinite(v) or v < 0 for v in demand.values()):
        raise ValueError('Demand must be finite and nonnegative')
    optional = {}
    for name, expression in QUERIES.items():
        if name == 'demand_rps':
            continue
        try:
            optional[name] = query(base, expression, start, end, step)
        except (OSError, ValueError, KeyError):
            optional[name] = {}
    rows = []
    for timestamp in expected:
        row = {'timestamp': timestamp, 'demand_rps': demand[timestamp]}
        for name, values in optional.items():
            value = values.get(timestamp)
            row[name] = value if value is not None and math.isfinite(value) and value >= 0 else ''
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prometheus', default='http://127.0.0.1:9090')
    parser.add_argument('--start', type=float, required=True, help='Unix seconds')
    parser.add_argument('--end', type=float, required=True, help='Unix seconds')
    parser.add_argument('--step', type=int, default=10)
    parser.add_argument('--output', default='results/observed.csv')
    args = parser.parse_args()
    rows = collect(args.prometheus, args.start, args.end, args.step)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=['timestamp', *QUERIES])
        writer.writeheader()
        writer.writerows(rows)
    print(f'Exported {len(rows)} observed measurements to {path}')


if __name__ == '__main__':
    main()
