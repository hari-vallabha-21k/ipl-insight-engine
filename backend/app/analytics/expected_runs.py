"""Expected Runs (xR) -- the baseline every other advanced metric is measured against.

A raw strike rate treats a 30-ball 40 in the powerplay and a 12-ball 25 at the
death as roughly equivalent. They are not. Everything in this module exists to
express performance *relative to what an average team does from the same match
state*, rather than in absolute terms.

Two models are fitted, both empirical rather than parametric:

* ``xr_remaining[over, wickets]`` -- expected runs from the start of a given over
  to the end of the innings. Drives par score, win probability and momentum.
* ``xr_per_ball[phase, wickets]`` -- expected runs on a single delivery. Drives
  Batting Impact and Bowling Impact.

Both are fitted on **first innings only**. Second innings scoring is distorted by
the target: a side chasing 140 shuts up shop at 8 down, and a side chasing 220
swings from ball one. Including those would produce a "neutral" baseline that is
not neutral at all.

**Shrinkage.** Late-over, high-wicket states are rare -- there are very few
innings at 9 down in the 18th over -- so the raw cell mean is noise. Each cell is
shrunk towards its row marginal in proportion to how thin its sample is:

    xR(cell) = (n · cell_mean + k · row_mean) / (n + k)

This is the standard empirical-Bayes shrinkage estimator. With k = 50, a cell
with 500 observations is essentially untouched, while a cell with 5 is pulled
almost entirely to the row mean. The alternative -- a minimum-sample cutoff
returning NULL -- would leave holes exactly where the interesting states are.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

MAX_OVERS = 20
MAX_WICKETS = 10
#: Shrinkage strength, in units of "equivalent prior observations".
SHRINKAGE_K = 50.0

PHASES = ("powerplay", "middle", "death")


@dataclass
class ExpectedRunsModel:
    """Fitted expected-runs lookup tables."""

    #: (MAX_OVERS+1, MAX_WICKETS+1) -- expected runs from start of over o at w down.
    remaining: np.ndarray = field(default_factory=lambda: np.zeros((MAX_OVERS + 1, MAX_WICKETS + 1)))
    #: {phase: (MAX_WICKETS+1,)} -- expected runs on one delivery.
    per_ball: dict[str, np.ndarray] = field(default_factory=dict)
    #: Sample counts, retained so callers can judge how much to trust a cell.
    support: np.ndarray = field(default_factory=lambda: np.zeros((MAX_OVERS + 1, MAX_WICKETS + 1)))
    mean_innings_total: float = 0.0

    # ------------------------------------------------------------------ query
    def runs_remaining(self, over_no: int, wickets_lost: int) -> float:
        """Expected further runs from the start of ``over_no`` at ``wickets_lost`` down."""
        over = int(np.clip(over_no, 1, MAX_OVERS))
        wickets = int(np.clip(wickets_lost, 0, MAX_WICKETS))
        return float(self.remaining[over, wickets])

    def par_score(self, over_no: int, wickets_lost: int, runs_so_far: int) -> float:
        """Projected final total from the current state."""
        return runs_so_far + self.runs_remaining(over_no, wickets_lost)

    def runs_per_ball(self, phase: str, wickets_lost: int) -> float:
        wickets = int(np.clip(wickets_lost, 0, MAX_WICKETS))
        table = self.per_ball.get(phase)
        if table is None:
            return float(np.mean([t.mean() for t in self.per_ball.values()])) if self.per_ball else 0.0
        return float(table[wickets])

    # ------------------------------------------------------------ persistence
    def to_dict(self) -> dict:
        return {
            "model": "expected_runs",
            "shrinkage_k": SHRINKAGE_K,
            "mean_innings_total": self.mean_innings_total,
            "remaining": self.remaining.tolist(),
            "support": self.support.tolist(),
            "per_ball": {k: v.tolist() for k, v in self.per_ball.items()},
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "ExpectedRunsModel":
        return cls(
            remaining=np.array(payload["remaining"], dtype=float),
            support=np.array(payload["support"], dtype=float),
            per_ball={k: np.array(v, dtype=float) for k, v in payload["per_ball"].items()},
            mean_innings_total=float(payload["mean_innings_total"]),
        )

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "ExpectedRunsModel":
        return cls.from_dict(json.loads(Path(path).read_text()))


def _shrink(cell_sum: np.ndarray, cell_count: np.ndarray, k: float = SHRINKAGE_K) -> np.ndarray:
    """Shrink each cell towards its row marginal in proportion to sparsity."""
    with np.errstate(invalid="ignore", divide="ignore"):
        cell_mean = np.where(cell_count > 0, cell_sum / np.maximum(cell_count, 1), np.nan)

    row_sum = np.nansum(np.where(cell_count > 0, cell_sum, 0.0), axis=1)
    row_count = cell_count.sum(axis=1)
    row_mean = np.where(row_count > 0, row_sum / np.maximum(row_count, 1), 0.0)

    # Rows with no data at all (e.g. over 20 at 10 down) fall back to the
    # nearest populated row rather than to zero.
    for index in range(len(row_mean)):
        if row_count[index] == 0:
            populated = np.flatnonzero(row_count > 0)
            if populated.size:
                row_mean[index] = row_mean[populated[np.argmin(np.abs(populated - index))]]

    row_mean_matrix = np.repeat(row_mean[:, None], cell_count.shape[1], axis=1)
    filled_mean = np.where(np.isnan(cell_mean), row_mean_matrix, cell_mean)
    return (cell_count * filled_mean + k * row_mean_matrix) / (cell_count + k)


def fit_expected_runs(deliveries: pd.DataFrame, innings: pd.DataFrame) -> ExpectedRunsModel:
    """Fit both lookup tables from ball-by-ball data.

    ``deliveries`` must carry: innings_id, over_no, phase, total_runs,
    wickets_cumulative, runs_cumulative. ``innings`` must carry innings_id,
    innings_no, total_runs, is_super_over.
    """
    first_innings = innings[(innings["innings_no"] == 1) & (~innings["is_super_over"])]
    eligible = set(first_innings["innings_id"])
    balls = deliveries[deliveries["innings_id"].isin(eligible)].copy()

    if balls.empty:
        raise ValueError("No first-innings deliveries available to fit expected runs.")

    totals = first_innings.set_index("innings_id")["total_runs"]
    balls["innings_total"] = balls["innings_id"].map(totals)

    # State at the *start* of each ball: runs already scored, wickets already
    # lost. runs_cumulative/wickets_cumulative are inclusive of the current ball,
    # so shift within the innings to recover the prior state.
    grouped = balls.groupby("innings_id", sort=False)
    balls["runs_before"] = grouped["runs_cumulative"].shift(1).fillna(0).astype(int)
    balls["wickets_before"] = grouped["wickets_cumulative"].shift(1).fillna(0).astype(int)
    balls["runs_after_this_state"] = balls["innings_total"] - balls["runs_before"]

    # ---- table 1: expected runs remaining, keyed on (over, wickets) ---------
    # One observation per (innings, over) at the state the over began in.
    over_starts = balls.groupby(["innings_id", "over_no"], sort=False).first().reset_index()
    over_starts["wickets_before"] = over_starts["wickets_before"].clip(0, MAX_WICKETS)
    over_starts["over_no"] = over_starts["over_no"].clip(1, MAX_OVERS)

    cell_sum = np.zeros((MAX_OVERS + 1, MAX_WICKETS + 1))
    cell_count = np.zeros((MAX_OVERS + 1, MAX_WICKETS + 1))
    np.add.at(
        cell_sum,
        (over_starts["over_no"].to_numpy(), over_starts["wickets_before"].to_numpy()),
        over_starts["runs_after_this_state"].to_numpy(dtype=float),
    )
    np.add.at(
        cell_count,
        (over_starts["over_no"].to_numpy(), over_starts["wickets_before"].to_numpy()),
        1.0,
    )
    remaining = _shrink(cell_sum, cell_count)

    # Enforce monotonicity in wickets: expected remaining runs cannot rise as
    # more wickets fall. Sparse tail cells occasionally violate this after
    # shrinkage, and a non-monotone baseline produces nonsensical impact scores.
    remaining = np.minimum.accumulate(remaining, axis=1)
    # Likewise, expected remaining runs cannot rise as overs elapse. Running
    # minimum *forward* from over 1: each row becomes the min of itself and every
    # earlier over. Accumulating in reverse would instead pull every row down to
    # the final over's value and flatten the table entirely.
    remaining[1:] = np.minimum.accumulate(remaining[1:], axis=0)
    remaining = np.clip(remaining, 0.0, None)

    # ---- table 2: expected runs per ball, keyed on (phase, wickets) ---------
    per_ball: dict[str, np.ndarray] = {}
    for phase in PHASES:
        subset = balls[balls["phase"] == phase]
        table = np.zeros(MAX_WICKETS + 1)
        overall = float(subset["total_runs"].mean()) if len(subset) else 0.0
        for wickets in range(MAX_WICKETS + 1):
            cell = subset[subset["wickets_before"] == wickets]["total_runs"]
            n = len(cell)
            cell_mean = float(cell.mean()) if n else overall
            table[wickets] = (n * cell_mean + SHRINKAGE_K * overall) / (n + SHRINKAGE_K)
        per_ball[phase] = table

    return ExpectedRunsModel(
        remaining=remaining,
        per_ball=per_ball,
        support=cell_count,
        mean_innings_total=float(first_innings["total_runs"].mean()),
    )
