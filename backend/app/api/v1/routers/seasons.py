"""Season endpoints: list and explorer."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.domain import SeasonDetail, SeasonSummary
from app.services.reference_service import SeasonService

router = APIRouter(prefix="/seasons", tags=["seasons"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> SeasonService:
    return SeasonService(db)


ServiceDep = Annotated[SeasonService, Depends(get_service)]


@router.get("", response_model=list[SeasonSummary], summary="List all seasons")
def list_seasons(service: ServiceDep) -> list[SeasonSummary]:
    return service.list_seasons()


@router.get("/{season_year}", response_model=SeasonDetail, summary="Season explorer")
def get_season(service: ServiceDep, season_year: Annotated[int, Path(ge=2007, le=2100)]) -> SeasonDetail:
    return service.get_season(season_year)
