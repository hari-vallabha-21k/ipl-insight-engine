"""Precompute per-player advanced metrics into a table.

The advanced metrics (consistency, clutch, impact, form) are moderately
expensive -- clutch alone needs pressure computed for every chase. Rather than
recompute them per profile request, this step materialises them once after a
load into ``player_advanced_metrics``, which the player service reads directly.

Run after the ETL and model training:

    python -m etl.build_advanced_metrics
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from app.analytics.expected_runs import ExpectedRunsModel
from app.analytics.match_analytics import compute_pressure_index
from app.analytics.player_metrics import (
    batting_impact,
    bowling_impact,
    clutch_rating,
    consistency_index,
    form_index,
)
from app.analytics.repository import AnalyticsRepository
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine

logger = get_logger(__name__)

DDL = """
CREATE TABLE IF NOT EXISTS player_advanced_metrics (
    player_id                INTEGER PRIMARY KEY REFERENCES players(player_id) ON DELETE CASCADE,
    consistency_index        NUMERIC(6, 2),
    batting_impact_total     NUMERIC(8, 2),
    batting_impact_per_100   NUMERIC(6, 2),
    bowling_impact_total     NUMERIC(8, 2),
    bowling_impact_per_100   NUMERIC(6, 2),
    clutch_rating            NUMERIC(6, 3),
    form_index               NUMERIC(6, 3),
    computed_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def build(models_dir: str = "models") -> int:
    repo = AnalyticsRepository()
    deliveries = repo.deliveries()
    batting = repo.batting_innings()
    xr = ExpectedRunsModel.load(f"{models_dir}/expected_runs.json")

    consistency = consistency_index(batting)["consistency_index"]
    bat_impact = batting_impact(deliveries, xr)[["impact_total", "impact_per_100_balls"]]
    bowl_impact = bowling_impact(deliveries, xr)[["impact_total", "impact_per_100_balls"]]
    form = form_index(batting)["form_index"]

    # Pressure across every chase, then clutch relative to each player's baseline.
    pressure_frames = []
    innings = repo.innings()
    for iid, group in deliveries.groupby("innings_id"):
        row = innings[innings["innings_id"] == iid]
        target = row["target"].iloc[0] if len(row) and pd.notna(row["target"].iloc[0]) else None
        pressure_frames.append(
            compute_pressure_index(
                group.sort_values("ball_sequence"),
                target=int(target) if target is not None else None,
            )
        )
    pressure = pd.concat(pressure_frames) if pressure_frames else pd.Series(dtype=float)
    clutch = clutch_rating(deliveries, pressure)["clutch_rating"] if not pressure.empty else pd.Series(dtype=float)

    combined = pd.DataFrame({"consistency_index": consistency})
    combined = combined.join(
        bat_impact.rename(columns={
            "impact_total": "batting_impact_total",
            "impact_per_100_balls": "batting_impact_per_100",
        }), how="outer",
    )
    combined = combined.join(
        bowl_impact.rename(columns={
            "impact_total": "bowling_impact_total",
            "impact_per_100_balls": "bowling_impact_per_100",
        }), how="outer",
    )
    combined = combined.join(clutch.rename("clutch_rating"), how="outer")
    combined = combined.join(form.rename("form_index"), how="outer")
    combined.index.name = "player_id"
    combined = combined.reset_index()

    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text(DDL))
        conn.execute(text("TRUNCATE player_advanced_metrics"))
        for _, r in combined.iterrows():
            conn.execute(
                text(
                    """
                    INSERT INTO player_advanced_metrics
                        (player_id, consistency_index, batting_impact_total,
                         batting_impact_per_100, bowling_impact_total,
                         bowling_impact_per_100, clutch_rating, form_index)
                    VALUES (:pid, :ci, :bit, :bip, :bwt, :bwp, :cl, :fi)
                    """
                ),
                {
                    "pid": int(r["player_id"]),
                    "ci": _num(r.get("consistency_index")),
                    "bit": _num(r.get("batting_impact_total")),
                    "bip": _num(r.get("batting_impact_per_100")),
                    "bwt": _num(r.get("bowling_impact_total")),
                    "bwp": _num(r.get("bowling_impact_per_100")),
                    "cl": _num(r.get("clutch_rating")),
                    "fi": _num(r.get("form_index")),
                },
            )
    logger.info("built advanced metrics", extra={"players": len(combined)})
    return len(combined)


def _num(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


if __name__ == "__main__":
    configure_logging()
    count = build()
    print(f"populated player_advanced_metrics for {count} players")
