"""Match-level derived metrics: momentum, pressure, partnerships.

All three are computed per ball from the innings state and the expected-runs
baseline. None of them requires a fitted statistical model beyond xR, which
keeps them cheap enough to compute for a whole innings on request.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.analytics.expected_runs import ExpectedRunsModel

#: Decay factor for the momentum EWMA. 0.85 puts roughly 80% of the weight on
#: the last two overs, which matches how momentum is discussed in commentary --
#: a burst four overs ago is history.
MOMENTUM_LAMBDA = 0.85

#: Weights for the pressure index components. They sum to 1 so the index stays
#: on a 0-1 scale and each component's contribution is directly readable.
PRESSURE_WEIGHTS = {"rate_gap": 0.5, "wickets": 0.3, "dot_balls": 0.2}

DOT_BALL_WINDOW = 12


def compute_momentum(
    deliveries: pd.DataFrame,
    xr: ExpectedRunsModel,
    *,
    decay: float = MOMENTUM_LAMBDA,
) -> pd.Series:
    """Exponentially weighted run surplus against the expected-runs baseline.

    Positive means the batting side is scoring above what an average side manages
    from the same state; negative means the bowling side is on top. Expressed as
    a surplus rather than a raw rate so that four runs an over in the powerplay
    with three down reads as the strong passage it is.

    ``Momentum(t) = Σᵢ λⁱ · (runs(t−i) − xR_per_ball(phase, wickets))``
    """
    if deliveries.empty:
        return pd.Series(dtype=float)

    expected = np.array(
        [
            xr.runs_per_ball(phase, wickets)
            for phase, wickets in zip(
                deliveries["phase"], deliveries["wickets_cumulative"]
            )
        ]
    )
    surplus = deliveries["total_runs"].to_numpy(dtype=float) - expected

    # ewm on a reversed series would weight the wrong end; pandas' adjust=False
    # recursion is already the causal form we want.
    momentum = pd.Series(surplus, index=deliveries.index).ewm(
        alpha=1 - decay, adjust=False
    ).mean()
    # Scale to "runs per over above par", which is an interpretable unit.
    return (momentum * 6).round(3)


def compute_pressure_index(
    deliveries: pd.DataFrame,
    *,
    target: int | None,
    weights: dict[str, float] | None = None,
) -> pd.Series:
    """Pressure on the batting side, 0 (none) to 1 (extreme).

    Defined for a chase, where pressure has an objective referent -- a required
    rate. For a first innings the concept is real but has no anchor, so this
    returns the wickets and dot-ball components only rather than inventing a
    required rate that does not exist.

        Pressure = w₁·rate_gap + w₂·(wickets_lost/10) + w₃·(recent_dots/12)
    """
    if deliveries.empty:
        return pd.Series(dtype=float)

    w = {**PRESSURE_WEIGHTS, **(weights or {})}
    balls_bowled = deliveries["legal_ball_sequence"].to_numpy(dtype=float)
    balls_remaining = np.clip(120 - balls_bowled, 1, None)
    runs_so_far = deliveries["runs_cumulative"].to_numpy(dtype=float)
    wickets_lost = deliveries["wickets_cumulative"].to_numpy(dtype=float)

    if target is not None:
        runs_required = np.clip(target - runs_so_far, 0, None)
        required_rate = 6.0 * runs_required / balls_remaining
        current_rate = np.divide(
            6.0 * runs_so_far, balls_bowled,
            out=np.zeros_like(runs_so_far), where=balls_bowled > 0,
        )
        # Normalised shortfall: how far behind the required rate the chase is,
        # as a fraction of that rate. Clipped at 1 so a hopeless equation does
        # not swamp the other components.
        rate_gap = np.clip(
            np.divide(
                required_rate - current_rate, required_rate,
                out=np.zeros_like(required_rate), where=required_rate > 0,
            ),
            0.0, 1.0,
        )
    else:
        rate_gap = np.zeros_like(balls_bowled)
        w = {**w, "rate_gap": 0.0}

    recent_dots = (
        deliveries["is_dot_ball"].astype(float)
        .rolling(window=DOT_BALL_WINDOW, min_periods=1).sum()
        .to_numpy()
    )
    dot_pressure = recent_dots / DOT_BALL_WINDOW

    total_weight = sum(w.values()) or 1.0
    index = (
        w["rate_gap"] * rate_gap
        + w["wickets"] * (wickets_lost / 10.0)
        + w["dot_balls"] * dot_pressure
    ) / total_weight
    return pd.Series(np.clip(index, 0.0, 1.0), index=deliveries.index).round(4)


@dataclass
class Partnership:
    """A stand between two batters."""

    innings_id: int
    wicket_number: int
    batter_a_id: int
    batter_b_id: int
    runs: int
    balls: int
    start_over: int
    end_over: int
    batter_a_runs: int
    batter_b_runs: int
    ended_by_wicket: bool

    @property
    def run_rate(self) -> float:
        return round(self.runs * 6 / self.balls, 2) if self.balls else 0.0

    @property
    def dominant_batter_id(self) -> int:
        return (
            self.batter_a_id
            if self.batter_a_runs >= self.batter_b_runs
            else self.batter_b_id
        )


def extract_partnerships(deliveries: pd.DataFrame) -> list[Partnership]:
    """Split an innings into partnerships at each fall of wicket.

    Partnership boundaries are wickets, not batter changes: a retired-hurt batter
    returning later resumes a *new* stand with whoever is at the other end, and
    the pair identity alone would merge two separate partnerships into one.

    Runs credited to a partnership include extras, matching scorecard
    convention -- a stand of 50 includes the byes that accrued during it.
    """
    if deliveries.empty:
        return []

    ordered = deliveries.sort_values("ball_sequence")
    partnerships: list[Partnership] = []

    # Segment on the count of wickets already fallen: every ball with the same
    # value of wickets_before belongs to the same stand.
    wickets_before = ordered["wickets_cumulative"].shift(1).fillna(0).astype(int)

    for wicket_no, segment in ordered.groupby(wickets_before, sort=True):
        if segment.empty:
            continue
        pair = segment["striker_id"].value_counts().index.tolist()[:2]
        batter_a = int(pair[0])
        batter_b = int(pair[1]) if len(pair) > 1 else int(
            segment["non_striker_id"].dropna().iloc[0]
            if segment["non_striker_id"].notna().any()
            else batter_a
        )
        runs_a = int(segment.loc[segment["striker_id"] == batter_a, "batter_runs"].sum())
        runs_b = int(segment.loc[segment["striker_id"] == batter_b, "batter_runs"].sum())

        partnerships.append(
            Partnership(
                innings_id=int(segment["innings_id"].iloc[0]),
                wicket_number=int(wicket_no) + 1,
                batter_a_id=batter_a,
                batter_b_id=batter_b,
                runs=int(segment["total_runs"].sum()),
                balls=int(segment["is_legal_delivery"].sum()),
                start_over=int(segment["over_no"].iloc[0]),
                end_over=int(segment["over_no"].iloc[-1]),
                batter_a_runs=runs_a,
                batter_b_runs=runs_b,
                ended_by_wicket=bool(segment["is_wicket"].iloc[-1]),
            )
        )
    return partnerships


def annotate_innings(
    deliveries: pd.DataFrame, xr: ExpectedRunsModel, *, target: int | None = None
) -> pd.DataFrame:
    """Attach momentum, pressure and projected par to every ball of an innings.

    This is what the Match Momentum module renders: one pass, three series, no
    per-ball round trip to the database.
    """
    out = deliveries.sort_values("ball_sequence").copy()
    out["momentum"] = compute_momentum(out, xr)
    out["pressure_index"] = compute_pressure_index(out, target=target)
    out["projected_total"] = [
        round(xr.par_score(int(over), int(wickets), int(runs)), 1)
        for over, wickets, runs in zip(
            out["over_no"], out["wickets_cumulative"], out["runs_cumulative"]
        )
    ]
    return out
