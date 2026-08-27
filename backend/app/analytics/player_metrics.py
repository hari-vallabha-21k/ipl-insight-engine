"""Player-level derived metrics.

Each of these answers a question raw aggregates cannot. Every one applies a
qualification threshold, because rate statistics on tiny samples are not just
noisy -- they are systematically flattering, since a two-innings sample is far
more likely to produce an extreme average than a fifty-innings one.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.analytics.expected_runs import ExpectedRunsModel

MIN_INNINGS_FOR_CONSISTENCY = 10
MIN_BALLS_FOR_CLUTCH = 100
MIN_BALLS_FOR_IMPACT = 60
FORM_WINDOW_INNINGS = 10


def consistency_index(batting_innings: pd.DataFrame) -> pd.DataFrame:
    """Inverted coefficient of variation of per-innings runs, scaled 0-100.

        Consistency = 100 × (1 − σ/μ)

    A batter averaging 35 with scores of 30-40 every time is more valuable to a
    middle order than one averaging 35 via alternating ducks and centuries; a
    batting average alone cannot tell them apart.

    Two deliberate choices:

    * The **sample** standard deviation (ddof=1) is used. With ten innings the
      population form understates dispersion by a meaningful amount.
    * The result is **floored at 0**, not allowed to go negative. σ > μ happens
      for genuinely erratic tail-enders and the negative number is not
      interpretable on a 0-100 display.
    """
    grouped = batting_innings.groupby("player_id")["runs"]
    summary = pd.DataFrame(
        {
            "innings": grouped.size(),
            "mean_runs": grouped.mean(),
            "std_runs": grouped.std(ddof=1),
            "total_runs": grouped.sum(),
        }
    )
    qualified = summary[summary["innings"] >= MIN_INNINGS_FOR_CONSISTENCY].copy()
    cv = qualified["std_runs"] / qualified["mean_runs"].replace(0, np.nan)
    qualified["consistency_index"] = (100 * (1 - cv)).clip(lower=0).round(2)
    return qualified.dropna(subset=["consistency_index"]).sort_values(
        "consistency_index", ascending=False
    )


def batting_impact(
    deliveries: pd.DataFrame, xr: ExpectedRunsModel
) -> pd.DataFrame:
    """Runs scored above the phase- and wickets-adjusted baseline, per player.

        Impact = Σ (runs_on_ball − xR_per_ball(phase, wickets_at_the_time))

    This is the metric strike rate should have been. A strike rate of 130 is
    excellent in the powerplay and mediocre at the death; measuring against xR
    prices that difference in automatically.

    Reported both as a total (career value) and per 100 balls (rate), because the
    two rank very differently and conflating them is how a 20-ball cameo player
    ends up topping a leaderboard.
    """
    faced = deliveries[deliveries["extras_type"] != "wide"].copy()
    expected = np.array(
        [
            xr.runs_per_ball(phase, wickets)
            for phase, wickets in zip(faced["phase"], faced["wickets_cumulative"])
        ]
    )
    # Only the batter's own runs count towards their impact -- byes and wides
    # accrue to the team, not the striker.
    faced["surplus"] = faced["batter_runs"].to_numpy(dtype=float) - expected

    grouped = faced.groupby("striker_id")
    summary = pd.DataFrame(
        {
            "balls_faced": grouped.size(),
            "runs": grouped["batter_runs"].sum(),
            "impact_total": grouped["surplus"].sum().round(2),
        }
    )
    summary = summary[summary["balls_faced"] >= MIN_BALLS_FOR_IMPACT].copy()
    summary["impact_per_100_balls"] = (
        100 * summary["impact_total"] / summary["balls_faced"]
    ).round(2)
    summary.index.name = "player_id"
    return summary.sort_values("impact_total", ascending=False)


def bowling_impact(
    deliveries: pd.DataFrame, xr: ExpectedRunsModel
) -> pd.DataFrame:
    """Runs *prevented* against the baseline. Sign-flipped batting impact.

    Wides and no-balls are charged to the bowler here, unlike batting impact,
    which matches the runs-conceded convention used everywhere else.
    """
    balls = deliveries.copy()
    expected = np.array(
        [
            xr.runs_per_ball(phase, wickets)
            for phase, wickets in zip(balls["phase"], balls["wickets_cumulative"])
        ]
    )
    charged = balls["batter_runs"].to_numpy(dtype=float) + np.where(
        balls["extras_type"].isin(["wide", "no_ball"]),
        balls["extra_runs"].to_numpy(dtype=float),
        0.0,
    )
    balls["prevented"] = expected - charged

    grouped = balls.groupby("bowler_id")
    summary = pd.DataFrame(
        {
            "balls_bowled": grouped["is_legal_delivery"].sum(),
            "wickets": grouped["is_wicket"].sum(),
            "impact_total": grouped["prevented"].sum().round(2),
        }
    )
    summary = summary[summary["balls_bowled"] >= MIN_BALLS_FOR_IMPACT].copy()
    summary["impact_per_100_balls"] = (
        100 * summary["impact_total"] / summary["balls_bowled"]
    ).round(2)
    summary.index.name = "player_id"
    return summary.sort_values("impact_total", ascending=False)


def clutch_rating(
    deliveries: pd.DataFrame, pressure_by_delivery: pd.Series
) -> pd.DataFrame:
    """Strike rate under pressure relative to the player's own baseline.

        Clutch = SR(high-pressure balls) / SR(all balls)

    Self-referential by design. Comparing a player's pressure performance to the
    *league* average would mostly re-measure how good they are; comparing it to
    their own baseline isolates whether they rise when it matters.

    "High pressure" is the top quartile of the pressure index across the loaded
    data, computed empirically rather than fixed at a constant, so the threshold
    adapts to the dataset.
    """
    faced = deliveries[deliveries["extras_type"] != "wide"].copy()
    faced["pressure"] = pressure_by_delivery.reindex(faced.index)
    faced = faced.dropna(subset=["pressure"])
    if faced.empty:
        return pd.DataFrame(
            columns=["balls_faced", "baseline_sr", "pressure_sr", "clutch_rating"]
        )

    threshold = float(faced["pressure"].quantile(0.75))
    grouped = faced.groupby("striker_id")

    baseline = pd.DataFrame(
        {"balls_faced": grouped.size(), "runs": grouped["batter_runs"].sum()}
    )
    baseline["baseline_sr"] = 100 * baseline["runs"] / baseline["balls_faced"]

    under = faced[faced["pressure"] >= threshold].groupby("striker_id")
    pressure = pd.DataFrame(
        {"pressure_balls": under.size(), "pressure_runs": under["batter_runs"].sum()}
    )
    pressure["pressure_sr"] = 100 * pressure["pressure_runs"] / pressure["pressure_balls"]

    merged = baseline.join(pressure, how="inner")
    merged = merged[
        (merged["balls_faced"] >= MIN_BALLS_FOR_CLUTCH) & (merged["pressure_balls"] >= 30)
    ].copy()
    merged["clutch_rating"] = (
        merged["pressure_sr"] / merged["baseline_sr"].replace(0, np.nan)
    ).round(3)
    merged["pressure_threshold"] = round(threshold, 4)
    merged.index.name = "player_id"
    return merged.dropna(subset=["clutch_rating"]).sort_values(
        "clutch_rating", ascending=False
    )


def form_index(
    batting_innings: pd.DataFrame, *, window: int = FORM_WINDOW_INNINGS
) -> pd.DataFrame:
    """Recent scoring relative to career baseline, over the last N innings.

        Form = (mean runs over last N innings) / (career mean runs)

    Above 1.0 means in form. Requires the innings frame to carry ``match_id`` so
    that "recent" is ordered chronologically rather than by insertion.
    """
    ordered = batting_innings.sort_values(["player_id", "match_id"])
    career_mean = ordered.groupby("player_id")["runs"].mean()
    recent = ordered.groupby("player_id").tail(window).groupby("player_id")

    summary = pd.DataFrame(
        {
            "recent_innings": recent.size(),
            "recent_mean": recent["runs"].mean(),
            "career_mean": career_mean,
        }
    )
    summary = summary[summary["recent_innings"] >= 5].copy()
    summary["form_index"] = (
        summary["recent_mean"] / summary["career_mean"].replace(0, np.nan)
    ).round(3)
    summary.index.name = "player_id"
    return summary.dropna(subset=["form_index"]).sort_values(
        "form_index", ascending=False
    )
