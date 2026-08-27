"""Model training CLI.

    python -m app.analytics.train --out models/

Fits the expected-runs surface and the win-probability model and writes them as
JSON artefacts. Training is an offline step by design: the API loads the
artefacts and does inference with numpy alone, so the deployed container carries
no fitting machinery.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.analytics.expected_runs import fit_expected_runs
from app.analytics.repository import AnalyticsRepository
from app.analytics.win_probability import build_chase_features, train_win_probability
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


def train_all(output_dir: str | Path, *, l2: float = 1.0) -> dict:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    repo = AnalyticsRepository()
    deliveries, innings = repo.deliveries(), repo.innings()
    logger.info("loaded training data", extra={"deliveries": len(deliveries), "innings": len(innings)})

    xr = fit_expected_runs(deliveries, innings)
    xr.save(out / "expected_runs.json")
    logger.info("fitted expected runs", extra={"mean_innings_total": round(xr.mean_innings_total, 1)})

    features = build_chase_features(deliveries, innings)
    wp = train_win_probability(features, l2=l2)
    payload = {
        "model": wp.model.to_dict(),
        "calibrator": wp.calibrator.to_dict(),
        "train_seasons": list(wp.train_seasons),
        "calibration_seasons": list(wp.calibration_seasons),
        "validation_seasons": list(wp.validation_seasons),
        "metrics": wp.metrics,
    }
    (out / "win_probability.json").write_text(json.dumps(payload, indent=2, default=float))
    logger.info("fitted win probability", extra=wp.metrics["validation"])

    report = {
        "expected_runs": {
            "mean_innings_total": round(xr.mean_innings_total, 2),
            "xr_over1_0down": round(float(xr.remaining[1, 0]), 2),
        },
        "win_probability": wp.metrics,
    }
    (out / "training_report.json").write_text(json.dumps(report, indent=2, default=float))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.analytics.train")
    parser.add_argument("--out", default="models")
    parser.add_argument("--l2", type=float, default=1.0)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)
    configure_logging(args.log_level)
    report = train_all(args.out, l2=args.l2)
    print(json.dumps(report["win_probability"]["validation"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
