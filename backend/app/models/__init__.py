"""ORM model registry.

Importing this package registers every mapper on ``Base.metadata``. Alembic's
``env.py`` and the test fixtures both rely on that side effect, so the star of
names below is deliberate rather than accidental.
"""

from app.db.base import Base
from app.models.delivery import Delivery, Wicket
from app.models.enums import (
    BattingHand,
    BowlingStyle,
    DismissalKind,
    ExtrasType,
    MatchPhase,
    MatchResultType,
    MatchStage,
    PlayerRole,
    TossDecision,
)
from app.models.match import Innings, Match
from app.models.reference import (
    Player,
    PlayerAlias,
    Season,
    Team,
    TeamAlias,
    Venue,
    VenueAlias,
)

__all__ = [
    "Base",
    "BattingHand",
    "BowlingStyle",
    "Delivery",
    "DismissalKind",
    "ExtrasType",
    "Innings",
    "Match",
    "MatchPhase",
    "MatchResultType",
    "MatchStage",
    "Player",
    "PlayerAlias",
    "PlayerRole",
    "Season",
    "Team",
    "TeamAlias",
    "TossDecision",
    "Venue",
    "VenueAlias",
    "Wicket",
]
