"""Validated capacity configuration shared with deployment tooling."""
import json
import math
import os
from pathlib import Path


def scaling_policy():
    path = Path(os.getenv('SCALING_POLICY_PATH', str(Path(__file__).resolve().parent.parent/'config/scaling-policy.json')))
    data = json.loads(path.read_text(encoding='utf-8'))
    capacity = data['capacity_per_pod_rps']
    minimum, maximum = data['minimum_replicas'], data['maximum_replicas']
    if (isinstance(capacity, bool) or not math.isfinite(capacity) or capacity <= 0
            or type(minimum) is not int or type(maximum) is not int or not 1 <= minimum <= maximum <= 12):
        raise ValueError('Invalid capacity policy')
    return data
