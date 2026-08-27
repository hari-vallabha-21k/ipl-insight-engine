"""Match, dashboard and search services."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Pagination
from app.core.exceptions import NotFoundError
from app.schemas.analytics import SearchResponse, SearchResult
from app.schemas.common import PageMeta
from app.schemas.domain import InningsScore, MatchDetail, MatchSummary


class MatchService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_matches(
        self,
        pagination: Pagination,
        *,
        season: int | None = None,
        team_id: int | None = None,
        venue_id: int | None = None,
    ) -> tuple[list[MatchSummary], PageMeta]:
        where, params = ["1 = 1"], {}
        if season is not None:
            where.append("m.season_year = :season")
            params["season"] = season
        if team_id is not None:
            where.append("(m.team1_id = :team OR m.team2_id = :team)")
            params["team"] = team_id
        if venue_id is not None:
            where.append("m.venue_id = :venue")
            params["venue"] = venue_id
        clause = " AND ".join(where)

        total = self.db.execute(
            text(f"SELECT COUNT(*) FROM matches m WHERE {clause}"), params
        ).scalar_one()

        rows = self.db.execute(
            text(
                f"""
                SELECT m.match_id, m.season_year, m.match_date, m.stage::text AS stage,
                       m.venue_id, v.venue_name, m.city,
                       m.team1_id, t1.team_name AS team1_name,
                       m.team2_id, t2.team_name AS team2_name,
                       m.winner_id, tw.team_name AS winner_name,
                       m.result_type::text AS result_type, m.result_margin,
                       m.is_super_over
                FROM matches m
                JOIN venues v ON v.venue_id = m.venue_id
                JOIN teams t1 ON t1.team_id = m.team1_id
                JOIN teams t2 ON t2.team_id = m.team2_id
                LEFT JOIN teams tw ON tw.team_id = m.winner_id
                WHERE {clause}
                ORDER BY m.match_date DESC, m.match_id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": pagination.limit, "offset": pagination.offset},
        ).mappings().all()

        matches = [MatchSummary.model_validate(dict(r)) for r in rows]
        return matches, PageMeta.build(total, pagination.limit, pagination.offset, len(matches))

    def get_match(self, match_id: int) -> MatchDetail:
        base = self.db.execute(
            text(
                """
                SELECT m.match_id, m.season_year, m.match_date, m.stage::text AS stage,
                       m.venue_id, v.venue_name, m.city,
                       m.team1_id, t1.team_name AS team1_name,
                       m.team2_id, t2.team_name AS team2_name,
                       m.winner_id, tw.team_name AS winner_name,
                       m.result_type::text AS result_type, m.result_margin,
                       m.is_super_over,
                       m.toss_winner_id, tt.team_name AS toss_winner_name,
                       m.toss_decision::text AS toss_decision,
                       m.player_of_match_id, pom.player_name AS player_of_match_name,
                       m.target_runs, m.applied_dls
                FROM matches m
                JOIN venues v ON v.venue_id = m.venue_id
                JOIN teams t1 ON t1.team_id = m.team1_id
                JOIN teams t2 ON t2.team_id = m.team2_id
                LEFT JOIN teams tw ON tw.team_id = m.winner_id
                LEFT JOIN teams tt ON tt.team_id = m.toss_winner_id
                LEFT JOIN players pom ON pom.player_id = m.player_of_match_id
                WHERE m.match_id = :mid
                """
            ),
            {"mid": match_id},
        ).mappings().first()
        if base is None:
            raise NotFoundError("Match", match_id)

        innings_rows = self.db.execute(
            text(
                """
                SELECT i.innings_id, i.innings_no, i.batting_team_id,
                       bt.team_name AS batting_team_name, i.total_runs,
                       i.total_wickets, i.legal_balls, i.powerplay_runs,
                       i.death_runs, i.boundary_fours, i.boundary_sixes
                FROM innings i
                JOIN teams bt ON bt.team_id = i.batting_team_id
                WHERE i.match_id = :mid
                ORDER BY i.innings_no
                """
            ),
            {"mid": match_id},
        ).mappings().all()

        innings = [
            InningsScore(
                innings_id=r["innings_id"],
                innings_no=r["innings_no"],
                batting_team_id=r["batting_team_id"],
                batting_team_name=r["batting_team_name"],
                total_runs=r["total_runs"],
                total_wickets=r["total_wickets"],
                legal_balls=r["legal_balls"],
                overs=f"{r['legal_balls'] // 6}.{r['legal_balls'] % 6}",
                run_rate=round(r["total_runs"] * 6 / r["legal_balls"], 2) if r["legal_balls"] else 0.0,
                powerplay_runs=r["powerplay_runs"],
                death_runs=r["death_runs"],
                boundary_fours=r["boundary_fours"],
                boundary_sixes=r["boundary_sixes"],
            )
            for r in innings_rows
        ]
        return MatchDetail(**dict(base), innings=innings)


