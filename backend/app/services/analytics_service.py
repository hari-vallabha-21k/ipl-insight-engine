"""Analytics service: match momentum, win-probability, comparison.

This is the seam between the API and the analytics engine. It pulls ball-by-ball
rows for a match, runs them through the momentum/pressure/partnership functions
and the win-probability model, and shapes the result for the Match Momentum and
Story Mode modules.
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import text


def _clean(value):
    """pandas NaN -> None. itertuples yields float NaN for null cells, which
    Pydantic rejects for a str|None field; normalise at the boundary."""
    return None if value is None or (isinstance(value, float) and pd.isna(value)) else value
from sqlalchemy.orm import Session

from app.analytics.match_analytics import (
    annotate_innings,
    compute_pressure_index,
    extract_partnerships,
)
from app.api.deps import ModelRegistry
from app.core.exceptions import ModelNotLoadedError, NotFoundError
from app.schemas.analytics import (
    BallEvent,
    ComparisonMetric,
    HeadToHeadComparison,
    InningsMomentum,
    MatchMomentum,
    PartnershipEntry,
    WinProbabilityState,
)

# Metrics compared in a player head-to-head, with display metadata and the
# direction that counts as "better". Data-driven so the comparison is one loop.
COMPARISON_METRICS = [
    ("runs", "Runs", True, "batting"),
    ("batting_average", "Batting Average", True, "batting"),
    ("strike_rate", "Strike Rate", True, "batting"),
    ("hundreds", "Hundreds", True, "batting"),
    ("wickets", "Wickets", True, "bowling"),
    ("economy", "Economy", False, "bowling"),
    ("bowling_average", "Bowling Average", False, "bowling"),
    ("bowling_strike_rate", "Bowling Strike Rate", False, "bowling"),
]


class AnalyticsService:
    def __init__(self, db: Session, models: ModelRegistry) -> None:
        self.db = db
        self.models = models

    # -------------------------------------------------------------- momentum
    def _match_deliveries(self, match_id: int) -> pd.DataFrame:
        rows = self.db.execute(
            text(
                """
                SELECT d.delivery_id, d.innings_id, d.match_id, d.over_no, d.ball_no,
                       d.ball_sequence, d.legal_ball_sequence, d.phase::text AS phase,
                       d.striker_id, d.bowler_id, d.non_striker_id,
                       d.batter_runs, d.extra_runs, d.total_runs,
                       d.extras_type::text AS extras_type, d.is_legal_delivery,
                       d.is_boundary_four, d.is_boundary_six, d.is_dot_ball, d.is_wicket,
                       d.runs_cumulative, d.wickets_cumulative,
                       s.display_name AS striker_name, bw.display_name AS bowler_name
                FROM deliveries d
                JOIN players s ON s.player_id = d.striker_id
                JOIN players bw ON bw.player_id = d.bowler_id
                WHERE d.match_id = :mid
                ORDER BY d.innings_id, d.ball_sequence
                """
            ),
            {"mid": match_id},
        ).mappings().all()
        return pd.DataFrame([dict(r) for r in rows])

    def match_momentum(self, match_id: int) -> MatchMomentum:
        xr = self.models.expected_runs
        if xr is None:
            raise ModelNotLoadedError("Expected-runs model not loaded.")

        deliveries = self._match_deliveries(match_id)
        if deliveries.empty:
            # Distinguish "no such match" from "match has no ball data".
            exists = self.db.execute(
                text("SELECT 1 FROM matches WHERE match_id = :mid"), {"mid": match_id}
            ).first()
            if exists is None:
                raise NotFoundError("Match", match_id)
            return MatchMomentum(match_id=match_id, innings=[])

        innings_meta = self.db.execute(
            text(
                """
                SELECT i.innings_id, i.innings_no, i.batting_team_id, i.target,
                       t.team_name AS batting_team_name
                FROM innings i JOIN teams t ON t.team_id = i.batting_team_id
                WHERE i.match_id = :mid ORDER BY i.innings_no
                """
            ),
            {"mid": match_id},
        ).mappings().all()

        wp = self.models.win_probability
        innings_out: list[InningsMomentum] = []

        for meta in innings_meta:
            innings_balls = deliveries[deliveries["innings_id"] == meta["innings_id"]]
            if innings_balls.empty:
                continue
            target = int(meta["target"]) if meta["target"] is not None else None
            annotated = annotate_innings(innings_balls, xr, target=target)

            balls = [
                BallEvent(
                    ball_sequence=int(r.ball_sequence),
                    over_no=int(r.over_no),
                    ball_no=int(r.ball_no),
                    over_display=f"{int(r.over_no) - 1}.{int(r.ball_no)}",
                    striker_id=int(r.striker_id),
                    striker_name=_clean(r.striker_name),
                    bowler_id=int(r.bowler_id),
                    bowler_name=_clean(r.bowler_name),
                    batter_runs=int(r.batter_runs),
                    total_runs=int(r.total_runs),
                    extras_type=_clean(r.extras_type),
                    is_wicket=bool(r.is_wicket),
                    is_boundary=bool(r.is_boundary_four or r.is_boundary_six),
                    runs_cumulative=int(r.runs_cumulative),
                    wickets_cumulative=int(r.wickets_cumulative),
                    momentum=float(r.momentum),
                    pressure_index=float(r.pressure_index),
                    win_probability=self._win_prob_for_ball(wp, r, target),
                    projected_total=float(r.projected_total),
                )
                for r in annotated.itertuples()
            ]

            partnerships = [
                PartnershipEntry(
                    wicket_number=p.wicket_number,
                    batter_a_id=p.batter_a_id,
                    batter_a_name=self._player_name(p.batter_a_id),
                    batter_b_id=p.batter_b_id,
                    batter_b_name=self._player_name(p.batter_b_id),
                    runs=p.runs,
                    balls=p.balls,
                    run_rate=p.run_rate,
                    start_over=p.start_over,
                    end_over=p.end_over,
                    ended_by_wicket=p.ended_by_wicket,
                )
                for p in extract_partnerships(innings_balls)
            ]

            innings_out.append(
                InningsMomentum(
                    innings_id=int(meta["innings_id"]),
                    innings_no=int(meta["innings_no"]),
                    batting_team_id=int(meta["batting_team_id"]),
                    batting_team_name=meta["batting_team_name"],
                    target=target,
                    balls=balls,
                    partnerships=partnerships,
                )
            )

        return MatchMomentum(match_id=match_id, innings=innings_out)

    def _win_prob_for_ball(self, wp, row, target: int | None) -> float | None:
        """Win probability is defined only for the second innings of a chase."""
        if wp is None or target is None:
            return None
        balls_bowled = int(row.legal_ball_sequence)
        runs = int(row.runs_cumulative)
        return round(
            wp.predict(
                balls_remaining=max(120 - balls_bowled, 0),
                wickets_in_hand=max(10 - int(row.wickets_cumulative), 0),
                runs_required=max(target - runs, 0),
                runs_scored=runs,
                balls_bowled=balls_bowled,
            ),
            4,
        )

    def _player_name(self, player_id: int) -> str | None:
        return self.db.execute(
            text("SELECT display_name FROM players WHERE player_id = :pid"),
            {"pid": player_id},
        ).scalar()

    # ------------------------------------------------------ win probability
    def win_probability_state(
        self, *, balls_remaining: int, wickets_in_hand: int, runs_required: int
    ) -> WinProbabilityState:
        wp = self.models.win_probability
        if wp is None:
            raise ModelNotLoadedError("Win-probability model not loaded.")
        runs_scored = 0
        balls_bowled = 120 - balls_remaining
        probability = wp.predict(
            balls_remaining=balls_remaining,
            wickets_in_hand=wickets_in_hand,
            runs_required=runs_required,
            runs_scored=runs_scored,
            balls_bowled=max(balls_bowled, 0),
        )
        rrr = round(6 * runs_required / balls_remaining, 2) if balls_remaining else 0.0
        return WinProbabilityState(
            balls_remaining=balls_remaining,
            wickets_in_hand=wickets_in_hand,
            runs_required=runs_required,
            required_run_rate=rrr,
            win_probability=round(probability, 4),
        )

    # ---------------------------------------------------------- comparison
    def compare_players(self, player_a: int, player_b: int) -> HeadToHeadComparison:
        names = {}
        for pid in (player_a, player_b):
            name = self.db.execute(
                text("SELECT display_name FROM players WHERE player_id = :pid"),
                {"pid": pid},
            ).scalar()
            if name is None:
                raise NotFoundError("Player", pid)
            names[pid] = name

        stats = {}
        for pid in (player_a, player_b):
            batting = self.db.execute(
                text("SELECT * FROM mv_player_career_batting WHERE player_id = :pid"),
                {"pid": pid},
            ).mappings().first() or {}
            bowling = self.db.execute(
                text("SELECT * FROM mv_player_career_bowling WHERE player_id = :pid"),
                {"pid": pid},
            ).mappings().first() or {}
            stats[pid] = {**dict(batting), **dict(bowling)}

        metrics = []
        for key, label, higher_better, _ in COMPARISON_METRICS:
            a_val = stats[player_a].get(key)
            b_val = stats[player_b].get(key)
            better = self._better(a_val, b_val, higher_better)
            metrics.append(
                ComparisonMetric(
                    metric=key, label=label,
                    player_a=float(a_val) if a_val is not None else None,
                    player_b=float(b_val) if b_val is not None else None,
                    better=better, higher_is_better=higher_better,
                )
            )

        return HeadToHeadComparison(
            entity_a_id=player_a, entity_a_name=names[player_a],
            entity_b_id=player_b, entity_b_name=names[player_b],
            metrics=metrics,
        )

    @staticmethod
    def _better(a, b, higher_better: bool) -> str | None:
        if a is None or b is None or a == b:
            return None
        if higher_better:
            return "a" if a > b else "b"
        return "a" if a < b else "b"
