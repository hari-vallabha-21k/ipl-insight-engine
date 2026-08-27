"""Schemas for the AI insight endpoints."""

from __future__ import annotations

from app.schemas.common import ORMModel


class InsightResponse(ORMModel):
    kind: str
    subject: str
    narrative: str
    provider: str
    grounded: bool
    facts: list[str]


class InsightStatus(ORMModel):
    provider: str
    ai_enabled: bool
    note: str
