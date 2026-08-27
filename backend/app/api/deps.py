"""FastAPI dependencies: pagination, sorting, and the analytics model registry.

These are the reusable request-shaped pieces every router pulls in. Keeping them
here rather than inline in each router means paging and sorting behave
identically across the API and are validated in exactly one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Query

from app.analytics.expected_runs import ExpectedRunsModel
from app.analytics.win_probability import (
    PlattCalibrator,
    WinProbabilityModel,
)
from app.analytics.logistic import LogisticRegression
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

import os
MODELS_DIR = Path(os.environ.get("MODELS_DIR", "models"))
DEFAULT_LIMIT = 25
MAX_LIMIT = 100


@dataclass(frozen=True)
class Pagination:
    limit: int
    offset: int


def pagination_params(
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Page size.")] = DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0, description="Row offset.")] = 0,
) -> Pagination:
    return Pagination(limit=limit, offset=offset)


PaginationDep = Annotated[Pagination, Depends(pagination_params)]


@dataclass(frozen=True)
class SortParams:
    sort_by: str | None
    descending: bool


def make_sort_dependency(allowed: set[str], default: str):
    """Build a sort dependency that only accepts a whitelisted set of columns.

    The whitelist is the entire point: sort columns are interpolated into SQL,
    so accepting an arbitrary string would be an injection vector. Each router
    declares exactly which columns are sortable.

    The nested function uses plain ``Query`` defaults rather than ``Annotated``
    metadata: this module enables ``from __future__ import annotations``, which
    stringifies annotations, and FastAPI cannot resolve an ``Annotated[...]``
    that has become a forward-reference string built from a closure variable.
    Plain defaults sidestep the resolution entirely.
    """

    description = f"Sort column. One of: {sorted(allowed)}"

    def _sort(
        sort_by: str = Query(default, description=description),
        order: str = Query("desc", pattern="^(asc|desc)$", description="asc or desc."),
    ) -> SortParams:
        column = sort_by if sort_by in allowed else default
        return SortParams(sort_by=column, descending=order == "desc")

    return _sort


# ---------------------------------------------------------------------------
# Analytics model registry
# ---------------------------------------------------------------------------


@dataclass
class ModelRegistry:
    """Lazily-loaded analytics artefacts, cached for the process lifetime.

    Loaded from JSON on first use rather than at import so the API boots even
    before training has been run -- the analytics endpoints then return a clean
    503 ("run the training step") instead of the whole app failing to start.
    """

    expected_runs: ExpectedRunsModel | None = None
    win_probability: WinProbabilityModel | None = None

    @property
    def status(self) -> dict[str, bool]:
        return {
            "expected_runs": self.expected_runs is not None,
            "win_probability": self.win_probability is not None,
        }


@lru_cache(maxsize=1)
def get_model_registry() -> ModelRegistry:
    registry = ModelRegistry()
    xr_path = MODELS_DIR / "expected_runs.json"
    wp_path = MODELS_DIR / "win_probability.json"

    if xr_path.exists():
        try:
            registry.expected_runs = ExpectedRunsModel.load(xr_path)
            logger.info("loaded expected-runs model", extra={"path": str(xr_path)})
        except Exception as exc:  # corrupt artefact should not crash boot
            logger.error("failed to load expected-runs model", extra={"error": str(exc)})

    if wp_path.exists():
        try:
            import json

            payload = json.loads(wp_path.read_text())
            model = LogisticRegression.from_dict(payload["model"])
            calibrator = PlattCalibrator.from_dict(payload["calibrator"])
            registry.win_probability = WinProbabilityModel(
                model=model,
                calibrator=calibrator,
                train_seasons=tuple(payload.get("train_seasons", [])),
                validation_seasons=tuple(payload.get("validation_seasons", [])),
                metrics=payload.get("metrics"),
            )
            logger.info("loaded win-probability model", extra={"path": str(wp_path)})
        except Exception as exc:
            logger.error("failed to load win-probability model", extra={"error": str(exc)})

    return registry


ModelRegistryDep = Annotated[ModelRegistry, Depends(get_model_registry)]
