"""Extraction: read raw source files and enforce a schema contract.

The pipeline targets the widely used public IPL ball-by-ball release, which
ships two CSVs:

* ``matches.csv``    -- one row per fixture
* ``deliveries.csv`` -- one row per ball

Column names have drifted between releases of that dataset (``season`` vs
``Season``, ``batsman`` vs ``batter``, ``id`` vs ``match_id``). Rather than
pinning to one release, the extractor declares the *logical* fields it needs and
accepts any of the known physical spellings, failing loudly if none is present.
That way a newer dataset drop does not silently produce a table of NULLs.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from app.core.logging import get_logger

logger = get_logger(__name__)


class SourceSchemaError(ValueError):
    """A required logical column has no recognised physical counterpart."""


@dataclass(frozen=True)
class ColumnSpec:
    """One logical column and the physical names it may appear under."""

    logical: str
    candidates: tuple[str, ...]
    required: bool = True


MATCH_COLUMNS: tuple[ColumnSpec, ...] = (
    ColumnSpec("source_match_id", ("id", "match_id")),
    ColumnSpec("season", ("season", "Season")),
    ColumnSpec("match_date", ("date", "Date", "match_date")),
    ColumnSpec("city", ("city", "City"), required=False),
    ColumnSpec("venue", ("venue", "Venue")),
    ColumnSpec("team1", ("team1", "Team1")),
    ColumnSpec("team2", ("team2", "Team2")),
    ColumnSpec("toss_winner", ("toss_winner", "TossWinner"), required=False),
    ColumnSpec("toss_decision", ("toss_decision", "TossDecision"), required=False),
    ColumnSpec("winner", ("winner", "Winner", "match_winner"), required=False),
    ColumnSpec("result", ("result", "Result", "win_type"), required=False),
    ColumnSpec(
        "result_margin",
        ("result_margin", "ResultMargin", "win_by_runs", "Margin"),
        required=False,
    ),
    ColumnSpec("target_runs", ("target_runs", "TargetRuns"), required=False),
    ColumnSpec("target_overs", ("target_overs", "TargetOvers"), required=False),
    ColumnSpec("super_over", ("super_over", "SuperOver"), required=False),
    ColumnSpec("method", ("method", "Method", "dl_applied"), required=False),
    ColumnSpec(
        "player_of_match",
        ("player_of_match", "PlayerOfMatch", "player_of_the_match"),
        required=False,
    ),
    ColumnSpec("match_type", ("match_type", "MatchType", "match_stage"), required=False),
    ColumnSpec("match_number", ("match_number", "MatchNumber"), required=False),
)

DELIVERY_COLUMNS: tuple[ColumnSpec, ...] = (
    ColumnSpec("source_match_id", ("match_id", "id", "ID")),
    ColumnSpec("innings_no", ("inning", "innings", "Innings")),
    ColumnSpec("batting_team", ("batting_team", "BattingTeam"), required=False),
    ColumnSpec("bowling_team", ("bowling_team", "BowlingTeam"), required=False),
    ColumnSpec("over_no", ("over", "overs", "Over")),
    ColumnSpec("ball_no", ("ball", "ball_no", "BallNumber")),
    ColumnSpec("striker", ("batter", "batsman", "Batter")),
    ColumnSpec("non_striker", ("non_striker", "non-striker", "NonStriker")),
    ColumnSpec("bowler", ("bowler", "Bowler")),
    ColumnSpec("batter_runs", ("batsman_runs", "batter_runs", "BatsmanRun")),
    ColumnSpec("extra_runs", ("extra_runs", "extras_run", "ExtrasRun")),
    ColumnSpec("total_runs", ("total_runs", "TotalRun"), required=False),
    ColumnSpec(
        "extras_type", ("extras_type", "extra_type", "ExtraType"), required=False
    ),
    ColumnSpec("is_wicket", ("is_wicket", "isWicketDelivery"), required=False),
    ColumnSpec(
        "player_dismissed", ("player_dismissed", "PlayerOut"), required=False
    ),
    ColumnSpec("dismissal_kind", ("dismissal_kind", "Kind"), required=False),
    ColumnSpec("fielder", ("fielder", "FieldersInvolved"), required=False),
)


def _resolve_columns(
    df: pd.DataFrame, specs: tuple[ColumnSpec, ...], source: str
) -> pd.DataFrame:
    """Rename physical columns to logical ones; add NULL columns for optionals."""
    lowered = {str(c).strip().lower(): c for c in df.columns}
    rename: dict[str, str] = {}
    missing: list[str] = []

    for spec in specs:
        physical = next(
            (lowered[c.lower()] for c in spec.candidates if c.lower() in lowered), None
        )
        if physical is not None:
            rename[physical] = spec.logical
        elif spec.required:
            missing.append(f"{spec.logical} (any of {list(spec.candidates)})")

    if missing:
        raise SourceSchemaError(
            f"{source}: missing required column(s):\n  - "
            + "\n  - ".join(missing)
            + f"\nColumns present: {sorted(map(str, df.columns))}"
        )

    out = df.rename(columns=rename)
    for spec in specs:
        if spec.logical not in out.columns:
            out[spec.logical] = pd.NA
    return out[[spec.logical for spec in specs]]


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"Expected source file at {path}. Place the IPL dataset CSVs in "
            f"{path.parent}/ (see README > Data setup)."
        )
    # keep_default_na is left on but the sentinel "NA" is excluded: it is a
    # legitimate value in some cricket exports, not a null marker.
    df = pd.read_csv(path, low_memory=False, na_values=["", "NA "], keep_default_na=True)
    logger.info(
        "read source file", extra={"path": str(path), "rows": len(df), "cols": len(df.columns)}
    )
    return df


@dataclass(frozen=True)
class RawData:
    matches: pd.DataFrame
    deliveries: pd.DataFrame

    def summary(self) -> dict[str, int]:
        return {"matches": len(self.matches), "deliveries": len(self.deliveries)}


def extract(raw_dir: str | Path) -> RawData:
    """Load and schema-normalise both source files."""
    root = Path(raw_dir)
    matches = _resolve_columns(
        _read_csv(root / "matches.csv"), MATCH_COLUMNS, "matches.csv"
    )
    deliveries = _resolve_columns(
        _read_csv(root / "deliveries.csv"), DELIVERY_COLUMNS, "deliveries.csv"
    )
    logger.info("extraction complete", extra=RawData(matches, deliveries).summary())
    return RawData(matches=matches, deliveries=deliveries)
