"""Team, venue and season services."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Pagination
from app.core.exceptions import NotFoundError
from app.schemas.common import PageMeta
from app.schemas.domain import (
    HeadToHeadRecord,
    SeasonDetail,
    SeasonLeader,
    SeasonSummary,
    TeamDetail,
    TeamSeasonStats,
    TeamSummary,
    VenueIntelligence,
    VenueSummary,
)


class TeamService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_teams(self, *, active_only: bool = False) -> list[TeamSummary]:
        clause = "WHERE is_active" if active_only else ""
        rows = self.db.execute(
            text(
                f"""
                SELECT team_id, team_name, short_name, city,
                       primary_colour, secondary_colour, is_active,
                       first_season, last_season
                FROM teams {clause} ORDER BY team_name
                """
            )
        ).mappings().all()
        return [TeamSummary.model_validate(dict(r)) for r in rows]

    def get_team(self, team_id: int) -> TeamDetail:
        base = self.db.execute(
            text(
                """
                SELECT team_id, team_name, short_name, city, primary_colour,
                       secondary_colour, is_active, first_season, last_season
                FROM teams WHERE team_id = :tid
                """
            ),
            {"tid": team_id},
        ).mappings().first()
        if base is None:
            raise NotFoundError("Team", team_id)

        seasons = self.db.execute(
            text(
                """
                SELECT season_year, matches_played, wins, losses, no_results,
                       win_pct, net_run_rate, run_rate, economy,
                       boundary_dependency_pct, win_pct_after_winning_toss
                FROM mv_team_season_summary
                WHERE team_id = :tid ORDER BY season_year
                """
            ),
            {"tid": team_id},
        ).mappings().all()

        career = self.db.execute(
            text(
                """
                SELECT COALESCE(SUM(matches_played), 0) AS matches,
                       COALESCE(SUM(wins), 0) AS wins,
                       COALESCE(SUM(no_results), 0) AS no_results
                FROM mv_team_season_summary WHERE team_id = :tid
                """
            ),
            {"tid": team_id},
        ).mappings().first()

        titles = self.db.execute(
            text("SELECT COUNT(*) FROM seasons WHERE champion_team_id = :tid"),
            {"tid": team_id},
        ).scalar_one()

        decided = career["matches"] - career["no_results"]
        win_pct = round(100 * career["wins"] / decided, 2) if decided else None

        return TeamDetail(
            **dict(base),
            seasons=[TeamSeasonStats.model_validate(dict(r)) for r in seasons],
            career_matches=career["matches"],
            career_wins=career["wins"],
            career_win_pct=win_pct,
            titles=titles,
        )

    def head_to_head(self, team_id: int) -> list[HeadToHeadRecord]:
        self._assert_team_exists(team_id)
        rows = self.db.execute(
            text(
                """
                SELECT h.opponent_id, o.team_name AS opponent_name,
                       h.matches_played, h.wins, h.losses, h.no_results,
                       h.win_pct, h.first_meeting_season, h.last_meeting_season
                FROM mv_head_to_head h
                JOIN teams o ON o.team_id = h.opponent_id
                WHERE h.team_id = :tid
                ORDER BY h.matches_played DESC, h.win_pct DESC NULLS LAST
                """
            ),
            {"tid": team_id},
        ).mappings().all()
        return [HeadToHeadRecord.model_validate(dict(r)) for r in rows]

    def _assert_team_exists(self, team_id: int) -> None:
        if self.db.execute(
            text("SELECT 1 FROM teams WHERE team_id = :tid"), {"tid": team_id}
        ).first() is None:
            raise NotFoundError("Team", team_id)


class VenueService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_venues(
        self, pagination: Pagination, *, search: str | None = None
    ) -> tuple[list[VenueSummary], PageMeta]:
        where, params = ["1 = 1"], {}
        if search:
            where.append("venue_name ILIKE :search")
            params["search"] = f"%{search}%"
        clause = " AND ".join(where)

        total = self.db.execute(
            text(f"SELECT COUNT(*) FROM venues WHERE {clause}"), params
        ).scalar_one()
        rows = self.db.execute(
            text(
                f"""
                SELECT venue_id, venue_name, city, country
                FROM venues WHERE {clause} ORDER BY venue_name
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": pagination.limit, "offset": pagination.offset},
        ).mappings().all()
        venues = [VenueSummary.model_validate(dict(r)) for r in rows]
        return venues, PageMeta.build(total, pagination.limit, pagination.offset, len(venues))

    def get_venue(self, venue_id: int) -> VenueIntelligence:
        row = self.db.execute(
            text(
                """
                SELECT v.venue_id, v.venue_name, v.city, v.country,
                       s.matches_hosted, s.first_season, s.last_season,
                       s.avg_first_innings_score, s.highest_first_innings_score,
                       s.highest_successful_chase, s.lowest_defended_total,
                       s.chase_win_pct, s.bat_first_win_pct,
                       s.toss_win_to_match_win_pct, s.spin_economy,
                       s.pace_economy, s.spin_friendliness
                FROM venues v
                LEFT JOIN mv_venue_summary s ON s.venue_id = v.venue_id
                WHERE v.venue_id = :vid
                """
            ),
            {"vid": venue_id},
        ).mappings().first()
        if row is None:
            raise NotFoundError("Venue", venue_id)
        return VenueIntelligence.model_validate(dict(row))


class SeasonService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_seasons(self) -> list[SeasonSummary]:
        rows = self.db.execute(
            text(
                "SELECT season_year, label, start_date, end_date, num_matches "
                "FROM seasons ORDER BY season_year DESC"
            )
        ).mappings().all()
        return [SeasonSummary.model_validate(dict(r)) for r in rows]

    def get_season(self, season_year: int) -> SeasonDetail:
        base = self.db.execute(
            text(
                "SELECT season_year, label, start_date, end_date, num_matches "
                "FROM seasons WHERE season_year = :yr"
            ),
            {"yr": season_year},
        ).mappings().first()
        if base is None:
            raise NotFoundError("Season", season_year)

        top_batters = self.db.execute(
            text(
                """
                SELECT p.player_id, p.player_name, sb.runs AS value,
                       sb.strike_rate AS secondary
                FROM mv_player_season_batting sb
                JOIN players p ON p.player_id = sb.player_id
                WHERE sb.season_year = :yr
                ORDER BY sb.runs DESC LIMIT 10
                """
            ),
            {"yr": season_year},
        ).mappings().all()

        top_bowlers = self.db.execute(
            text(
                """
                SELECT p.player_id, p.player_name, sbo.wickets AS value,
                       sbo.economy AS secondary
                FROM mv_player_season_bowling sbo
                JOIN players p ON p.player_id = sbo.player_id
                WHERE sbo.season_year = :yr
                ORDER BY sbo.wickets DESC, sbo.economy ASC LIMIT 10
                """
            ),
            {"yr": season_year},
        ).mappings().all()

        batters = [SeasonLeader.model_validate(dict(r)) for r in top_batters]
        bowlers = [SeasonLeader.model_validate(dict(r)) for r in top_bowlers]

        return SeasonDetail(
            **dict(base),
            orange_cap=batters[0] if batters else None,
            purple_cap=bowlers[0] if bowlers else None,
            top_run_scorers=batters,
            top_wicket_takers=bowlers,
        )
