"""Pure capacity calculations; this module never modifies infrastructure."""

from dataclasses import dataclass
import math
from statistics import fmean


def demand(value: float) -> float:
    if isinstance(value, bool) or not math.isfinite(value) or value < 0:
        raise ValueError("Demand must be finite and nonnegative")
    return value


def moving_average(samples: list[float], window: int = 5) -> float:
    """One-step baseline for equally spaced observations, oldest first."""
    if type(window) is not int or window < 1 or not samples:
        raise ValueError("Provide observations and a positive integer window")
    return fmean(demand(value) for value in samples[-window:])


@dataclass(frozen=True)
class Decision:
    replicas: int
    required_replicas: int
    capacity_limited: bool
    forecast_used: bool


def recommend(actual: float, forecast: float | None, *, per_pod: float = 100,
              minimum: int = 1, maximum: int = 12) -> Decision:
    """Use the higher demand; None explicitly selects reactive-only mode.

    The caller must reject stale forecasts before passing them here.
    Replica limits bound the recommendation, not the incoming workload.
    """
    demand(actual)
    if not math.isfinite(per_pod) or per_pod <= 0:
        raise ValueError("Per-pod capacity must be finite and positive")
    if (type(minimum) is not int or type(maximum) is not int
            or minimum < 1 or maximum < minimum):
        raise ValueError("Require integer limits with 1 <= minimum <= maximum")
    target = actual if forecast is None else max(actual, demand(forecast))
    required = math.ceil(target / per_pod)
    return Decision(max(minimum, min(maximum, required)), required,
                    required > maximum, forecast is not None)
