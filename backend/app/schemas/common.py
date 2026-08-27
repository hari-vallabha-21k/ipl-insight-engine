"""Shared response schemas: the envelope, pagination, and error shapes.

Every successful list endpoint returns ``Page[T]`` and every error returns
``ErrorResponse``. A single consistent envelope means the frontend's data layer
is written once, not per endpoint, and that pagination controls behave
identically everywhere.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    """Base for schemas populated directly from ORM objects or row mappings."""

    model_config = ConfigDict(from_attributes=True)


class PageMeta(BaseModel):
    """Pagination metadata. Enough for a client to render a pager without
    re-deriving anything."""

    total: int = Field(..., description="Total rows matching the query, ignoring paging.")
    limit: int = Field(..., description="Page size that was applied.")
    offset: int = Field(..., description="Row offset of this page.")
    returned: int = Field(..., description="Rows actually in this page.")
    has_more: bool = Field(..., description="Whether a further page exists.")

    @classmethod
    def build(cls, total: int, limit: int, offset: int, returned: int) -> "PageMeta":
        return cls(
            total=total,
            limit=limit,
            offset=offset,
            returned=returned,
            has_more=offset + returned < total,
        )


class Page(BaseModel, Generic[T]):
    """A page of results plus its metadata."""

    data: list[T]
    meta: PageMeta


class ErrorDetail(BaseModel):
    code: str = Field(..., description="Stable machine-readable error code.")
    message: str = Field(..., description="Human-readable explanation.")
    details: dict = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """The single error shape returned by every failing endpoint."""

    error: ErrorDetail


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    database: str
    models_loaded: dict[str, bool]
