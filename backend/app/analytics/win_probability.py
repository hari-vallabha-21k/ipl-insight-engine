"""Win probability for the chasing side.

Scope is deliberately the second innings only. A first-innings win probability
requires modelling both the total *and* the chase, which compounds two error
sources; every serious implementation (Cricviz, ESPN's forecast) treats the
chase as the tractable problem and it is the one the Match Momentum module needs.

**Features.** Six, chosen to be state-describing rather than outcome-leaking:

    balls_remaining        how much time is left
    wickets_in_hand        how much batting resource is left
    runs_required          how far there is to go
    required_run_rate      the two above, combined into the rate that matters
    current_run_rate       how the chase has actually gone so far
    runs_required_per_wicket  runs still needed per remaining batter

Note what is *absent*: team identity, player identity, and the final margin. The
first two would let the model learn "Mumbai usually win" rather than "this state
usually wins", which is a different and less useful question. The third is
outright leakage.

**Validation is temporal, not random.** A random split leaks: two deliveries from
the same innings are highly correlated, so a randomly held-out ball is nearly
memorised from its neighbours, and reported accuracy becomes meaningless. Seasons
are split chronologically -- train on earlier, validate on later -- which is both
honest and the way the model would actually be used.

**Calibration is reported alongside accuracy.** A win-probability display that
says 72% when the observed frequency is 55% is worse than showing nothing, and
AUC alone will not catch that.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.analytics.logistic import (
    LogisticRegression,
    calibration_table,
    evaluate,
    sigmoid,
)

FEATURE_NAMES: list[str] = [
    "balls_remaining",
    "wickets_in_hand",
    "runs_required",
    "required_run_rate",
    "current_run_rate",
    "runs_required_per_wicket",
]

TOTAL_BALLS = 120


def build_chase_features(deliveries: pd.DataFrame, innings: pd.DataFrame) -> pd.DataFrame:
    """Assemble the per-ball chase state and the eventual outcome.

    One row per delivery of every completed second innings. The label is whether
    the chasing side went on to win, which is constant within an innings -- that
    is exactly why the split must be by season and not by row.
    """
    chases = innings[
        (innings["innings_no"] == 2)
        & (~innings["is_super_over"])
        & (innings["result_type"] != "no_result")
        & (innings["target"].notna())
    ].copy()

    if chases.empty:
        raise ValueError("No completed chases available to fit win probability.")

    chases["chase_won"] = (chases["winner_id"] == chases["batting_team_id"]).astype(int)
    # season_year already travels with the deliveries frame; re-joining it here
    # would collide on the column name.
    meta = chases.set_index("innings_id")[["target", "chase_won"]]

    balls = deliveries[deliveries["innings_id"].isin(meta.index)].copy()
    balls = balls.join(meta, on="innings_id")

    # State *before* each delivery. The cumulative columns are inclusive of the
    # current ball, so using them directly would leak this ball's outcome into
    # the features that are meant to predict it.
    grouped = balls.groupby("innings_id", sort=False)
    balls["runs_before"] = grouped["runs_cumulative"].shift(1).fillna(0).astype(int)
    balls["wickets_before"] = grouped["wickets_cumulative"].shift(1).fillna(0).astype(int)
    balls["legal_before"] = (
        grouped["legal_ball_sequence"].shift(1).fillna(0).astype(int)
    )

    balls["balls_remaining"] = (TOTAL_BALLS - balls["legal_before"]).clip(lower=1)
    balls["wickets_in_hand"] = (10 - balls["wickets_before"]).clip(lower=0)
    balls["runs_required"] = (balls["target"] - balls["runs_before"]).clip(lower=0)
    balls["required_run_rate"] = (
        6.0 * balls["runs_required"] / balls["balls_remaining"]
    ).clip(upper=36.0)
    balls["current_run_rate"] = np.where(
        balls["legal_before"] > 0, 6.0 * balls["runs_before"] / balls["legal_before"], 0.0
    )
    balls["runs_required_per_wicket"] = (
        balls["runs_required"] / balls["wickets_in_hand"].replace(0, np.nan)
    ).fillna(balls["runs_required"]).clip(upper=200.0)

    columns = ["innings_id", "season_year", "chase_won", *FEATURE_NAMES]
    return balls[columns].reset_index(drop=True)


@dataclass
class PlattCalibrator:
    """Platt scaling: a 1-D logistic fitted on held-out scores.

    Raw logistic output discriminates well here (AUC ~0.93) but is
    systematically over-confident in the middle of the range. The cause is not
    the fit -- it is effective sample size. Every ball in an innings carries the
    same label, so 10k rows of chase state represent only as many *independent*
    outcomes as there are innings. The model sees far less information than the
    row count suggests and over-fits the confident regions.

    Platt scaling corrects the mapping from score to probability without
    touching the ranking, using a split the base model never saw. It is a
    two-parameter fit, which is what makes it safe on a sample this thin --
    isotonic regression is more flexible and would over-fit here.
    """

    a: float = 1.0
    b: float = 0.0
    fitted: bool = False

    def fit(self, probabilities: np.ndarray, y: np.ndarray) -> "PlattCalibrator":
        # Work in log-odds space so the correction is a linear rescaling.
        p = np.clip(probabilities, 1e-6, 1 - 1e-6)
        logit = np.log(p / (1 - p)).reshape(-1, 1)
        calibrator = LogisticRegression(l2=1e-3).fit(logit, y, feature_names=["logit"])
        # Undo the scaler so a and b apply directly to raw log-odds.
        scale = calibrator.scaler.scale[0]
        mean = calibrator.scaler.mean[0]
        self.a = float(calibrator.coefficients[1] / scale)
        self.b = float(calibrator.coefficients[0] - calibrator.coefficients[1] * mean / scale)
        self.fitted = True
        return self

    def transform(self, probabilities: np.ndarray) -> np.ndarray:
        if not self.fitted:
            return probabilities
        p = np.clip(probabilities, 1e-6, 1 - 1e-6)
        return sigmoid(self.a * np.log(p / (1 - p)) + self.b)

    def to_dict(self) -> dict:
        return {"a": self.a, "b": self.b, "fitted": self.fitted}

    @classmethod
    def from_dict(cls, payload: dict) -> "PlattCalibrator":
        return cls(a=payload["a"], b=payload["b"], fitted=payload["fitted"])


@dataclass
class WinProbabilityModel:
    """Thin wrapper giving the raw logistic model a cricket-shaped interface."""

    model: LogisticRegression
    calibrator: PlattCalibrator = field(default_factory=PlattCalibrator)
    train_seasons: tuple[int, ...] = ()
    calibration_seasons: tuple[int, ...] = ()
    validation_seasons: tuple[int, ...] = ()
    metrics: dict | None = None

    def predict(
        self,
        *,
        balls_remaining: int,
        wickets_in_hand: int,
        runs_required: int,
        runs_scored: int = 0,
        balls_bowled: int = 0,
    ) -> float:
        """Probability that the chasing side wins from this state.

        Terminal states are answered by the rules of cricket rather than by the
        model: the target being reached is a win with certainty, and no wickets
        or no balls left with runs still required is a loss with certainty. A
        statistical model asked to extrapolate to those boundaries will return
        0.97 or 0.02, which looks broken on a scoreboard.
        """
        if runs_required <= 0:
            return 1.0
        if wickets_in_hand <= 0 or balls_remaining <= 0:
            return 0.0

        required_rate = min(6.0 * runs_required / max(balls_remaining, 1), 36.0)
        current_rate = 6.0 * runs_scored / balls_bowled if balls_bowled > 0 else 0.0
        per_wicket = min(runs_required / max(wickets_in_hand, 1), 200.0)

        features = np.array(
            [[
                balls_remaining,
                wickets_in_hand,
                runs_required,
                required_rate,
                current_rate,
                per_wicket,
            ]],
            dtype=float,
        )
        raw = self.model.predict_proba(features)
        return float(np.clip(self.calibrator.transform(raw)[0], 0.001, 0.999))

    def predict_frame(self, features: pd.DataFrame) -> np.ndarray:
        raw = self.model.predict_proba(features[FEATURE_NAMES].to_numpy(dtype=float))
        return self.calibrator.transform(raw)


def train_win_probability(
    features: pd.DataFrame, *, l2: float = 1.0
) -> WinProbabilityModel:
    """Three-way temporal split: fit, calibrate, then evaluate.

    The calibration seasons are held out from fitting and the validation seasons
    from both, so the reported metrics are earned on data neither stage has seen.
    With too few seasons for three splits, calibration is skipped rather than
    fitted on the training data, which would defeat its purpose.
    """
    seasons = sorted(int(s) for s in features["season_year"].unique())
    if len(seasons) < 2:
        raise ValueError("Need at least two seasons for a temporal split.")

    if len(seasons) >= 4:
        n_hold = max(1, len(seasons) // 4)
        train_seasons = tuple(seasons[: -2 * n_hold])
        calibration_seasons = tuple(seasons[-2 * n_hold : -n_hold])
        validation_seasons = tuple(seasons[-n_hold:])
    else:
        train_seasons = tuple(seasons[:-1])
        calibration_seasons = ()
        validation_seasons = tuple(seasons[-1:])

    def split(years: tuple[int, ...]) -> tuple[np.ndarray, np.ndarray]:
        subset = features[features["season_year"].isin(years)]
        return (
            subset[FEATURE_NAMES].to_numpy(dtype=float),
            subset["chase_won"].to_numpy(dtype=float),
        )

    X_train, y_train = split(train_seasons)
    model = LogisticRegression(l2=l2).fit(X_train, y_train, feature_names=FEATURE_NAMES)

    calibrator = PlattCalibrator()
    if calibration_seasons:
        X_cal, y_cal = split(calibration_seasons)
        calibrator.fit(model.predict_proba(X_cal), y_cal)

    X_val, y_val = split(validation_seasons)
    p_val_raw = model.predict_proba(X_val)
    p_val = calibrator.transform(p_val_raw)

    metrics = {
        "train": evaluate(y_train, calibrator.transform(model.predict_proba(X_train))),
        "validation_uncalibrated": evaluate(y_val, p_val_raw),
        "validation": evaluate(y_val, p_val),
        "calibration": calibration_table(y_val, p_val),
        "odds_ratios": model.odds_ratios(),
        "converged": model.converged,
        "n_iterations": model.n_iterations,
        "effective_sample_innings": int(features["innings_id"].nunique()),
    }

    return WinProbabilityModel(
        model=model,
        calibrator=calibrator,
        train_seasons=train_seasons,
        calibration_seasons=calibration_seasons,
        validation_seasons=validation_seasons,
        metrics=metrics,
    )
