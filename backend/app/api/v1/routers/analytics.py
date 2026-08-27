"""Analytics endpoints: momentum, win probability, comparison."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import ModelRegistry, get_model_registry
from app.db.session import get_db
from app.schemas.analytics import (
    HeadToHeadComparison,
    MatchMomentum,
    WinProbabilityState,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"])


def get_service(
    db: Annotated[Session, Depends(get_db)],
    models: Annotated[ModelRegistry, Depends(get_model_registry)],
) -> AnalyticsService:
    return AnalyticsService(db, models)


ServiceDep = Annotated[AnalyticsService, Depends(get_service)]


@router.get("/matches/{match_id}/momentum", response_model=MatchMomentum,
            summary="Ball-by-ball momentum, pressure, win probability and partnerships")
def match_momentum(service: ServiceDep, match_id: Annotated[int, Path(ge=1)]) -> MatchMomentum:
    return service.match_momentum(match_id)


@router.get("/win-probability", response_model=WinProbabilityState,
            summary="Win probability for a hypothetical chase state")
def win_probability(
    service: ServiceDep,
    balls_remaining: Annotated[int, Query(ge=1, le=120)],
    wickets_in_hand: Annotated[int, Query(ge=1, le=10)],
    runs_required: Annotated[int, Query(ge=1)],
) -> WinProbabilityState:
    return service.win_probability_state(
        balls_remaining=balls_remaining,
        wickets_in_hand=wickets_in_hand,
        runs_required=runs_required,
    )


@router.get("/compare", response_model=HeadToHeadComparison,
            summary="Head-to-head comparison of two players")
def compare(
    service: ServiceDep,
    player_a: Annotated[int, Query(ge=1)],
    player_b: Annotated[int, Query(ge=1)],
) -> HeadToHeadComparison:
    return service.compare_players(player_a, player_b)
