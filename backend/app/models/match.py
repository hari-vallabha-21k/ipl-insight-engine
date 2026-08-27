"""Match and innings models.

``matches`` is the grain at which most team/venue analytics aggregate;
``innings`` sits between match and delivery so that innings-level totals are
stored once rather than recomputed from ~250 deliveries on every read.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import pg_enum, MatchResultType, MatchStage, TossDecision
from app.models.reference import Player, Season, Team, Venue

if TYPE_CHECKING:
    from app.models.delivery import Delivery


class Match(Base, TimestampMixin):
    __tablename__ = "matches"

    match_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_match_id: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        unique=True,
        comment="Identifier from the upstream dataset; makes re-imports idempotent.",
    )
    season_year: Mapped[int] = mapped_column(
        ForeignKey("seasons.season_year", ondelete="RESTRICT"), nullable=False
    )
    match_date: Mapped[date] = mapped_column(Date, nullable=False)
    match_number: Mapped[int | None] = mapped_column(
        SmallInteger, comment="Fixture number within the season, when known."
    )
    stage: Mapped[MatchStage] = mapped_column(
        pg_enum(MatchStage, "match_stage"),
        nullable=False,
        default=MatchStage.LEAGUE,
    )
    venue_id: Mapped[int] = mapped_column(
        ForeignKey("venues.venue_id", ondelete="RESTRICT"), nullable=False
    )
    city: Mapped[str | None] = mapped_column(String(60))

    team1_id: Mapped[int] = mapped_column(
        ForeignKey("teams.team_id", ondelete="RESTRICT"), nullable=False
    )
    team2_id: Mapped[int] = mapped_column(
        ForeignKey("teams.team_id", ondelete="RESTRICT"), nullable=False
    )

    toss_winner_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.team_id", ondelete="RESTRICT")
    )
    toss_decision: Mapped[TossDecision | None] = mapped_column(
        pg_enum(TossDecision, "toss_decision")
    )

    winner_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.team_id", ondelete="RESTRICT"),
        comment="NULL for a no-result or an unresolved tie.",
    )
    result_type: Mapped[MatchResultType] = mapped_column(
        pg_enum(MatchResultType, "match_result_type"),
        nullable=False,
    )
    result_margin: Mapped[int | None] = mapped_column(
        SmallInteger, comment="Runs or wickets, interpreted per result_type."
    )
    is_super_over: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    applied_dls: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="True when D/L(S) revised the target; such chases are excluded "
                "from par-score and chase-difficulty baselines.",
    )

    target_runs: Mapped[int | None] = mapped_column(SmallInteger)
    target_overs: Mapped[float | None] = mapped_column(Numeric(4, 1))
    player_of_match_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.player_id", ondelete="SET NULL")
    )

    # ------------------------------------------------------------ relations
    season: Mapped[Season] = relationship()
    venue: Mapped[Venue] = relationship(back_populates="matches")
    team1: Mapped[Team] = relationship(foreign_keys=[team1_id])
    team2: Mapped[Team] = relationship(foreign_keys=[team2_id])
    toss_winner: Mapped[Team | None] = relationship(foreign_keys=[toss_winner_id])
    winner: Mapped[Team | None] = relationship(foreign_keys=[winner_id])
    player_of_match: Mapped[Player | None] = relationship(
        foreign_keys=[player_of_match_id]
    )
    innings: Mapped[list["Innings"]] = relationship(
        back_populates="match",
        cascade="all, delete-orphan",
        order_by="Innings.innings_no",
    )

    __table_args__ = (
        CheckConstraint("team1_id <> team2_id", name="teams_differ"),
        CheckConstraint(
            "winner_id IS NULL OR winner_id IN (team1_id, team2_id)",
            name="winner_is_a_participant",
        ),
        CheckConstraint(
            "toss_winner_id IS NULL OR toss_winner_id IN (team1_id, team2_id)",
            name="toss_winner_is_a_participant",
        ),
        CheckConstraint(
            "(result_type = 'no_result') = (winner_id IS NULL AND NOT is_super_over)",
            name="no_result_has_no_winner",
        ),
        CheckConstraint(
            "result_margin IS NULL OR result_margin >= 0", name="margin_non_negative"
        ),
        Index("ix_matches_season_year", "season_year"),
        Index("ix_matches_match_date", "match_date"),
        Index("ix_matches_venue_id", "venue_id"),
        Index("ix_matches_winner_id", "winner_id"),
        # Covers "all matches played by team X" without a UNION of two indexes.
        Index("ix_matches_team1_season", "team1_id", "season_year"),
        Index("ix_matches_team2_season", "team2_id", "season_year"),
    )


class Innings(Base):
    """One team's batting innings within a match.

    Totals here are *derived* from deliveries but stored, not computed on read:
    they are read on every scorecard, every venue aggregate and every win
    probability call, and recomputing them would mean scanning the deliveries
    table for what is a fixed, immutable historical fact. The ETL recomputes and
    asserts them on every load (see ``etl.validate.check_innings_totals``).
    """

    __tablename__ = "innings"

    innings_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.match_id", ondelete="CASCADE"), nullable=False
    )
    innings_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    batting_team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.team_id", ondelete="RESTRICT"), nullable=False
    )
    bowling_team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.team_id", ondelete="RESTRICT"), nullable=False
    )

    total_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    total_wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    legal_balls: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0,
        comment="Balls that count towards the over; wides and no-balls excluded.",
    )
    total_extras: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    boundary_fours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    boundary_sixes: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    dot_balls: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    powerplay_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    powerplay_wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    middle_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    middle_wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    death_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    death_wickets: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    target: Mapped[int | None] = mapped_column(
        SmallInteger, comment="Runs required to win; NULL for the first innings."
    )
    is_super_over: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    match: Mapped[Match] = relationship(back_populates="innings")
    batting_team: Mapped[Team] = relationship(foreign_keys=[batting_team_id])
    bowling_team: Mapped[Team] = relationship(foreign_keys=[bowling_team_id])
    deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="innings_rel",
        cascade="all, delete-orphan",
        order_by="Delivery.ball_sequence",
    )

    @property
    def overs_display(self) -> str:
        """Cricket notation, e.g. 118 legal balls -> ``19.4``."""
        return f"{self.legal_balls // 6}.{self.legal_balls % 6}"

    @property
    def run_rate(self) -> float:
        return round(self.total_runs * 6 / self.legal_balls, 3) if self.legal_balls else 0.0

    __table_args__ = (
        UniqueConstraint("match_id", "innings_no", name="uq_innings_match_id_innings_no"),
        CheckConstraint("innings_no BETWEEN 1 AND 6", name="innings_no_in_range"),
        CheckConstraint("batting_team_id <> bowling_team_id", name="innings_teams_differ"),
        CheckConstraint("total_wickets BETWEEN 0 AND 10", name="wickets_in_range"),
        CheckConstraint("total_runs >= 0 AND legal_balls >= 0", name="totals_non_negative"),
        Index("ix_innings_batting_team_id", "batting_team_id"),
        Index("ix_innings_bowling_team_id", "bowling_team_id"),
    )
