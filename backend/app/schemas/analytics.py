"""Analytics and search response schemas."""

from __future__ import annotations

from pydantic import Field

from app.schemas.common import ORMModel


# ----------------------------------------------------------- match momentum


class BallEvent(ORMModel):
    """One delivery, enriched with the derived state the momentum chart needs."""

    ball_sequence: int
    over_no: int
    ball_no: int
    over_display: str = Field(..., description="Cricket notation, e.g. '14.3'.")
    striker_id: int
    striker_name: str | None = None
    bowler_id: int
    bowler_name: str | None = None
    batter_runs: int
    total_runs: int
    extras_type: str | None = None
    is_wicket: bool
    is_boundary: bool
    runs_cumulative: int
    wickets_cumulative: int
    momentum: float
    pressure_index: float
    win_probability: float | None = Field(
        None, description="Chasing side's win probability. Second innings only."
    )
    projected_total: float | None = None


class PartnershipEntry(ORMModel):
    wicket_number: int
    batter_a_id: int
    batter_a_name: str | None = None
    batter_b_id: int
    batter_b_name: str | None = None
    runs: int
    balls: int
    run_rate: float
    start_over: int
    end_over: int
    ended_by_wicket: bool


class InningsMomentum(ORMModel):
    innings_id: int
    innings_no: int
    batting_team_id: int
    batting_team_name: str | None = None
    target: int | None = None
    balls: list[BallEvent] = Field(default_factory=list)
    partnerships: list[PartnershipEntry] = Field(default_factory=list)


class MatchMomentum(ORMModel):
    match_id: int
    innings: list[InningsMomentum] = Field(default_factory=list)


class WinProbabilityState(ORMModel):
    """A single what-if evaluation of the win-probability model."""

    balls_remaining: int
    wickets_in_hand: int
    runs_required: int
    required_run_rate: float
    win_probability: float


# -------------------------------------------------------------- comparison


class ComparisonMetric(ORMModel):
    metric: str
    label: str
    player_a: float | None = None
    player_b: float | None = None
    better: str | None = Field(
        None, description="'a', 'b', or null when tied / not comparable."
    )
    higher_is_better: bool


class HeadToHeadComparison(ORMModel):
    entity_a_id: int
    entity_a_name: str
    entity_b_id: int
    entity_b_name: str
    metrics: list[ComparisonMetric] = Field(default_factory=list)


# ------------------------------------------------------------------ search


class SearchResult(ORMModel):
    entity_type: str = Field(..., description="'player', 'team', 'venue', or 'season'.")
    entity_id: str
    name: str
    subtitle: str | None = None
    score: float = Field(..., description="Relevance score, higher is closer.")


class SearchResponse(ORMModel):
    query: str
    results: list[SearchResult] = Field(default_factory=list)


# ------------------------------------------------------------- leaderboard


class LeaderboardEntry(ORMModel):
    rank: int
    player_id: int
    player_name: str
    value: float
    matches: int | None = None
    context: dict = Field(default_factory=dict)


class Leaderboard(ORMModel):
    metric: str
    label: str
    qualifier: str | None = Field(
        None, description="Qualification threshold applied, stated for honesty."
    )
    season_year: int | None = None
    entries: list[LeaderboardEntry] = Field(default_factory=list)
