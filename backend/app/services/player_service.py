"""Player service: profiles, stat rollups, advanced metrics, leaderboards.

The service owns all query construction and the mapping from row to schema. It
reads the materialized views for the aggregate stats (fast, precomputed) and the
analytics engine for the advanced metrics. Routers call these methods and return
their results unchanged.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Pagination, SortParams
from app.core.exceptions import NotFoundError
from app.schemas.analytics import Leaderboard, LeaderboardEntry
from app.schemas.common import PageMeta
from app.schemas.domain import (
    BattingCareer,
    BattingSeason,
    BowlingCareer,
    BowlingSeason,
    PlayerAdvanced,
    PlayerDetail,
    PlayerSummary,
)

# Sortable columns for the player list, whitelisted against injection.
PLAYER_SORT_COLUMNS = {"player_name", "runs", "wickets", "first_season", "last_season"}

# Leaderboard definitions: metric key -> (view, value column, label, qualifier
# predicate, higher-is-better). Centralised so a new leaderboard is one row.
LEADERBOARD_SPECS: dict[str, dict[str, Any]] = {
    "runs": {
        "view": "mv_player_career_batting", "column": "runs", "label": "Most Runs",
        "qualifier": None, "min_expr": None, "asc": False,
    },
    "wickets": {
        "view": "mv_player_career_bowling", "column": "wickets", "label": "Most Wickets",
        "qualifier": None, "min_expr": None, "asc": False,
    },
    "batting_average": {
        "view": "mv_player_career_batting", "column": "batting_average",
        "label": "Best Batting Average", "qualifier": "≥ 200 balls faced",
        "min_expr": "balls_faced >= 200", "asc": False,
    },
    "strike_rate": {
        "view": "mv_player_career_batting", "column": "strike_rate",
        "label": "Best Strike Rate", "qualifier": "≥ 200 balls faced",
        "min_expr": "balls_faced >= 200", "asc": False,
    },
    "economy": {
        "view": "mv_player_career_bowling", "column": "economy",
        "label": "Best Economy", "qualifier": "≥ 240 balls bowled",
        "min_expr": "balls_bowled >= 240", "asc": True,
    },
    "bowling_average": {
        "view": "mv_player_career_bowling", "column": "bowling_average",
        "label": "Best Bowling Average", "qualifier": "≥ 240 balls bowled",
        "min_expr": "balls_bowled >= 240 AND wickets > 0", "asc": True,
    },
    "sixes": {
        "view": "mv_player_career_batting", "column": "sixes", "label": "Most Sixes",
        "qualifier": None, "min_expr": None, "asc": False,
    },
}


class PlayerService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --------------------------------------------------------------- listing
    def list_players(
        self,
        pagination: Pagination,
        sort: SortParams,
        *,
        search: str | None = None,
        role: str | None = None,
        season: int | None = None,
    ) -> tuple[list[PlayerSummary], PageMeta]:
        # Sort keys that live on the batting/bowling views need those joins.
        order_column = {
            "runs": "COALESCE(b.runs, 0)",
            "wickets": "COALESCE(w.wickets, 0)",
        }.get(sort.sort_by or "player_name", f"p.{sort.sort_by}")
        direction = "DESC" if sort.descending else "ASC"

        where = ["1 = 1"]
        params: dict[str, Any] = {}
        if search:
            where.append("p.player_name ILIKE :search")
            params["search"] = f"%{search}%"
        if role:
            where.append("p.primary_role = :role")
            params["role"] = role
        if season is not None:
            where.append(
                "EXISTS (SELECT 1 FROM mv_player_season_batting sb "
                "WHERE sb.player_id = p.player_id AND sb.season_year = :season "
                "UNION ALL SELECT 1 FROM mv_player_season_bowling sbo "
                "WHERE sbo.player_id = p.player_id AND sbo.season_year = :season)"
            )
            params["season"] = season
        clause = " AND ".join(where)

        total = self.db.execute(
            text(f"SELECT COUNT(*) FROM players p WHERE {clause}"), params
        ).scalar_one()

        rows = self.db.execute(
            text(
                f"""
                SELECT p.player_id, p.player_name, p.display_name,
                       p.primary_role::text AS primary_role,
                       p.batting_hand::text AS batting_hand,
                       p.bowling_style::text AS bowling_style,
                       p.country, p.first_season, p.last_season
                FROM players p
                LEFT JOIN mv_player_career_batting b ON b.player_id = p.player_id
                LEFT JOIN mv_player_career_bowling w ON w.player_id = p.player_id
                WHERE {clause}
                ORDER BY {order_column} {direction}, p.player_name ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": pagination.limit, "offset": pagination.offset},
        ).mappings().all()

        players = [PlayerSummary.model_validate(dict(r)) for r in rows]
        meta = PageMeta.build(total, pagination.limit, pagination.offset, len(players))
        return players, meta

    # --------------------------------------------------------------- profile
    def get_player(self, player_id: int) -> PlayerDetail:
        base = self.db.execute(
            text(
                """
                SELECT player_id, player_name, display_name,
                       primary_role::text AS primary_role,
                       batting_hand::text AS batting_hand,
                       bowling_style::text AS bowling_style,
                       country, first_season, last_season
                FROM players WHERE player_id = :pid
                """
            ),
            {"pid": player_id},
        ).mappings().first()
        if base is None:
            raise NotFoundError("Player", player_id)

        batting = self.db.execute(
            text("SELECT * FROM mv_player_career_batting WHERE player_id = :pid"),
            {"pid": player_id},
        ).mappings().first()
        bowling = self.db.execute(
            text("SELECT * FROM mv_player_career_bowling WHERE player_id = :pid"),
            {"pid": player_id},
        ).mappings().first()

        batting_seasons = self.db.execute(
            text(
                "SELECT * FROM mv_player_season_batting WHERE player_id = :pid "
                "ORDER BY season_year"
            ),
            {"pid": player_id},
        ).mappings().all()
        bowling_seasons = self.db.execute(
            text(
                "SELECT * FROM mv_player_season_bowling WHERE player_id = :pid "
                "ORDER BY season_year"
            ),
            {"pid": player_id},
        ).mappings().all()

        return PlayerDetail(
            **dict(base),
            batting=BattingCareer.model_validate(dict(batting)) if batting else BattingCareer(),
            bowling=BowlingCareer.model_validate(dict(bowling)) if bowling else BowlingCareer(),
            batting_by_season=[BattingSeason.model_validate(dict(r)) for r in batting_seasons],
            bowling_by_season=[BowlingSeason.model_validate(dict(r)) for r in bowling_seasons],
            advanced=self._advanced_metrics(player_id),
        )

    def _advanced_metrics(self, player_id: int) -> PlayerAdvanced:
        """Advanced metrics are precomputed into a table by the analytics refresh.

        Read from ``player_advanced_metrics`` when present; if the analytics
        engine has not populated it, every field is null rather than an error --
        the profile still renders.
        """
        exists = self.db.execute(
            text("SELECT to_regclass('player_advanced_metrics') IS NOT NULL")
        ).scalar()
        if not exists:
            return PlayerAdvanced()
        row = self.db.execute(
            text("SELECT * FROM player_advanced_metrics WHERE player_id = :pid"),
            {"pid": player_id},
        ).mappings().first()
        return PlayerAdvanced.model_validate(dict(row)) if row else PlayerAdvanced()

    # ----------------------------------------------------------- leaderboard
    def leaderboard(
        self, metric: str, *, limit: int = 10, season: int | None = None
    ) -> Leaderboard:
        spec = LEADERBOARD_SPECS.get(metric)
        if spec is None:
            raise NotFoundError("Leaderboard metric", metric)

        # Season leaderboards read the per-season views; the qualifier columns
        # exist on both career and season views so the min_expr transfers.
        if season is not None and metric in {"runs", "wickets", "sixes"}:
            view = (
                "mv_player_season_batting"
                if spec["view"].endswith("batting")
                else "mv_player_season_bowling"
            )
            season_clause = "AND v.season_year = :season"
        else:
            view = spec["view"]
            season_clause = ""

        min_clause = f"AND {spec['min_expr']}" if spec["min_expr"] else ""
        direction = "ASC" if spec["asc"] else "DESC"
        matches_col = (
            "v.matches_played" if "batting" in view and "season" not in view
            else "v.matches_bowled" if "bowling" in view and "season" not in view
            else "NULL"
        )

        rows = self.db.execute(
            text(
                f"""
                SELECT p.player_id, p.player_name,
                       v.{spec['column']} AS value,
                       {matches_col} AS matches
                FROM {view} v
                JOIN players p ON p.player_id = v.player_id
                WHERE v.{spec['column']} IS NOT NULL {min_clause} {season_clause}
                ORDER BY v.{spec['column']} {direction}
                LIMIT :limit
                """
            ),
            {"limit": limit, "season": season},
        ).mappings().all()

        entries = [
            LeaderboardEntry(
                rank=i + 1,
                player_id=r["player_id"],
                player_name=r["player_name"],
                value=float(r["value"]),
                matches=r["matches"],
            )
            for i, r in enumerate(rows)
        ]
        return Leaderboard(
            metric=metric,
            label=spec["label"],
            qualifier=spec["qualifier"],
            season_year=season,
            entries=entries,
        )
