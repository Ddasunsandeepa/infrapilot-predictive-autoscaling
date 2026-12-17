"""Run a reproducible synthetic illustration: python -m infrapilot."""

from dataclasses import asdict
import json

from .policy import moving_average, recommend


def main() -> None:
    print(json.dumps({
        "mode": "synthetic illustration; no infrastructure changes",
        "baseline_forecast_rps": moving_average([120, 130, 140, 150, 160]),
        "actual_rps": 150,
        "illustrative_forecast_rps": 650,
        "reactive": asdict(recommend(150, None)),
        "hybrid": asdict(recommend(150, 650)),
    }, indent=2))


if __name__ == "__main__":
    main()
