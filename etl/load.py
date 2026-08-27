"""Load: stream the transformed frames into PostgreSQL.

Uses ``COPY ... FROM STDIN`` rather than ORM inserts or ``executemany``. For the
deliveries table this is the difference between a load measured in minutes and
one measured in seconds: COPY skips per-row statement parsing and round trips,
writing a single stream per table.

The whole load runs inside one transaction. Either the warehouse ends up fully
consistent or it is left exactly as it was -- there is no state in which the API
can serve a half-loaded season.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Sequence

import pandas as pd
from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, text
from sqlalchemy.engine import Connection

from app.core.config import settings
from app.core.logging import get_logger
from app.models import Base
from etl.transform import TransformedData

logger = get_logger(__name__)

#: Load order respects foreign keys: parents first, children after.
LOAD_ORDER: tuple[tuple[str, str], ...] = (
    ("teams", "teams"),
    ("team_aliases", "team_aliases"),
    ("venues", "venues"),
    ("venue_aliases", "venue_aliases"),
    ("players", "players"),
    ("seasons", "seasons"),
    ("matches", "matches"),
    ("innings", "innings"),
    ("deliveries", "deliveries"),
    ("wickets", "wickets"),
)

#: Columns the ETL computes but which are not persisted (intermediates).
TRANSIENT_COLUMNS = frozenset(
    {
        "source_match_id_delivery", "season_label", "striker", "non_striker", "bowler",
        "player_dismissed", "dismissal_kind", "dismissal_kind_clean", "fielder",
        "batting_team", "bowling_team", "innings_no_delivery", "player_of_match",
        "bat_first_id", "team1_id_x", "team2_id_x",
    }
)


def _frame_for_table(frame: pd.DataFrame, table_name: str) -> pd.DataFrame:
    """Project a frame down to exactly the target table's columns, in order."""
    table = Base.metadata.tables[table_name]
    target = [
        c.name for c in table.columns
        if c.name not in ("created_at", "updated_at") or c.name in frame.columns
    ]
    target = [c for c in target if c in frame.columns]
    missing_required = [
        c.name for c in table.columns
        if not c.nullable
        and c.default is None
        and c.server_default is None
        and c.name not in frame.columns
    ]
    if missing_required:
        raise ValueError(
            f"{table_name}: transformed frame is missing non-nullable column(s) {missing_required}"
        )
    return frame[target]


def _column_renderers(table_name: str, columns: list[str]) -> list:
    """Pick a renderer per column from the *declared* SQLAlchemy type.

    Necessary because pandas widens any integer column containing a null to
    float64, so a nullable smallint arrives as ``2012.0`` and COPY rejects it.
    Deriving the renderer from the schema rather than from the dtype means the
    loader is correct for every column by construction, not by patching the
    ones that happened to break.
    """
    table = Base.metadata.tables[table_name]
    renderers = []
    for name in columns:
        col_type = table.columns[name].type
        if isinstance(col_type, Boolean):
            renderers.append(_render_bool)
        elif isinstance(col_type, Integer):
            renderers.append(_render_int)
        elif isinstance(col_type, (Date, DateTime)):
            renderers.append(_render_date)
        elif isinstance(col_type, Numeric):
            renderers.append(_render_numeric)
        else:
            renderers.append(_render)
    return renderers


def _copy_frame(conn: Connection, frame: pd.DataFrame, table_name: str, chunk_size: int) -> int:
    """Stream a frame into ``table_name`` via COPY, in chunks."""
    projected = _frame_for_table(frame, table_name)
    columns = list(projected.columns)
    renderers = _column_renderers(table_name, columns)
    quoted = ", ".join(f'"{c}"' for c in columns)
    statement = f'COPY "{table_name}" ({quoted}) FROM STDIN WITH (FORMAT CSV, NULL \'\\N\')'

    raw_conn = conn.connection
    total = 0
    for start in range(0, len(projected), chunk_size):
        chunk = projected.iloc[start : start + chunk_size]
        buffer = io.StringIO()
        writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        for row in chunk.itertuples(index=False, name=None):
            writer.writerow([render(v) for render, v in zip(renderers, row)])
        buffer.seek(0)

        with raw_conn.cursor() as cursor:  # psycopg3
            with cursor.copy(statement) as copy:
                copy.write(buffer.read())
        total += len(chunk)

    logger.info("loaded table", extra={"table": table_name, "rows": total})
    return total


NULL_TOKEN = r"\N"


def _is_null(value: Any) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):  # arrays and other non-scalars
        return False


def _render(value: Any) -> str:
    """Fallback renderer: text and anything without a specialised handler."""
    return NULL_TOKEN if _is_null(value) else str(value)


def _render_int(value: Any) -> str:
    """Integer columns. Truncates the float that pandas produced for nulls."""
    if _is_null(value):
        return NULL_TOKEN
    if isinstance(value, bool):
        return str(int(value))
    return str(int(round(float(value))))


def _render_bool(value: Any) -> str:
    if _is_null(value):
        return NULL_TOKEN
    if isinstance(value, str):
        return "true" if value.strip().lower() in {"true", "t", "y", "yes", "1"} else "false"
    return "true" if bool(value) else "false"


def _render_date(value: Any) -> str:
    if _is_null(value):
        return NULL_TOKEN
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return str(value)


def _render_numeric(value: Any) -> str:
    return NULL_TOKEN if _is_null(value) else str(float(value))


def reset_warehouse(conn: Connection, tables: Sequence[str] | None = None) -> None:
    """Truncate the fact and dimension tables, restarting identity sequences.

    ``TRUNCATE ... CASCADE`` is used deliberately over ``DELETE``: it reclaims
    space immediately and avoids generating ~260k dead tuples that autovacuum
    would then have to chase.
    """
    names = list(tables or [t for _, t in LOAD_ORDER])
    quoted = ", ".join(f'"{t}"' for t in reversed(names))
    conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    logger.info("warehouse truncated", extra={"tables": len(names)})


def _resync_sequences(conn: Connection) -> None:
    """Point each identity sequence past the highest explicitly loaded id.

    The ETL assigns surrogate keys itself so that child frames can reference
    parents before the database sees them. Without this step the first ORM
    insert after a load would collide on a primary key.
    """
    for _, table_name in LOAD_ORDER:
        table = Base.metadata.tables[table_name]
        pk = list(table.primary_key.columns)
        if len(pk) != 1 or not pk[0].autoincrement:
            continue
        column = pk[0].name
        conn.execute(
            text(
                "SELECT setval("
                "  pg_get_serial_sequence(:table, :column),"
                "  COALESCE((SELECT MAX(" + f'"{column}"' + f') FROM "{table_name}"), 1),'
                "  true)"
            ),
            {"table": table_name, "column": column},
        )
    logger.info("identity sequences resynchronised")


def load(conn: Connection, data: TransformedData, *, truncate: bool = True) -> dict[str, int]:
    """Load every frame. Caller owns the transaction."""
    if truncate:
        reset_warehouse(conn)

    # Deferring FK checks lets us load in one pass without ordering anxiety on
    # the self-referential season <-> team columns.
    conn.execute(text("SET CONSTRAINTS ALL DEFERRED"))

    counts: dict[str, int] = {}
    for attribute, table_name in LOAD_ORDER:
        frame = getattr(data, attribute)
        if frame is None or frame.empty:
            counts[table_name] = 0
            continue
        counts[table_name] = _copy_frame(conn, frame, table_name, settings.etl_chunk_size)

    _resync_sequences(conn)
    conn.execute(text("ANALYZE"))
    logger.info("load complete", extra=counts)
    return counts
