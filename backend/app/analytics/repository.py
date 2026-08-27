"""Data access for the analytics engine.

Repository pattern: the analytics models take pandas frames and know nothing
about SQLAlchemy, sessions or connection strings. That separation is what lets
every model in this package be unit-tested against a hand-built frame with no
database at all, and it is why the training CLI and the API can feed the same
model objects from different sources.
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.session import get_engine


class AnalyticsRepository:
    """Read-side access to the ball-by-ball warehouse."""

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine or get_engine()

    def _read(self, sql: str, params: dict | None = None) -> pd.DataFrame:
        with self._engine.connect() as conn:
            return pd.read_sql_query(text(sql), conn, params=params or {})

    def deliveries(self, season_max: int | None = None) -> pd.DataFrame:
        """Ball-by-ball rows joined to the season, for temporal splitting."""
        return self._read(
            """
            SELECT d.delivery_id, d.innings_id, d.match_id, d.over_no, d.ball_no,
                   d.ball_sequence, d.legal_ball_sequence, d.phase::text AS phase,
                   d.striker_id, d.bowler_id, d.non_striker_id,
                   d.batter_runs, d.extra_runs, d.total_runs,
                   d.extras_type::text AS extras_type, d.is_legal_delivery,
                   d.is_boundary_four, d.is_boundary_six, d.is_dot_ball, d.is_wicket,
                   d.runs_cumulative, d.wickets_cumulative,
                   m.season_year, m.venue_id, m.winner_id
            FROM deliveries d
            JOIN matches m ON m.match_id = d.match_id
            -- The cast is required: PostgreSQL cannot infer a type for an
            -- untyped NULL parameter and rejects the statement outright.
            WHERE (CAST(:season_max AS smallint) IS NULL
                   OR m.season_year <= CAST(:season_max AS smallint))
            ORDER BY d.innings_id, d.ball_sequence
            """,
            {"season_max": season_max},
        )

    def innings(self) -> pd.DataFrame:
        return self._read(
            """
            SELECT i.innings_id, i.match_id, i.innings_no, i.batting_team_id,
                   i.bowling_team_id, i.total_runs, i.total_wickets, i.legal_balls,
                   i.target, i.is_super_over, m.season_year, m.venue_id,
                   m.winner_id, m.result_type::text AS result_type, m.applied_dls
            FROM innings i
            JOIN matches m ON m.match_id = i.match_id
            ORDER BY i.innings_id
            """
        )

    def matches(self) -> pd.DataFrame:
        return self._read("SELECT * FROM matches ORDER BY match_id")

    def batting_innings(self) -> pd.DataFrame:
        """Per-innings batting cards from the materialized view."""
        return self._read("SELECT * FROM mv_batting_innings")

    def bowling_innings(self) -> pd.DataFrame:
        return self._read("SELECT * FROM mv_bowling_innings")

    def venue_par_scores(self) -> pd.DataFrame:
        return self._read(
            "SELECT venue_id, avg_first_innings_score FROM mv_venue_summary"
        )
