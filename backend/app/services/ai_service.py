"""AI service: wire the insight builder to the configured provider.

Thin by design. It builds grounded facts (which may hit the database and the
analytics engine), then asks whichever provider is configured to phrase them,
and returns both the narrative and the underlying facts so a client can show the
receipts behind the prose.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.ai.insights import InsightBuilder
from app.ai.provider import InsightProvider, get_insight_provider
from app.schemas.ai import InsightResponse


class AIService:
    def __init__(self, db: Session, provider: InsightProvider | None = None) -> None:
        self.builder = InsightBuilder(db)
        self.provider = provider or get_insight_provider()

    def _render(self, request) -> InsightResponse:
        result = self.provider.generate(request)
        return InsightResponse(
            kind=request.kind,
            subject=request.subject,
            narrative=result.text,
            provider=result.provider,
            grounded=result.grounded,
            facts=request.facts,
        )

    def match_report(self, match_id: int) -> InsightResponse:
        return self._render(self.builder.match_report(match_id))

    def player_scouting(self, player_id: int) -> InsightResponse:
        return self._render(self.builder.player_scouting(player_id))

    def team_form(self, team_id: int) -> InsightResponse:
        return self._render(self.builder.team_form(team_id))
