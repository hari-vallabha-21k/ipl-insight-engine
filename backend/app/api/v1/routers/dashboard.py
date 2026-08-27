"""Dashboard endpoints: KPIs and timeline."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.match_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> DashboardService:
    return DashboardService(db)


ServiceDep = Annotated[DashboardService, Depends(get_service)]


@router.get("/kpis", summary="Top-level platform KPIs")
def kpis(service: ServiceDep) -> dict[str, Any]:
    return service.kpis()


@router.get("/timeline", summary="Per-season aggregate timeline")
def timeline(service: ServiceDep) -> list[dict[str, Any]]:
    return service.season_timeline()
