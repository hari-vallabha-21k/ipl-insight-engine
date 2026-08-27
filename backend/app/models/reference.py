"""Reference dimensions: teams, venues, players, seasons.

Every dimension carries an ``*_aliases`` child table. Source cricket data is
notoriously inconsistent -- the same franchise appears as "Delhi Daredevils" and
"Delhi Capitals", the same ground as "M Chinnaswamy Stadium" and
"M.Chinnaswamy Stadium, Bengaluru", the same player as "AB de Villiers" and
"A de Villiers". Storing the alias->canonical mapping *in the database* rather
than in a Python dict means the mapping is queryable, auditable, extendable
without a redeploy, and reusable by the ETL on every subsequent import.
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
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import pg_enum, BattingHand, BowlingStyle, PlayerRole

if TYPE_CHECKING:
    from app.models.match import Match


# --------------------------------------------------------------------- teams


class Team(Base, TimestampMixin):
    """A franchise, identified by its canonical present-day name."""

    __tablename__ = "teams"

    team_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    short_name: Mapped[str] = mapped_column(String(8), nullable=False, unique=True)
    city: Mapped[str | None] = mapped_column(String(60))
    primary_colour: Mapped[str | None] = mapped_column(String(7))
    secondary_colour: Mapped[str | None] = mapped_column(String(7))
    logo_url: Mapped[str | None] = mapped_column(Text)
    first_season: Mapped[int | None] = mapped_column(SmallInteger)
    last_season: Mapped[int | None] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    aliases: Mapped[list["TeamAlias"]] = relationship(
        back_populates="team", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "primary_colour IS NULL OR primary_colour ~ '^#[0-9A-Fa-f]{6}$'",
            name="primary_colour_is_hex",
        ),
        CheckConstraint(
            "last_season IS NULL OR first_season IS NULL OR last_season >= first_season",
            name="season_span_ordered",
        ),
    )


class TeamAlias(Base):
    """A historical or source-specific spelling that resolves to one team."""

    __tablename__ = "team_aliases"

    alias_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.team_id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    is_historical_name: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="True when the alias was the franchise's official name in some season.",
    )

    team: Mapped[Team] = relationship(back_populates="aliases")

    __table_args__ = (Index("ix_team_aliases_team_id", "team_id"),)


# -------------------------------------------------------------------- venues


class Venue(Base, TimestampMixin):
    """A cricket ground."""

    __tablename__ = "venues"

    venue_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    venue_name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    city: Mapped[str | None] = mapped_column(String(60), index=True)
    country: Mapped[str] = mapped_column(String(60), nullable=False, default="India")
    capacity: Mapped[int | None] = mapped_column(Integer)
    latitude: Mapped[float | None] = mapped_column()
    longitude: Mapped[float | None] = mapped_column()

    aliases: Mapped[list["VenueAlias"]] = relationship(
        back_populates="venue", cascade="all, delete-orphan", lazy="selectin"
    )
    matches: Mapped[list["Match"]] = relationship(back_populates="venue")

    __table_args__ = (
        CheckConstraint(
            "latitude IS NULL OR latitude BETWEEN -90 AND 90", name="latitude_in_range"
        ),
        CheckConstraint(
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
            name="longitude_in_range",
        ),
        CheckConstraint("capacity IS NULL OR capacity > 0", name="capacity_positive"),
    )


class VenueAlias(Base):
    __tablename__ = "venue_aliases"

    alias_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    venue_id: Mapped[int] = mapped_column(
        ForeignKey("venues.venue_id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)

    venue: Mapped[Venue] = relationship(back_populates="aliases")

    __table_args__ = (Index("ix_venue_aliases_venue_id", "venue_id"),)


# ------------------------------------------------------------------- players


class Player(Base, TimestampMixin):
    """A cricketer.

    ``batting_style`` / ``bowling_style`` are not present in ball-by-ball source
    data. They are nullable-by-default enums populated from the optional
    enrichment file ``data/external/player_attributes.csv``; ``primary_role`` is
    derived from observed workload when no enrichment row exists (see
    ``etl.transform.derive_player_roles``).
    """

    __tablename__ = "players"

    player_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    batting_hand: Mapped[BattingHand] = mapped_column(
        pg_enum(BattingHand, "batting_hand"),
        nullable=False,
        default=BattingHand.UNKNOWN,
    )
    bowling_style: Mapped[BowlingStyle] = mapped_column(
        pg_enum(BowlingStyle, "bowling_style"),
        nullable=False,
        default=BowlingStyle.UNKNOWN,
    )
    primary_role: Mapped[PlayerRole] = mapped_column(
        pg_enum(PlayerRole, "player_role"),
        nullable=False,
        default=PlayerRole.UNKNOWN,
    )
    country: Mapped[str | None] = mapped_column(String(60))
    is_overseas: Mapped[bool | None] = mapped_column(Boolean)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    first_season: Mapped[int | None] = mapped_column(SmallInteger)
    last_season: Mapped[int | None] = mapped_column(SmallInteger)

    aliases: Mapped[list["PlayerAlias"]] = relationship(
        back_populates="player", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_players_primary_role", "primary_role"),
        # Trigram index for the global-search module; created in a raw migration
        # step because it depends on the pg_trgm extension.
        Index(
            "ix_players_name_trgm",
            "player_name",
            postgresql_using="gin",
            postgresql_ops={"player_name": "gin_trgm_ops"},
        ),
    )


class PlayerAlias(Base):
    __tablename__ = "player_aliases"

    alias_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_id: Mapped[int] = mapped_column(
        ForeignKey("players.player_id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)

    player: Mapped[Player] = relationship(back_populates="aliases")

    __table_args__ = (Index("ix_player_aliases_player_id", "player_id"),)


# ------------------------------------------------------------------- seasons


class Season(Base, TimestampMixin):
    """One edition of the tournament.

    ``season_year`` is the primary key rather than a surrogate: it is a natural
    key, stable, and every analytics query filters or groups on it, so avoiding
    the extra join is worth more than surrogate-key purity here. ``label``
    carries the display form for split-year editions (e.g. "2020/21").
    """

    __tablename__ = "seasons"

    season_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    label: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    host_country: Mapped[str] = mapped_column(String(60), nullable=False, default="India")
    num_teams: Mapped[int | None] = mapped_column(SmallInteger)
    num_matches: Mapped[int | None] = mapped_column(SmallInteger)
    champion_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.team_id", ondelete="SET NULL")
    )
    runner_up_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.team_id", ondelete="SET NULL")
    )
    orange_cap_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.player_id", ondelete="SET NULL")
    )
    purple_cap_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.player_id", ondelete="SET NULL")
    )

    champion: Mapped[Team | None] = relationship(foreign_keys=[champion_team_id])
    runner_up: Mapped[Team | None] = relationship(foreign_keys=[runner_up_team_id])
    orange_cap: Mapped[Player | None] = relationship(foreign_keys=[orange_cap_player_id])
    purple_cap: Mapped[Player | None] = relationship(foreign_keys=[purple_cap_player_id])

    __table_args__ = (
        CheckConstraint("season_year BETWEEN 2007 AND 2100", name="season_year_sane"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="season_dates_ordered",
        ),
        UniqueConstraint("label", name="uq_seasons_label"),
    )
