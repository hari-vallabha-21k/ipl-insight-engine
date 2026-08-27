"""Domain enumerations.

These are materialised as native PostgreSQL ``ENUM`` types. Native enums are
preferred over check-constrained ``text`` here because every domain below is
small, stable and closed -- the storage saving on the ~270k row deliveries table
is meaningful and the type gives us referential safety at the database layer.

Values are the *canonical* forms. The ETL normalisation layer is responsible for
mapping the many raw spellings found in source data onto these members.
"""

from __future__ import annotations

import enum


class StrEnum(str, enum.Enum):
    """Enum whose members compare equal to their string value."""

    def __str__(self) -> str:  # pragma: no cover - trivial
        return str(self.value)


class TossDecision(StrEnum):
    BAT = "bat"
    FIELD = "field"


class MatchResultType(StrEnum):
    """How the match was decided."""

    RUNS = "runs"          # team batting first defended a total
    WICKETS = "wickets"    # team batting second chased successfully
    TIE = "tie"            # scores level; may have gone to a super over
    NO_RESULT = "no_result"  # abandoned / washed out


class MatchStage(StrEnum):
    """Position of the fixture within a season's structure."""

    LEAGUE = "league"
    QUALIFIER_1 = "qualifier_1"
    QUALIFIER_2 = "qualifier_2"
    ELIMINATOR = "eliminator"
    SEMI_FINAL = "semi_final"
    THIRD_PLACE = "third_place"
    FINAL = "final"


class ExtrasType(StrEnum):
    WIDE = "wide"
    NO_BALL = "no_ball"
    BYE = "bye"
    LEG_BYE = "leg_bye"
    PENALTY = "penalty"


class DismissalKind(StrEnum):
    BOWLED = "bowled"
    CAUGHT = "caught"
    CAUGHT_AND_BOWLED = "caught_and_bowled"
    LBW = "lbw"
    STUMPED = "stumped"
    RUN_OUT = "run_out"
    HIT_WICKET = "hit_wicket"
    RETIRED_HURT = "retired_hurt"
    RETIRED_OUT = "retired_out"
    OBSTRUCTING_THE_FIELD = "obstructing_the_field"
    HIT_THE_BALL_TWICE = "hit_the_ball_twice"
    TIMED_OUT = "timed_out"

    @property
    def credited_to_bowler(self) -> bool:
        """Whether the wicket counts towards the bowler's figures."""
        return self in _BOWLER_CREDITED

    @property
    def counts_as_dismissal(self) -> bool:
        """Whether it counts as an out for batting-average purposes.

        A retired-hurt batter is not dismissed and their innings stays not-out;
        a retired-out batter *is* dismissed.
        """
        return self is not DismissalKind.RETIRED_HURT


_BOWLER_CREDITED = frozenset(
    {
        DismissalKind.BOWLED,
        DismissalKind.CAUGHT,
        DismissalKind.CAUGHT_AND_BOWLED,
        DismissalKind.LBW,
        DismissalKind.STUMPED,
        DismissalKind.HIT_WICKET,
    }
)


class MatchPhase(StrEnum):
    """T20 innings phase, derived from over number at load time.

    Denormalised onto every delivery because phase filters appear in the vast
    majority of analytics queries and recomputing them per query costs a scan.
    """

    POWERPLAY = "powerplay"  # overs 1-6
    MIDDLE = "middle"        # overs 7-15
    DEATH = "death"          # overs 16-20

    @classmethod
    def from_over(cls, over_no: int) -> "MatchPhase":
        """``over_no`` is 1-indexed (over 1 is the first over of the innings)."""
        if over_no <= 6:
            return cls.POWERPLAY
        if over_no <= 15:
            return cls.MIDDLE
        return cls.DEATH


class PlayerRole(StrEnum):
    """Primary role. Derived from observed workload when not supplied."""

    BATTER = "batter"
    BOWLER = "bowler"
    ALL_ROUNDER = "all_rounder"
    WICKETKEEPER_BATTER = "wicketkeeper_batter"
    UNKNOWN = "unknown"


class BattingHand(StrEnum):
    RIGHT = "right"
    LEFT = "left"
    UNKNOWN = "unknown"


class BowlingStyle(StrEnum):
    """Coarse bowling classification.

    Deliberately coarse: the analytics that consume it (spin-vs-pace venue
    friendliness, matchup analysis) only need the pace/spin split plus handedness.
    """

    RIGHT_ARM_FAST = "right_arm_fast"
    RIGHT_ARM_MEDIUM = "right_arm_medium"
    LEFT_ARM_FAST = "left_arm_fast"
    LEFT_ARM_MEDIUM = "left_arm_medium"
    OFF_SPIN = "off_spin"
    LEG_SPIN = "leg_spin"
    LEFT_ARM_ORTHODOX = "left_arm_orthodox"
    LEFT_ARM_WRIST_SPIN = "left_arm_wrist_spin"
    UNKNOWN = "unknown"

    @property
    def is_spin(self) -> bool:
        return self in _SPIN_STYLES

    @property
    def is_pace(self) -> bool:
        return self in _PACE_STYLES


_SPIN_STYLES = frozenset(
    {
        BowlingStyle.OFF_SPIN,
        BowlingStyle.LEG_SPIN,
        BowlingStyle.LEFT_ARM_ORTHODOX,
        BowlingStyle.LEFT_ARM_WRIST_SPIN,
    }
)

_PACE_STYLES = frozenset(
    {
        BowlingStyle.RIGHT_ARM_FAST,
        BowlingStyle.RIGHT_ARM_MEDIUM,
        BowlingStyle.LEFT_ARM_FAST,
        BowlingStyle.LEFT_ARM_MEDIUM,
    }
)


# ---------------------------------------------------------------------------
# SQLAlchemy binding
# ---------------------------------------------------------------------------


def pg_enum(enum_class: type[enum.Enum], name: str):
    """Bind a Python enum to its PostgreSQL type, persisting *values*.

    Two non-default settings, both load-bearing:

    * ``values_callable`` -- by default SQLAlchemy persists an enum's member
      *names*, so ``BattingHand.RIGHT`` would be written as ``'RIGHT'`` while the
      database type declares ``'right'``. Every ORM write would fail. Because the
      bulk loader uses COPY and bypasses the ORM entirely, this defect is
      invisible until the first API write -- which is precisely why it is pinned
      here, once, rather than per column.
    * ``create_type=False`` -- the types are owned by the migration that creates
      them. Without this, SQLAlchemy emits a CREATE TYPE for every column that
      references the enum and the second one fails as a duplicate.
    """
    from sqlalchemy.dialects.postgresql import ENUM as _PGEnum

    return _PGEnum(
        enum_class,
        name=name,
        create_type=False,
        values_callable=lambda cls: [member.value for member in cls],
    )
