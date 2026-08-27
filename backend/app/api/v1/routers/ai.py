"""AI insight endpoints.

Generated narratives grounded in computed analytics. The provider is resolved
from configuration -- a deterministic template by default, Gemini when a key is
present -- so these endpoints behave identically with or without external AI,
only the phrasing changes.
"""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.ai.provider import get_insight_provider
from app.db.session import get_db
from app.schemas.ai import InsightResponse, InsightStatus
from app.services.ai_service import AIService

router = APIRouter(prefix="/ai", tags=["ai"])


def get_service(db: Annotated[Session, Depends(get_db)]) -> AIService:
    return AIService(db)


ServiceDep = Annotated[AIService, Depends(get_service)]


@router.get("/status", response_model=InsightStatus, summary="Which insight provider is active")
def status() -> InsightStatus:
    provider = get_insight_provider()
    ai_enabled = provider.name == "gemini"
    return InsightStatus(
        provider=provider.name,
        ai_enabled=ai_enabled,
        note=(
            "Gemini is generating narratives."
            if ai_enabled
            else "Using the built-in template generator. Set GEMINI_API_KEY to enable Gemini."
        ),
    )


@router.get("/matches/{match_id}/report", response_model=InsightResponse,
            summary="Narrative match report")
def match_report(service: ServiceDep, match_id: Annotated[int, Path(ge=1)]) -> InsightResponse:
    return service.match_report(match_id)


@router.get("/players/{player_id}/scouting", response_model=InsightResponse,
            summary="Scouting note for a player")
def player_scouting(service: ServiceDep, player_id: Annotated[int, Path(ge=1)]) -> InsightResponse:
    return service.player_scouting(player_id)


@router.get("/teams/{team_id}/form", response_model=InsightResponse,
            summary="Form narrative for a team")
def team_form(service: ServiceDep, team_id: Annotated[int, Path(ge=1)]) -> InsightResponse:
    return service.team_form(team_id)
