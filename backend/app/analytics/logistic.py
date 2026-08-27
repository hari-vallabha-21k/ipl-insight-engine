"""Regularised logistic regression, fitted by IRLS, plus evaluation metrics.

Implemented directly rather than pulled from scikit-learn, for two reasons that
are architectural rather than stylistic:

1. **Runtime weight.** The win-probability model is served on every ball of the
   match explorer. Shipping scikit-learn and SciPy into the API container adds
   roughly 100 MB for what is, at inference time, a dot product and a sigmoid.
   Training happens offline; the deployed artefact is a JSON file of coefficients
   and the runtime dependency is numpy alone.
2. **Auditability.** A portfolio project claiming a win-probability model should
   be able to show the fitting procedure, the regularisation, and the
   calibration -- not just a call to ``.fit()``.

Fitting uses Newton-Raphson (IRLS), which converges in ~6-8 iterations for a
well-conditioned design of this size, rather than the hundreds of epochs
gradient descent would need. The intercept is deliberately excluded from the L2
penalty: shrinking it would bias the base rate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

EPSILON = 1e-12


def sigmoid(z: np.ndarray) -> np.ndarray:
    """Numerically stable logistic function.

    The naive ``1/(1+exp(-z))`` overflows for large negative ``z``. Splitting on
    the sign keeps every ``exp`` argument non-positive.
    """
    out = np.empty_like(z, dtype=float)
    positive = z >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-z[positive]))
    exp_z = np.exp(z[~positive])
    out[~positive] = exp_z / (1.0 + exp_z)
    return out


@dataclass
class StandardScaler:
    """Zero-mean unit-variance scaling, persisted with the model.

    Necessary because the features live on wildly different scales -- balls
    remaining (0-120), required run rate (0-36), wickets in hand (0-10). Without
    scaling the L2 penalty would punish the small-scale features far harder than
    the large-scale ones, which is arbitrary.
    """

    mean: np.ndarray = field(default_factory=lambda: np.zeros(0))
    scale: np.ndarray = field(default_factory=lambda: np.ones(0))

    def fit(self, X: np.ndarray) -> "StandardScaler":
        self.mean = X.mean(axis=0)
        std = X.std(axis=0)
        # A constant column has zero variance; dividing would produce NaN.
        self.scale = np.where(std < EPSILON, 1.0, std)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mean) / self.scale

    def fit_transform(self, X: np.ndarray) -> np.ndarray:
        return self.fit(X).transform(X)


@dataclass
class LogisticRegression:
    """Binary logistic regression with L2 regularisation, fitted by IRLS."""

    l2: float = 1.0
    max_iter: int = 50
    tolerance: float = 1e-8
    coefficients: np.ndarray = field(default_factory=lambda: np.zeros(0))
    feature_names: list[str] = field(default_factory=list)
    scaler: StandardScaler = field(default_factory=StandardScaler)
    n_iterations: int = 0
    converged: bool = False

    # ------------------------------------------------------------------ fit
    def fit(self, X: np.ndarray, y: np.ndarray, feature_names: list[str] | None = None) -> "LogisticRegression":
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        self.feature_names = feature_names or [f"x{i}" for i in range(X.shape[1])]

        Z = self.scaler.fit_transform(X)
        design = np.hstack([np.ones((Z.shape[0], 1)), Z])
        n_features = design.shape[1]

        # Penalty matrix: intercept (index 0) is left unpenalised.
        penalty = np.eye(n_features) * self.l2
        penalty[0, 0] = 0.0

        w = np.zeros(n_features)
        previous_loss = np.inf

        for iteration in range(1, self.max_iter + 1):
            eta = design @ w
            p = sigmoid(eta)
            # Weights vanish as p approaches 0 or 1, making the Hessian
            # singular; flooring them keeps the Newton step well defined.
            W = np.clip(p * (1.0 - p), 1e-10, None)

            gradient = design.T @ (y - p) - penalty @ w
            hessian = (design.T * W) @ design + penalty
            # Ridge on the Hessian itself guards against separation, where the
            # curvature collapses and the step would diverge.
            hessian[np.diag_indices_from(hessian)] += 1e-10

            try:
                step = np.linalg.solve(hessian, gradient)
            except np.linalg.LinAlgError:
                step = np.linalg.lstsq(hessian, gradient, rcond=None)[0]

            w = w + step
            loss = self._penalised_loss(design, y, w, penalty)
            self.n_iterations = iteration
            if abs(previous_loss - loss) < self.tolerance:
                self.converged = True
                break
            previous_loss = loss

        self.coefficients = w
        return self

    def _penalised_loss(self, design: np.ndarray, y: np.ndarray, w: np.ndarray, penalty: np.ndarray) -> float:
        p = np.clip(sigmoid(design @ w), EPSILON, 1 - EPSILON)
        nll = -np.sum(y * np.log(p) + (1 - y) * np.log(1 - p))
        return float(nll + 0.5 * w @ penalty @ w)

    # -------------------------------------------------------------- predict
    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        X = np.atleast_2d(np.asarray(X, dtype=float))
        Z = self.scaler.transform(X)
        design = np.hstack([np.ones((Z.shape[0], 1)), Z])
        return sigmoid(design @ self.coefficients)

    def odds_ratios(self) -> dict[str, float]:
        """Per-feature multiplicative effect of a one-standard-deviation move.

        Reported on the scaled features, which is the only honest reading: the
        coefficients were fitted on scaled inputs, so an unscaled odds ratio
        would misstate the effect size.
        """
        return {
            name: float(np.exp(coefficient))
            for name, coefficient in zip(self.feature_names, self.coefficients[1:])
        }

    # ------------------------------------------------------------ persistence
    def to_dict(self) -> dict:
        return {
            "model": "logistic_regression",
            "l2": self.l2,
            "converged": self.converged,
            "n_iterations": self.n_iterations,
            "feature_names": self.feature_names,
            "coefficients": self.coefficients.tolist(),
            "scaler_mean": self.scaler.mean.tolist(),
            "scaler_scale": self.scaler.scale.tolist(),
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "LogisticRegression":
        model = cls(l2=payload["l2"])
        model.feature_names = payload["feature_names"]
        model.coefficients = np.array(payload["coefficients"], dtype=float)
        model.scaler = StandardScaler(
            mean=np.array(payload["scaler_mean"], dtype=float),
            scale=np.array(payload["scaler_scale"], dtype=float),
        )
        model.converged = payload.get("converged", True)
        model.n_iterations = payload.get("n_iterations", 0)
        return model

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "LogisticRegression":
        return cls.from_dict(json.loads(Path(path).read_text()))


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


def log_loss(y: np.ndarray, p: np.ndarray) -> float:
    p = np.clip(p, EPSILON, 1 - EPSILON)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier_score(y: np.ndarray, p: np.ndarray) -> float:
    """Mean squared error of the probabilities. Lower is better."""
    return float(np.mean((p - y) ** 2))


def roc_auc(y: np.ndarray, p: np.ndarray) -> float:
    """AUC via the Mann-Whitney U identity, with correct handling of ties.

    Computed from rank statistics rather than by sweeping thresholds: it is
    exact, O(n log n), and needs no threshold grid.
    """
    y = np.asarray(y)
    positives, negatives = int(y.sum()), int((1 - y).sum())
    if positives == 0 or negatives == 0:
        return float("nan")
    order = np.argsort(p, kind="mergesort")
    ranks = np.empty(len(p), dtype=float)
    ranks[order] = np.arange(1, len(p) + 1)

    # Average the ranks within each group of tied probabilities, otherwise ties
    # inflate or deflate AUC depending on sort order.
    sorted_p = p[order]
    start = 0
    for index in range(1, len(sorted_p) + 1):
        if index == len(sorted_p) or sorted_p[index] != sorted_p[start]:
            if index - start > 1:
                ranks[order[start:index]] = ranks[order[start:index]].mean()
            start = index

    return float((ranks[y == 1].sum() - positives * (positives + 1) / 2) / (positives * negatives))


def accuracy(y: np.ndarray, p: np.ndarray, threshold: float = 0.5) -> float:
    return float(np.mean((p >= threshold).astype(int) == y))


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    """Predicted vs observed frequency per probability decile.

    The metric that actually matters for a win-probability display. A model can
    have excellent AUC and still be badly calibrated -- and a scoreboard that
    says "72%" when the real frequency is 55% is worse than no number at all.
    """
    edges = np.linspace(0.0, 1.0, bins + 1)
    rows: list[dict] = []
    for lower, upper in zip(edges[:-1], edges[1:]):
        mask = (p >= lower) & (p < upper if upper < 1.0 else p <= upper)
        if not mask.any():
            continue
        rows.append(
            {
                "bin": f"{lower:.1f}-{upper:.1f}",
                "n": int(mask.sum()),
                "predicted": round(float(p[mask].mean()), 4),
                "observed": round(float(y[mask].mean()), 4),
                "gap": round(float(p[mask].mean() - y[mask].mean()), 4),
            }
        )
    return rows


def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Sample-weighted mean absolute gap between predicted and observed."""
    table = calibration_table(y, p, bins)
    total = sum(row["n"] for row in table)
    if total == 0:
        return float("nan")
    return float(sum(row["n"] * abs(row["gap"]) for row in table) / total)


def evaluate(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    return {
        "n": int(len(y)),
        "base_rate": round(float(np.mean(y)), 4),
        "log_loss": round(log_loss(y, p), 4),
        "brier": round(brier_score(y, p), 4),
        "auc": round(roc_auc(y, p), 4),
        "accuracy": round(accuracy(y, p), 4),
        "ece": round(expected_calibration_error(y, p), 4),
    }
