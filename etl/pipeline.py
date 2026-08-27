"""Pipeline orchestration and CLI entry point.

Usage::

    python -m etl.pipeline --raw-dir data/raw            # full load
    python -m etl.pipeline --dry-run                     # transform + validate only
    python -m etl.pipeline --write-processed             # also emit parquet
    python -m etl.pipeline --refresh-views-only          # rebuild matviews

The dry run exists so the data quality gate can be wired into CI: it exercises
extract, transform and every validation check without needing a database.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from sqlalchemy import text

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine
from etl.extract import extract
from etl.load import load
from etl.transform import TransformedData, transform
from etl.validate import ValidationFailed, validate

logger = get_logger(__name__)

MATERIALIZED_VIEWS: tuple[str, ...] = (
    "mv_player_career_batting",
    "mv_player_career_bowling",
    "mv_player_season_batting",
    "mv_player_season_bowling",
    "mv_team_season_summary",
    "mv_venue_summary",
    "mv_head_to_head",
)


def write_processed(data: TransformedData, out_dir: str | Path) -> None:
    """Persist the transformed frames as parquet.

    Useful for notebook-based EDA and as a checkpoint: re-running analytics
    experiments should not require re-parsing the raw CSVs every time.
    """
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    for name, frame in vars(data).items():
        path = root / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        logger.info("wrote processed frame", extra={"path": str(path), "rows": len(frame)})


def refresh_materialized_views() -> None:
    """Rebuild every analytics matview.

    ``CONCURRENTLY`` is attempted first so reads are never blocked; it requires
    a unique index on the view and an existing populated state, so the initial
    build after a fresh load falls back to a plain refresh.
    """
    with get_engine().begin() as conn:
        for view in MATERIALIZED_VIEWS:
            exists = conn.execute(
                text("SELECT to_regclass(:name) IS NOT NULL"), {"name": view}
            ).scalar()
            if not exists:
                logger.warning("materialized view absent, skipping", extra={"view": view})
                continue
            try:
                with conn.begin_nested():
                    conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}"))
            except Exception:
                conn.execute(text(f"REFRESH MATERIALIZED VIEW {view}"))
            logger.info("refreshed materialized view", extra={"view": view})


def run(
    raw_dir: str,
    *,
    dry_run: bool = False,
    truncate: bool = True,
    processed_dir: str | None = None,
) -> int:
    started = time.perf_counter()

    raw = extract(raw_dir)
    data = transform(raw)
    validate(data)

    if processed_dir:
        write_processed(data, processed_dir)

    if dry_run:
        logger.info(
            "dry run complete; no database writes",
            extra={"elapsed_s": round(time.perf_counter() - started, 2), **data.row_counts()},
        )
        return 0

    with get_engine().begin() as conn:
        counts = load(conn, data, truncate=truncate)

    refresh_materialized_views()
    logger.info(
        "pipeline complete",
        extra={"elapsed_s": round(time.perf_counter() - started, 2), **counts},
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="etl.pipeline", description="IPL Insight Engine ETL pipeline"
    )
    parser.add_argument("--raw-dir", default=settings.raw_data_dir)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Extract, transform and validate without touching the database.",
    )
    parser.add_argument(
        "--no-truncate", action="store_true",
        help="Append instead of replacing. Only safe for a genuinely empty warehouse.",
    )
    parser.add_argument(
        "--write-processed", action="store_true",
        help=f"Also write parquet checkpoints to {settings.processed_data_dir}.",
    )
    parser.add_argument("--refresh-views-only", action="store_true")
    parser.add_argument("--log-level", default=settings.log_level)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.log_level)

    if args.refresh_views_only:
        refresh_materialized_views()
        return 0

    try:
        return run(
            args.raw_dir,
            dry_run=args.dry_run,
            truncate=not args.no_truncate,
            processed_dir=settings.processed_data_dir if args.write_processed else None,
        )
    except ValidationFailed as exc:
        logger.error("data quality gate rejected the load", extra={"errors": len(exc.findings)})
        print(str(exc), file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        logger.error("source data missing", extra={"detail": str(exc)})
        print(str(exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
