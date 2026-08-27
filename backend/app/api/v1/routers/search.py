"""Global search endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.analytics import SearchResponse
from app.services.match_service import SearchService

router = APIRouter(prefix="/search", tags=["search"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> SearchService:
    return SearchService(db)


@router.get("", response_model=SearchResponse, summary="Search players, teams, venues, seasons")
def search(
    service: Annotated[SearchService, Depends(get_service)],
    q: Annotated[str, Query(min_length=1, description="Search query.")],
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> SearchResponse:
    return service.search(q, limit=limit)
