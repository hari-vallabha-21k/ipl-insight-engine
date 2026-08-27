"""Player endpoints: list, profile, leaderboards."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import Pagination, SortParams, make_sort_dependency, pagination_params
from app.db.session import get_db
from app.schemas.analytics import Leaderboard
from app.schemas.common import Page
from app.schemas.domain import PlayerDetail, PlayerSummary
from app.services.player_service import PLAYER_SORT_COLUMNS, PlayerService
from sqlalchemy.orm import Session

router = APIRouter(prefix="/players", tags=["players"])

_sort = make_sort_dependency(PLAYER_SORT_COLUMNS, default="runs")


def get_service(db: Annotated[Session, Depends(get_db)]) -> PlayerService:
    return PlayerService(db)


ServiceDep = Annotated[PlayerService, Depends(get_service)]


@router.get("", response_model=Page[PlayerSummary], summary="List and search players")
def list_players(
    service: ServiceDep,
    pagination: Annotated[Pagination, Depends(pagination_params)],
    sort: Annotated[SortParams, Depends(_sort)],
    search: Annotated[str | None, Query(description="Case-insensitive name filter.")] = None,
    role: Annotated[str | None, Query(description="Filter by derived primary role.")] = None,
    season: Annotated[int | None, Query(description="Only players active that season.")] = None,
) -> Page[PlayerSummary]:
    players, meta = service.list_players(
        pagination, sort, search=search, role=role, season=season
    )
    return Page(data=players, meta=meta)


@router.get("/leaderboard", response_model=Leaderboard, summary="Player leaderboard for a metric")
def leaderboard(
    service: ServiceDep,
    metric: Annotated[str, Query(description="e.g. runs, wickets, strike_rate, economy.")] = "runs",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    season: Annotated[int | None, Query()] = None,
) -> Leaderboard:
    return service.leaderboard(metric, limit=limit, season=season)


@router.get("/{player_id}", response_model=PlayerDetail, summary="Full player profile")
def get_player(
    service: ServiceDep,
    player_id: Annotated[int, Path(ge=1)],
) -> PlayerDetail:
    return service.get_player(player_id)
