"""Conservative admission heuristics; these are not calibrated confidence scores."""
import math
import os


def admit(prediction, history, metadata):
    ratio = float(os.getenv('FORECAST_MAX_UPLIFT_RATIO', '3'))
    floor = float(os.getenv('FORECAST_IDLE_RPS', '0.5'))
    if not math.isfinite(ratio) or ratio < 1 or not math.isfinite(floor) or floor < 0:
        raise ValueError('Invalid forecast admission configuration')
    recent = history[-6:]
    current = sum(recent) / len(recent)
    recovery_ratio = float(os.getenv('FORECAST_RECOVERY_RATIO', '0.5'))
    if not math.isfinite(recovery_ratio) or not 0 < recovery_ratio < 1:
        raise ValueError('FORECAST_RECOVERY_RATIO must be between zero and one')
    if recent[-1] < current * recovery_ratio and prediction > max(recent[-1], floor):
        return False, 'abrupt_demand_recovery'
    if max(recent) <= floor and prediction > floor:
        return False, 'idle_demand_guard'
    envelope = metadata.get('training_demand_range')
    if envelope and (current < envelope[0] or current > envelope[1]):
        return False, 'outside_training_demand_range'
    if prediction > max(current, floor) * ratio:
        return False, 'excessive_uplift'
    return True, 'admitted_by_heuristic_policy'
