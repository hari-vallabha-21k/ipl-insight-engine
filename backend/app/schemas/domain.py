"""Domain response schemas.

These are the API's public contract. They are deliberately separate from the ORM
models: the ORM is the storage shape and may carry columns (audit timestamps,
denormalised helper flags) that have no place in a response, and decoupling the
two means a storage change does not silently alter the API.

Where a field is *derived* rather than sourced -- most importantly
``primary_role``, which is inferred from workload -- the schema says so in the
field description, so a consumer never mistakes an inference for a fact.
"""

from __future__ import annotations

from datetime import date

from pydantic import Field, field_validator

from app.schemas.common import ORMModel


# --------------------------------------------------------------------- teams


class TeamSummary(ORMModel):
    team_id: int
    team_name: str
    short_name: str
    city: str | None = None
    primary_colour: str | None = None
    secondary_colour: str | None = None
    is_active: bool
    first_season: int | None = None
    last_season: int | None = None


class TeamSeasonStats(ORMModel):
    season_year: int
    matches_played: int
    wins: int
    losses: int
    no_results: int
    win_pct: float | None = None
    net_run_rate: float | None = None
    run_rate: float | None = None
    economy: float | None = None
    boundary_dependency_pct: float | None = None
    win_pct_after_winning_toss: float | None = None


class TeamDetail(TeamSummary):
    seasons: list[TeamSeasonStats] = Field(default_factory=list)
    career_matches: int = 0
    career_wins: int = 0
    career_win_pct: float | None = None
    titles: int = 0


class HeadToHeadRecord(ORMModel):
    opponent_id: int
    opponent_name: str
    matches_played: int
    wins: int
    losses: int
    no_results: int
    win_pct: float | None = None
    first_meeting_season: int | None = None
    last_meeting_season: int | None = None


# ------------------------------------------------------------------- players


class PlayerSummary(ORMModel):
    player_id: int
    player_name: str
    display_name: str
    primary_role: str = Field(
        ..., description="DERIVED from observed workload, not sourced squad data."
    )
    batting_hand: str
    bowling_style: str
    country: str | None = None
    first_season: int | None = None
    last_season: int | None = None


class BattingCareer(ORMModel):
    innings_played: int = 0
    matches_played: int = 0
    runs: int = 0
    balls_faced: int = 0
    dismissals: int = 0
    not_outs: int = 0
    highest_score: int = 0
    fours: int = 0
    sixes: int = 0
    fifties: int = 0
    hundreds: int = 0
    ducks: int = 0
    batting_average: float | None = None
    strike_rate: float | None = None
    boundary_run_pct: float | None = None
    dot_ball_pct: float | None = None


class BowlingCareer(ORMModel):
    innings_bowled: int = 0
    matches_bowled: int = 0
    balls_bowled: int = 0
    runs_conceded: int = 0
    wickets: int = 0
    best_innings_wickets: int = 0
    three_wicket_hauls: int = 0
    five_wicket_hauls: int = 0
    economy: float | None = None
    bowling_average: float | None = None
    bowling_strike_rate: float | None = None
    dot_ball_pct: float | None = None


class BattingSeason(ORMModel):
    season_year: int
    innings_played: int
    runs: int
    balls_faced: int
    highest_score: int
    fifties: int
    hundreds: int
    batting_average: float | None = None
    strike_rate: float | None = None


class BowlingSeason(ORMModel):
    season_year: int
    innings_bowled: int
    balls_bowled: int
    runs_conceded: int
    wickets: int
    economy: float | None = None
    bowling_average: float | None = None


class PlayerAdvanced(ORMModel):
    """Advanced metrics from the analytics engine. All optional -- a player below
    the qualification threshold simply has nulls, never a fabricated value."""

    consistency_index: float | None = None
    batting_impact_total: float | None = None
    batting_impact_per_100: float | None = None
    bowling_impact_total: float | None = None
    bowling_impact_per_100: float | None = None
    clutch_rating: float | None = None
    form_index: float | None = None


class PlayerDetail(PlayerSummary):
    batting: BattingCareer
    bowling: BowlingCareer
    batting_by_season: list[BattingSeason] = Field(default_factory=list)
    bowling_by_season: list[BowlingSeason] = Field(default_factory=list)
    advanced: PlayerAdvanced = Field(default_factory=PlayerAdvanced)


# -------------------------------------------------------------------- venues


class VenueSummary(ORMModel):
    venue_id: int
    venue_name: str
    city: str | None = None
    country: str


class VenueIntelligence(VenueSummary):
    # A venue in the dimension may never have hosted a match, so the LEFT JOIN
    # to the summary view yields NULL. A validator coerces that to 0 rather than
    # 404-ing on a real venue with no fixtures.
    matches_hosted: int = 0
    first_season: int | None = None
    last_season: int | None = None
    avg_first_innings_score: float | None = None
    highest_first_innings_score: int | None = None
    highest_successful_chase: int | None = None
    lowest_defended_total: int | None = None
    chase_win_pct: float | None = None
    bat_first_win_pct: float | None = None
    toss_win_to_match_win_pct: float | None = None
    spin_economy: float | None = None
    pace_economy: float | None = None
    spin_friendliness: float | None = Field(
        None, description="pace_economy − spin_economy; positive ⇒ spin-friendly. "
        "NULL until the optional bowling-style enrichment is loaded.",
    )

    @field_validator("matches_hosted", mode="before")
    @classmethod
    def _default_zero(cls, value: object) -> int:
        return 0 if value is None else value


# ------------------------------------------------------------------- seasons


class SeasonSummary(ORMModel):
    season_year: int
    label: str
    start_date: date | None = None
    end_date: date | None = None
    num_matches: int | None = None


class SeasonLeader(ORMModel):
    player_id: int
    player_name: str
    value: int
    secondary: float | None = None


class SeasonDetail(SeasonSummary):
    champion: TeamSummary | None = None
    runner_up: TeamSummary | None = None
    orange_cap: SeasonLeader | None = None
    purple_cap: SeasonLeader | None = None
    top_run_scorers: list[SeasonLeader] = Field(default_factory=list)
    top_wicket_takers: list[SeasonLeader] = Field(default_factory=list)


# ------------------------------------------------------------------- matches


class MatchSummary(ORMModel):
    match_id: int
    season_year: int
    match_date: date
    stage: str
    venue_id: int
    venue_name: str | None = None
    city: str | None = None
    team1_id: int
    team1_name: str | None = None
    team2_id: int
    team2_name: str | None = None
    winner_id: int | None = None
    winner_name: str | None = None
    result_type: str
    result_margin: int | None = None
    is_super_over: bool = False


class InningsScore(ORMModel):
    innings_id: int
    innings_no: int
    batting_team_id: int
    batting_team_name: str | None = None
    total_runs: int
    total_wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    powerplay_runs: int
    death_runs: int
    boundary_fours: int
    boundary_sixes: int


class BattingCard(ORMModel):
    player_id: int
    player_name: str | None = None
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float | None = None
    was_dismissed: bool


class BowlingCard(ORMModel):
    player_id: int
    player_name: str | None = None
    overs: str
    runs_conceded: int
    wickets: int
    economy: float | None = None
    dot_balls: int


class MatchDetail(MatchSummary):
    toss_winner_id: int | None = None
    toss_winner_name: str | None = None
    toss_decision: str | None = None
    player_of_match_id: int | None = None
    player_of_match_name: str | None = None
    target_runs: int | None = None
    applied_dls: bool = False
    innings: list[InningsScore] = Field(default_factory=list)
