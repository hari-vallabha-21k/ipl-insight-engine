"""Team endpoints: list, detail, head-to-head."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.domain import HeadToHeadRecord, TeamDetail, TeamSummary
from app.services.reference_service import TeamService

router = APIRouter(prefix="/teams", tags=["teams"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> TeamService:
    return TeamService(db)


ServiceDep = Annotated[TeamService, Depends(get_service)]


@router.get("", response_model=list[TeamSummary], summary="List all franchises")
def list_teams(
    service: ServiceDep,
    active_only: Annotated[bool, Query(description="Exclude defunct franchises.")] = False,
) -> list[TeamSummary]:
    return service.list_teams(active_only=active_only)


@router.get("/{team_id}", response_model=TeamDetail, summary="Team detail with season history")
def get_team(service: ServiceDep, team_id: Annotated[int, Path(ge=1)]) -> TeamDetail:
    return service.get_team(team_id)


@router.get("/{team_id}/head-to-head", response_model=list[HeadToHeadRecord],
            summary="Record against every opponent")
def head_to_head(service: ServiceDep, team_id: Annotated[int, Path(ge=1)]) -> list[HeadToHeadRecord]:
    return service.head_to_head(team_id)