class DashboardService:
    """Top-level KPIs. Cached at the router because these change only on reload."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def kpis(self) -> dict[str, Any]:
        row = self.db.execute(
            text(
                """
                SELECT
                    (SELECT COUNT(*) FROM matches)                       AS total_matches,
                    (SELECT COUNT(*) FROM players)                       AS total_players,
                    (SELECT COUNT(*) FROM teams)                         AS total_teams,
                    (SELECT COUNT(*) FROM venues)                        AS total_venues,
                    (SELECT COUNT(DISTINCT season_year) FROM seasons)    AS total_seasons,
                    (SELECT SUM(total_runs) FROM deliveries)             AS total_runs,
                    (SELECT COUNT(*) FROM wickets)                       AS total_wickets,
                    (SELECT COUNT(*) FROM deliveries
                       WHERE is_boundary_four OR is_boundary_six)        AS total_boundaries,
                    (SELECT MAX(total_runs) FROM innings
                       WHERE NOT is_super_over)                          AS highest_team_score,
                    (SELECT ROUND(AVG(total_runs), 1) FROM innings
                       WHERE innings_no = 1 AND NOT is_super_over)       AS avg_first_innings_score
                """
            )
        ).mappings().first()

        chase_success = self.db.execute(
            text(
                """
                SELECT ROUND(100.0 * COUNT(*) FILTER (
                           WHERE i.batting_team_id = m.winner_id)::numeric
                       / NULLIF(COUNT(*) FILTER (
                           WHERE m.result_type <> 'no_result'), 0), 1) AS chase_success_pct
                FROM innings i JOIN matches m ON m.match_id = i.match_id
                WHERE i.innings_no = 2 AND NOT i.is_super_over
                """
            )
        ).scalar()

        result = dict(row)
        result["chase_success_pct"] = float(chase_success) if chase_success is not None else None
        result["total_runs"] = int(result["total_runs"] or 0)
        return result

    def season_timeline(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            text(
                """
                SELECT m.season_year,
                       COUNT(*) AS matches,
                       SUM(i.total_runs) AS runs,
                       ROUND(AVG(i.total_runs) FILTER (WHERE i.innings_no = 1), 1) AS avg_first_innings
                FROM matches m
                JOIN innings i ON i.match_id = m.match_id AND NOT i.is_super_over
                GROUP BY m.season_year ORDER BY m.season_year
                """
            )
        ).mappings().all()
        return [dict(r) for r in rows]


class SearchService:
    """Global search across players, teams, venues and seasons.

    Player search uses trigram similarity (the pg_trgm GIN index), which tolerates
    the misspellings proper-noun search inevitably receives -- "Dhoney" still
    finds Dhoni. Teams and venues are small enough that a substring match against
    their names and aliases is both sufficient and exact.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def search(self, query: str, *, limit: int = 10) -> SearchResponse:
        cleaned = query.strip()
        if not cleaned:
            return SearchResponse(query=query, results=[])

        results: list[SearchResult] = []

        player_rows = self.db.execute(
            text(
                """
                SELECT player_id, player_name, primary_role::text AS role,
                       similarity(player_name, :q) AS score
                FROM players
                WHERE player_name % :q OR player_name ILIKE :like
                ORDER BY score DESC, player_name ASC
                LIMIT :limit
                """
            ),
            {"q": cleaned, "like": f"%{cleaned}%", "limit": limit},
        ).mappings().all()
        results.extend(
            SearchResult(
                entity_type="player", entity_id=str(r["player_id"]),
                name=r["player_name"], subtitle=r["role"].replace("_", " ").title(),
                score=round(float(r["score"] or 0), 3),
            )
            for r in player_rows
        )

        team_rows = self.db.execute(
            text(
                """
                SELECT DISTINCT t.team_id, t.team_name, t.city
                FROM teams t
                LEFT JOIN team_aliases a ON a.team_id = t.team_id
                WHERE t.team_name ILIKE :like OR a.alias ILIKE :like
                       OR t.short_name ILIKE :like
                LIMIT :limit
                """
            ),
            {"like": f"%{cleaned}%", "limit": limit},
        ).mappings().all()
        results.extend(
            SearchResult(
                entity_type="team", entity_id=str(r["team_id"]),
                name=r["team_name"], subtitle=r["city"], score=0.9,
            )
            for r in team_rows
        )

        venue_rows = self.db.execute(
            text(
                """
                SELECT DISTINCT v.venue_id, v.venue_name, v.city
                FROM venues v
                LEFT JOIN venue_aliases a ON a.venue_id = v.venue_id
                WHERE v.venue_name ILIKE :like OR a.alias ILIKE :like
                LIMIT :limit
                """
            ),
            {"like": f"%{cleaned}%", "limit": limit},
        ).mappings().all()
        results.extend(
            SearchResult(
                entity_type="venue", entity_id=str(r["venue_id"]),
                name=r["venue_name"], subtitle=r["city"], score=0.85,
            )
            for r in venue_rows
        )

        if cleaned.isdigit():
            season = self.db.execute(
                text("SELECT season_year, label FROM seasons WHERE season_year = :yr"),
                {"yr": int(cleaned)},
            ).mappings().first()
            if season:
                results.append(
                    SearchResult(
                        entity_type="season", entity_id=str(season["season_year"]),
                        name=f"IPL {season['label']}", subtitle="Season", score=1.0,
                    )
                )

        results.sort(key=lambda r: r.score, reverse=True)
        return SearchResponse(query=query, results=results[: limit * 2])
