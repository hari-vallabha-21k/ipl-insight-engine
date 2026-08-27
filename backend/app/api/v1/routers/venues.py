"""Venue endpoints: list and intelligence."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import Pagination, pagination_params
from app.db.session import get_db
from app.schemas.common import Page
from app.schemas.domain import VenueIntelligence, VenueSummary
from app.services.reference_service import VenueService

router = APIRouter(prefix="/venues", tags=["venues"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> VenueService:
    return VenueService(db)


ServiceDep = Annotated[VenueService, Depends(get_service)]


@router.get("", response_model=Page[VenueSummary], summary="List and search venues")
def list_venues(
    service: ServiceDep,
    pagination: Annotated[Pagination, Depends(pagination_params)],
    search: Annotated[str | None, Query()] = None,
) -> Page[VenueSummary]:
    venues, meta = service.list_venues(pagination, search=search)
    return Page(data=venues, meta=meta)


@router.get("/{venue_id}", response_model=VenueIntelligence, summary="Venue intelligence")
def get_venue(service: ServiceDep, venue_id: Annotated[int, Path(ge=1)]) -> VenueIntelligence:
    return service.get_venue(venue_id)
