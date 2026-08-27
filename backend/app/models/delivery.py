"""Ball-by-ball fact table.

This is the hot table -- roughly 260k rows for IPL 2008-2024 and the source of
truth for every derived metric in the platform. Design notes:

* ``match_id`` is denormalised from ``innings``. It is functionally dependent on
  ``innings_id`` and therefore a deliberate 3NF violation, taken because the
  overwhelming majority of queries filter by match and the join to ``innings``
  purely to recover ``match_id`` would double the cost of the hottest access
  path. A foreign key plus the ETL's referential check keeps it honest.
* ``phase`` is likewise precomputed. It is a pure function of ``over_no``, but
  materialising it lets phase-sliced aggregates (powerplay efficiency, death
  over economy) use an index instead of a computed predicate.
* Wickets live in their own table rather than as nullable columns here. A single
  legal delivery can in principle dismiss two batters (a run out completed off a
  no-ball whilst a retirement is recorded), and richer sources such as Cricsheet
  model dismissals as a list. One-to-many is the honest shape.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import pg_enum, DismissalKind, ExtrasType, MatchPhase
from app.models.reference import Player

if TYPE_CHECKING:
    from app.models.match import Innings


class Delivery(Base):
    __tablename__ = "deliveries"

    delivery_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    innings_id: Mapped[int] = mapped_column(
        ForeignKey("innings.innings_id", ondelete="CASCADE"), nullable=False
    )
    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.match_id", ondelete="CASCADE"),
        nullable=False,
        comment="Denormalised from innings for query performance.",
    )

    over_no: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, comment="1-indexed: the first over is 1."
    )
    ball_no: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        comment="Position within the over including re-bowls, 1-indexed.",
    )
    ball_sequence: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        comment="Monotonic order of the delivery within its innings, 1-indexed. "
                "Gives a total order that survives wides and no-balls.",
    )
    legal_ball_sequence: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        comment="Count of legal deliveries bowled up to and including this one. "
                "Equals ball_sequence only when no extras have occurred.",
    )
    phase: Mapped[MatchPhase] = mapped_column(
        pg_enum(MatchPhase, "match_phase"), nullable=False
    )

    striker_id: Mapped[int] = mapped_column(
        ForeignKey("players.player_id", ondelete="RESTRICT"), nullable=False
    )
    non_striker_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.player_id", ondelete="RESTRICT")
    )
    bowler_id: Mapped[int] = mapped_column(
        ForeignKey("players.player_id", ondelete="RESTRICT"), nullable=False
    )

    batter_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    extra_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    total_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    extras_type: Mapped[ExtrasType | None] = mapped_column(
        pg_enum(ExtrasType, "extras_type")
    )

    is_legal_delivery: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        comment="False for wides and no-balls; these do not advance the over.",
    )
    is_boundary_four: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_boundary_six: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_dot_ball: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        comment="Legal delivery conceding zero runs of any kind.",
    )
    is_wicket: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        comment="Mirrors EXISTS(wickets). Denormalised so the common "
                "count-wickets aggregate needs no join.",
    )

    # Running innings state, materialised at load time so that worm graphs,
    # momentum and win-probability reads are a single indexed scan.
    runs_cumulative: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    wickets_cumulative: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    innings_rel: Mapped["Innings"] = relationship(back_populates="deliveries")
    striker: Mapped[Player] = relationship(foreign_keys=[striker_id])
    non_striker: Mapped[Player | None] = relationship(foreign_keys=[non_striker_id])
    bowler: Mapped[Player] = relationship(foreign_keys=[bowler_id])
    wickets: Mapped[list["Wicket"]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "innings_id", "ball_sequence", name="uq_deliveries_innings_id_ball_sequence"
        ),
        CheckConstraint("over_no BETWEEN 1 AND 30", name="over_no_in_range"),
        CheckConstraint("ball_no >= 1", name="ball_no_positive"),
        CheckConstraint(
            "batter_runs BETWEEN 0 AND 8 AND extra_runs BETWEEN 0 AND 8",
            name="runs_in_plausible_range",
        ),
        CheckConstraint(
            "total_runs = batter_runs + extra_runs", name="total_runs_is_sum"
        ),
        CheckConstraint(
            "(extras_type IS NULL) = (extra_runs = 0)", name="extras_type_matches_runs"
        ),
        CheckConstraint(
            "is_legal_delivery = (extras_type IS NULL "
            "OR extras_type NOT IN ('wide', 'no_ball'))",
            name="legality_matches_extras_type",
        ),
        CheckConstraint(
            "NOT (is_boundary_four AND is_boundary_six)", name="boundary_is_exclusive"
        ),
        CheckConstraint("striker_id <> bowler_id", name="striker_is_not_bowler"),
        # Composite index ordering is chosen for the dominant access pattern:
        # "replay this innings in order" (match explorer, worm graph, momentum).
        Index("ix_deliveries_match_id_innings_id_ball_sequence",
              "match_id", "innings_id", "ball_sequence"),
        Index("ix_deliveries_striker_id", "striker_id"),
        Index("ix_deliveries_bowler_id", "bowler_id"),
        Index("ix_deliveries_phase", "phase"),
        # Partial indexes: wickets and boundaries are a small fraction of rows,
        # so these stay tiny while serving the highlight/aggregate queries.
        Index(
            "ix_deliveries_wicket_events",
            "match_id",
            "innings_id",
            postgresql_where="is_wicket",
        ),
        Index(
            "ix_deliveries_boundaries",
            "striker_id",
            postgresql_where="is_boundary_four OR is_boundary_six",
        ),
    )


class Wicket(Base):
    """A dismissal recorded against a specific delivery."""

    __tablename__ = "wickets"

    wicket_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    delivery_id: Mapped[int] = mapped_column(
        ForeignKey("deliveries.delivery_id", ondelete="CASCADE"), nullable=False
    )
    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.match_id", ondelete="CASCADE"), nullable=False
    )
    innings_id: Mapped[int] = mapped_column(
        ForeignKey("innings.innings_id", ondelete="CASCADE"), nullable=False
    )

    player_out_id: Mapped[int] = mapped_column(
        ForeignKey("players.player_id", ondelete="RESTRICT"), nullable=False
    )
    bowler_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.player_id", ondelete="RESTRICT"),
        comment="NULL when the dismissal is not credited to a bowler.",
    )
    fielder_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.player_id", ondelete="RESTRICT")
    )
    dismissal_kind: Mapped[DismissalKind] = mapped_column(
        pg_enum(DismissalKind, "dismissal_kind"), nullable=False
    )
    is_bowler_credited: Mapped[bool] = mapped_column(Boolean, nullable=False)
    wicket_number: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, comment="Nth wicket to fall in the innings."
    )

    delivery: Mapped[Delivery] = relationship(back_populates="wickets")
    player_out: Mapped[Player] = relationship(foreign_keys=[player_out_id])
    bowler: Mapped[Player | None] = relationship(foreign_keys=[bowler_id])
    fielder: Mapped[Player | None] = relationship(foreign_keys=[fielder_id])

    __table_args__ = (
        UniqueConstraint(
            "delivery_id", "player_out_id", name="uq_wickets_delivery_id_player_out_id"
        ),
        CheckConstraint(
            "wicket_number BETWEEN 1 AND 10", name="wicket_number_in_range"
        ),
        CheckConstraint(
            "NOT is_bowler_credited OR bowler_id IS NOT NULL",
            name="credited_wicket_has_bowler",
        ),
        Index("ix_wickets_player_out_id", "player_out_id"),
        Index("ix_wickets_bowler_id", "bowler_id"),
        Index("ix_wickets_fielder_id", "fielder_id"),
        Index("ix_wickets_innings_id", "innings_id"),
    )
