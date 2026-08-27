"""Data quality gate.

Runs between transform and load. Checks are split into two severities:

* ``ERROR``   -- the load is aborted. Reserved for violations that would either
  be rejected by a database constraint anyway, or would silently corrupt a
  metric (an innings total that disagrees with its own deliveries).
* ``WARNING`` -- surfaced and recorded but the load proceeds. Reserved for
  things that are genuinely odd in the source but historically real, such as a
  match with no result.

The reason to check totals here rather than trusting the constraint layer is
that a check constraint can only see one row. "The innings row says 187 and its
deliveries sum to 186" is a cross-table invariant, and it is exactly the class of
bug that produces a dashboard nobody can reconcile six weeks later.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import pandas as pd

from app.core.logging import get_logger
from etl.transform import TransformedData

logger = get_logger(__name__)


class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"


@dataclass
class Finding:
    check: str
    severity: Severity
    message: str
    sample: list[dict] = field(default_factory=list)


class ValidationFailed(RuntimeError):
    def __init__(self, findings: list[Finding]) -> None:
        detail = "\n".join(f"  [{f.severity}] {f.check}: {f.message}" for f in findings)
        super().__init__(f"Validation failed with {len(findings)} error(s):\n{detail}")
        self.findings = findings


@dataclass
class ValidationReport:
    findings: list[Finding] = field(default_factory=list)

    def add(self, check: str, severity: Severity, message: str, sample: pd.DataFrame | None = None) -> None:
        rows = sample.head(5).to_dict("records") if sample is not None else []
        self.findings.append(Finding(check, severity, message, rows))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.WARNING]

    def raise_if_failed(self) -> None:
        for warning in self.warnings:
            logger.warning("validation warning", extra={"check": warning.check, "detail": warning.message})
        if self.errors:
            raise ValidationFailed(self.errors)
        logger.info(
            "validation passed",
            extra={"checks": len(self.findings), "warnings": len(self.warnings)},
        )


# ---------------------------------------------------------------------- checks


def check_referential_integrity(data: TransformedData, report: ValidationReport) -> None:
    """Every foreign key must resolve. Caught here so the error names the entity."""
    pairs = [
        ("deliveries.match_id", data.deliveries["match_id"], set(data.matches["match_id"])),
        ("deliveries.innings_id", data.deliveries["innings_id"], set(data.innings["innings_id"])),
        ("deliveries.striker_id", data.deliveries["striker_id"], set(data.players["player_id"])),
        ("deliveries.bowler_id", data.deliveries["bowler_id"], set(data.players["player_id"])),
        ("innings.match_id", data.innings["match_id"], set(data.matches["match_id"])),
        ("matches.venue_id", data.matches["venue_id"], set(data.venues["venue_id"])),
        ("matches.season_year", data.matches["season_year"], set(data.seasons["season_year"])),
        ("wickets.delivery_id", data.wickets["delivery_id"], set(data.deliveries["delivery_id"])),
    ]
    for label, series, universe in pairs:
        missing = series.dropna()[~series.dropna().isin(universe)]
        if len(missing):
            report.add(
                "referential_integrity", Severity.ERROR,
                f"{label}: {len(missing)} value(s) not present in the parent table "
                f"(e.g. {sorted(missing.unique())[:5]})",
            )


def check_innings_totals(data: TransformedData, report: ValidationReport) -> None:
    """Stored innings aggregates must equal a fresh sum of their deliveries."""
    recomputed = data.deliveries.groupby("innings_id").agg(
        runs=("total_runs", "sum"),
        wickets=("is_wicket", "sum"),
        balls=("is_legal_delivery", "sum"),
    )
    merged = data.innings.set_index("innings_id").join(recomputed)
    mismatched = merged[
        (merged["total_runs"] != merged["runs"])
        | (merged["total_wickets"] != merged["wickets"])
        | (merged["legal_balls"] != merged["balls"])
    ]
    if len(mismatched):
        report.add(
            "innings_totals", Severity.ERROR,
            f"{len(mismatched)} innings disagree with the sum of their deliveries",
            mismatched.reset_index()[
                ["innings_id", "match_id", "total_runs", "runs", "total_wickets", "wickets"]
            ],
        )


def check_delivery_sequences(data: TransformedData, report: ValidationReport) -> None:
    """``ball_sequence`` must be a gapless 1..n run within every innings."""
    grouped = data.deliveries.groupby("innings_id")["ball_sequence"]
    expected_max = grouped.size()
    actual_max = grouped.max()
    broken = expected_max[expected_max != actual_max]
    if len(broken):
        report.add(
            "ball_sequence_contiguity", Severity.ERROR,
            f"{len(broken)} innings have a gapped or duplicated ball_sequence",
        )

    overs = data.deliveries["over_no"]
    if (overs < 1).any() or (overs > 30).any():
        report.add(
            "over_range", Severity.ERROR,
            f"over_no outside 1..30 (min={overs.min()}, max={overs.max()})",
        )


def check_wicket_consistency(data: TransformedData, report: ValidationReport) -> None:
    flagged = int(data.deliveries["is_wicket"].sum())
    recorded = len(data.wickets)
    if flagged != recorded:
        report.add(
            "wicket_denormalisation", Severity.ERROR,
            f"deliveries.is_wicket is true {flagged} times but {recorded} wicket rows exist",
        )

    over_ten = data.wickets.groupby("innings_id").size()
    if (over_ten > 10).any():
        report.add(
            "wickets_per_innings", Severity.ERROR,
            f"{int((over_ten > 10).sum())} innings record more than 10 wickets",
        )

    uncredited = data.wickets[
        data.wickets["is_bowler_credited"] & data.wickets["bowler_id"].isna()
    ]
    if len(uncredited):
        report.add(
            "bowler_credit", Severity.ERROR,
            f"{len(uncredited)} bowler-credited wickets have no bowler",
        )


def check_match_plausibility(data: TransformedData, report: ValidationReport) -> None:
    m = data.matches
    same_team = m[m["team1_id"] == m["team2_id"]]
    if len(same_team):
        report.add("teams_differ", Severity.ERROR, f"{len(same_team)} matches have a team playing itself")

    bad_winner = m[m["winner_id"].notna() & ~m.apply(
        lambda r: r["winner_id"] in (r["team1_id"], r["team2_id"]), axis=1
    )]
    if len(bad_winner):
        report.add("winner_participation", Severity.ERROR, f"{len(bad_winner)} matches were won by a non-participant")

    no_result = m[m["result_type"] == "no_result"]
    if len(no_result):
        report.add(
            "no_result_matches", Severity.WARNING,
            f"{len(no_result)} match(es) have no result; these are excluded from win-rate denominators",
        )

    without_deliveries = set(m["match_id"]) - set(data.deliveries["match_id"])
    if without_deliveries:
        report.add(
            "matches_without_ball_data", Severity.WARNING,
            f"{len(without_deliveries)} match(es) have no ball-by-ball rows "
            "(typically abandoned fixtures)",
        )


def check_duplicates(data: TransformedData, report: ValidationReport) -> None:
    for name, frame, keys in (
        ("matches", data.matches, ["source_match_id"]),
        ("innings", data.innings, ["match_id", "innings_no"]),
        ("deliveries", data.deliveries, ["innings_id", "ball_sequence"]),
        ("players", data.players, ["player_name"]),
        ("teams", data.teams, ["team_name"]),
        ("venues", data.venues, ["venue_name"]),
    ):
        dupes = frame[frame.duplicated(subset=keys, keep=False)]
        if len(dupes):
            report.add(
                "uniqueness", Severity.ERROR,
                f"{name}: {len(dupes)} rows violate uniqueness on {keys}",
                dupes[keys],
            )


CHECKS = (
    check_duplicates,
    check_referential_integrity,
    check_innings_totals,
    check_delivery_sequences,
    check_wicket_consistency,
    check_match_plausibility,
)


def validate(data: TransformedData) -> ValidationReport:
    report = ValidationReport()
    for check in CHECKS:
        check(data, report)
    report.raise_if_failed()
    return report
