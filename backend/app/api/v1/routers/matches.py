"""Match endpoints: list and detail."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import Pagination, pagination_params
from app.db.session import get_db
from app.schemas.common import Page
from app.schemas.domain import MatchDetail, MatchSummary
from app.services.match_service import MatchService

router = APIRouter(prefix="/matches", tags=["matches"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> MatchService:
    return MatchService(db)


ServiceDep = Annotated[MatchService, Depends(get_service)]


@router.get("", response_model=Page[MatchSummary], summary="List and filter matches")
def list_matches(
    service: ServiceDep,
    pagination: Annotated[Pagination, Depends(pagination_params)],
    season: Annotated[int | None, Query()] = None,
    team_id: Annotated[int | None, Query()] = None,
    venue_id: Annotated[int | None, Query()] = None,
) -> Page[MatchSummary]:
    matches, meta = service.list_matches(
        pagination, season=season, team_id=team_id, venue_id=venue_id
    )
    return Page(data=matches, meta=meta)


@router.get("/{match_id}", response_model=MatchDetail, summary="Match scorecard")
def get_match(service: ServiceDep, match_id: Annotated[int, Path(ge=1)]) -> MatchDetail:
    return service.get_match(match_id)
