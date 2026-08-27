"""FastAPI application assembly.

This wires everything together: routers, exception handlers that produce the
single error envelope, rate limiting, CORS, request-id logging, and the health
check. The app is intentionally thin -- all behaviour lives in services and the
analytics engine; this file is composition, not logic.
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import text

from app.api.deps import get_model_registry
from app.api.v1.routers import (
    ai,
    analytics,
    dashboard,
    matches,
    players,
    search,
    seasons,
    teams,
    venues,
)
from app.core.config import settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine
from app.schemas.common import ErrorDetail, ErrorResponse, HealthResponse

logger = get_logger(__name__)

API_VERSION = "1.0.0"

# Rate limiter keyed on client address. Applied as a default across the app; the
# limit is generous because this is a read-only analytics API, but it exists so
# a runaway client cannot exhaust the connection pool.
limiter = Limiter(key_func=get_remote_address, default_limits=["120/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info(
        "starting API",
        extra={"environment": settings.environment, "version": API_VERSION},
    )
    # Warm the model registry so the first analytics request does not pay the
    # load cost, and so a missing artefact is logged at boot not mid-request.
    get_model_registry()
    yield
    logger.info("shutting down API")


app = FastAPI(
    title=settings.project_name,
    version=API_VERSION,
    description=(
        "Interactive IPL cricket analytics. Ball-by-ball data, a validated "
        "warehouse, precomputed analytics views, and derived metrics "
        "(expected runs, win probability, momentum)."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url=f"{settings.api_v1_prefix}/openapi.json",
)

app.state.limiter = limiter

# CORS: the deployed frontend origin plus local dev. Wide-open is avoided even
# for a read API -- there is no reason to allow arbitrary origins.
allowed_origins = [
    "http://localhost:5173",
    "http://localhost:3000",
    "http://127.0.0.1:5173",
]
if settings.is_production:
    # In production the real frontend origin is supplied via env and appended.
    import os
    frontend = os.environ.get("FRONTEND_ORIGIN")
    if frontend:
        allowed_origins.append(frontend)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Attach a request id and log latency for every request.

    The request id flows into the structured logs so a slow or failing request
    can be traced end to end, and is returned as a header so a client can quote
    it in a bug report.
    """
    request_id = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "unhandled error", extra={"request_id": request_id, "path": request.url.path}
        )
        raise
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    response.headers["x-request-id"] = request_id
    response.headers["x-response-time-ms"] = str(elapsed_ms)
    logger.info(
        "request",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "elapsed_ms": elapsed_ms,
        },
    )
    return response


# --------------------------------------------------------------- error handlers


def _error_response(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    payload = ErrorResponse(error=ErrorDetail(code=code, message=message, details=details or {}))
    return JSONResponse(status_code=status, content=payload.model_dump())


@app.exception_handler(AppError)
async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    # Client errors are expected and logged at info; 5xx at error.
    log = logger.warning if exc.status_code < 500 else logger.error
    log("app error", extra={"code": exc.code, "path": request.url.path})
    return _error_response(exc.status_code, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Flatten FastAPI's validation errors into the standard envelope.
    details = {
        ".".join(str(p) for p in err["loc"][1:]): err["msg"] for err in exc.errors()
    }
    return _error_response(422, "validation_error", "Request validation failed.", details)


@app.exception_handler(RateLimitExceeded)
async def handle_rate_limit(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return _error_response(
        429, "rate_limited", "Too many requests. Please slow down.",
        {"limit": str(exc.limit.limit)},
    )


@app.exception_handler(Exception)
async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unexpected error", extra={"path": request.url.path})
    # Never leak internals to the client; the detail is in the logs.
    return _error_response(500, "internal_error", "An unexpected error occurred.")


# ------------------------------------------------------------------- routes


@app.get("/health", response_model=HealthResponse, tags=["system"], summary="Liveness and readiness")
def health() -> HealthResponse:
    """Health check for load balancers and the container runtime.

    Reports database reachability and which analytics models are loaded, so a
    degraded state (DB up, models missing) is visible rather than masquerading
    as fully healthy.
    """
    database = "ok"
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        database = f"error: {type(exc).__name__}"
        logger.error("health check: database unreachable", extra={"error": str(exc)})

    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        version=API_VERSION,
        environment=settings.environment,
        database=database,
        models_loaded=get_model_registry().status,
    )


@app.get("/", tags=["system"], summary="API root")
def root() -> dict[str, str]:
    return {
        "name": settings.project_name,
        "version": API_VERSION,
        "docs": "/docs",
        "health": "/health",
    }


# Mount every v1 router under the shared prefix.
for module in (dashboard, players, teams, venues, seasons, matches, search, analytics, ai):
    app.include_router(module.router, prefix=settings.api_v1_prefix)
