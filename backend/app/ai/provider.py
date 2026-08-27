"""LLM provider abstraction for narrative generation.

The insight layer never lets a model invent numbers. Every figure in a generated
narrative is computed by the analytics engine and passed to the provider as
structured facts; the model's only job is to phrase those facts fluently. This is
the design decision that makes an "AI feature" trustworthy in an analytics
product -- the model is a writer, not a source of truth.

Providers are swappable behind one interface:

- ``TemplateProvider`` needs no external service. It turns the same structured
  facts into clean, deterministic prose. It is the default so the feature works
  out of the box, in this sandbox, and in any deployment without an API key.
- ``GeminiProvider`` calls Google's Generative Language API when
  ``GEMINI_API_KEY`` is set, using the structured facts as grounding and a strict
  instruction not to introduce numbers of its own. If the call fails for any
  reason it falls back to the template output rather than erroring, so enabling
  AI can only improve phrasing, never break the endpoint.

The selection is by configuration, resolved once in ``get_insight_provider``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class InsightRequest:
    """The grounding for one narrative: a kind, a headline, and the facts.

    ``facts`` is an ordered list of already-formatted, already-true statements.
    ``numbers`` carries the raw figures the template stitches together. Keeping
    them structured (rather than pre-rendered prose) lets the LLM reorder and
    connect them while still being forbidden from inventing new ones.
    """

    kind: str
    subject: str
    facts: list[str]
    numbers: dict[str, Any]
    tone: str = "analytical"


@dataclass
class InsightResponse:
    text: str
    provider: str
    grounded: bool = True


class InsightProvider(Protocol):
    name: str

    def generate(self, request: InsightRequest) -> InsightResponse: ...


# --------------------------------------------------------------------------- #
# Template provider (default, no external dependency)
# --------------------------------------------------------------------------- #


# Words that commonly begin a grounded fact and are NOT proper nouns; anything
# else starting with a capital is treated as a proper noun (a team or player
# name) and its capitalisation is preserved after a connective.
_COMMON_LEADS = {
    "they", "their", "a", "an", "the", "with", "form", "scoring", "this", "these",
}


def _starts_with_proper_noun(fact: str) -> bool:
    first = fact.split(" ", 1)[0].strip(",.")
    if not first:
        return False
    if first.lower() in _COMMON_LEADS:
        return False
    return first[0].isupper()


class TemplateProvider:
    """Deterministic narrative from structured facts.

    Produces a short paragraph by joining the pre-computed factual sentences with
    light connective tissue. Because the facts are already true and already
    formatted, the output is always correct; it simply reads less like an LLM and
    more like a terse analyst's note -- which for many users is preferable.
    """

    name = "template"

    # Sentence-initial connectives that read naturally before a capitalised
    # clause, so proper nouns are never lower-cased and subject-verb agreement in
    # the source facts is preserved verbatim.
    _CONNECTIVES = ["", "", "Notably, ", "On top of that, ", "Beyond that, ", "Finally, "]

    def generate(self, request: InsightRequest) -> InsightResponse:
        facts = [f.strip().rstrip(".") for f in request.facts if f.strip()]
        if not facts:
            return InsightResponse("No notable patterns to report.", self.name)

        parts: list[str] = []
        for i, fact in enumerate(facts):
            clause = fact[0].upper() + fact[1:]
            if i == 0:
                parts.append(clause + ".")
            else:
                lead = self._CONNECTIVES[i] if i < len(self._CONNECTIVES) else "Also, "
                # After a connective the clause keeps its own capitalisation only
                # when it begins with a proper noun; otherwise lower the first
                # word so "Notably, they..." reads correctly rather than
                # "Notably, They...".
                if lead and not _starts_with_proper_noun(fact):
                    clause = fact[0].lower() + fact[1:]
                parts.append(lead + clause + ".")

        return InsightResponse(" ".join(parts), self.name)


# --------------------------------------------------------------------------- #
# Gemini provider (optional, used when GEMINI_API_KEY is present)
# --------------------------------------------------------------------------- #

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)

SYSTEM_INSTRUCTION = (
    "You are a concise cricket analyst writing for a data-literate audience. "
    "You will be given a set of TRUE, pre-computed facts and figures about an "
    "IPL match, player, or team. Write 2-4 sentences of natural, insightful "
    "commentary that connects these facts into a narrative. Absolute rules: use "
    "ONLY the numbers provided -- never invent, estimate, or extrapolate a "
    "figure; do not contradict any fact; do not add praise or filler. If the "
    "facts are sparse, write less. Return prose only, no lists or headings."
)


class GeminiProvider:
    """Calls Gemini with the facts as grounding; falls back to template on error."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash", timeout: float = 8.0) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout
        self._fallback = TemplateProvider()

    def generate(self, request: InsightRequest) -> InsightResponse:
        try:
            import httpx
        except ImportError:
            logger.warning("httpx unavailable; using template provider")
            return self._fallback.generate(request)

        prompt = self._build_prompt(request)
        payload = {
            "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 220},
        }
        url = GEMINI_ENDPOINT.format(model=self._model)

        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(
                    url, params={"key": self._api_key}, json=payload
                )
                response.raise_for_status()
                data = response.json()
            text = self._extract_text(data)
            if not text:
                raise ValueError("empty completion")
            return InsightResponse(text.strip(), self.name)
        except Exception as exc:
            # A failed AI call must never break the endpoint -- degrade to the
            # deterministic template and log the reason.
            logger.warning(
                "gemini call failed; falling back to template",
                extra={"error": str(exc), "kind": request.kind},
            )
            fallback = self._fallback.generate(request)
            return InsightResponse(fallback.text, provider="template_fallback")

    def _build_prompt(self, request: InsightRequest) -> str:
        lines = [
            f"Subject: {request.subject}",
            f"Type: {request.kind}",
            "",
            "Facts (all true, use only these):",
        ]
        lines.extend(f"- {fact}" for fact in request.facts)
        if request.numbers:
            lines.append("")
            lines.append("Figures (JSON, use only these numbers):")
            lines.append(json.dumps(request.numbers, default=str))
        return "\n".join(lines)

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str:
        candidates = data.get("candidates", [])
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(part.get("text", "") for part in parts)


# --------------------------------------------------------------------------- #
# Selection
# --------------------------------------------------------------------------- #

_provider_singleton: InsightProvider | None = None


def get_insight_provider() -> InsightProvider:
    """Resolve the configured provider once.

    Gemini is used only when a key is present; otherwise the template provider is
    returned. This is what lets the exact same endpoint run with zero config in
    development and with real AI in production by setting one environment
    variable.
    """
    global _provider_singleton
    if _provider_singleton is not None:
        return _provider_singleton

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        model = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")
        _provider_singleton = GeminiProvider(api_key, model=model)
        logger.info("insight provider: gemini", extra={"model": model})
    else:
        _provider_singleton = TemplateProvider()
        logger.info("insight provider: template (no GEMINI_API_KEY set)")

    return _provider_singleton


def reset_provider_cache() -> None:
    """Test hook to force re-resolution after changing the environment."""
    global _provider_singleton
    _provider_singleton = None
