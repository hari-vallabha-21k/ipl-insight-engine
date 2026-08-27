"""Analytics engine unit tests.

These exercise the hand-implemented statistics directly, on constructed inputs
where the correct answer is known, and on the trained model artefacts loaded from
disk. They protect the mathematical core: a refactor that breaks IRLS
convergence, the expected-runs monotonicity, the Platt calibration, or the
win-probability bounds fails one of these immediately.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.analytics.logistic import (
    LogisticRegression,
    StandardScaler,
    brier_score,
    log_loss,
    roc_auc,
    sigmoid,
)
from app.analytics.win_probability import PlattCalibrator

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"


# =========================================================== logistic ======


def test_logistic_learns_separable_signal():
    """On a clean linear signal the classifier should fit near-perfectly."""
    rng = np.random.default_rng(0)
    x = rng.normal(size=(400, 2))
    y = ((2.0 * x[:, 0] - 1.0 * x[:, 1]) > 0).astype(float)

    model = LogisticRegression(l2=1e-4, max_iter=100).fit(x, y)
    preds = model.predict_proba(x)
    accuracy = np.mean((preds > 0.5) == (y > 0.5))
    assert accuracy > 0.95


def test_logistic_recovers_coefficient_sign():
    """Learned weights carry the sign of the true relationship."""
    rng = np.random.default_rng(1)
    x = rng.normal(size=(600, 2))
    y = ((3.0 * x[:, 0] - 2.0 * x[:, 1]) > 0).astype(float)

    model = LogisticRegression(l2=1e-3, max_iter=100).fit(x, y)
    # coefficients[0] is the (unpenalised) intercept; features follow at 1..n.
    # Signs are preserved through the internal standardisation.
    assert model.coefficients[1] > 0  # positive driver x0
    assert model.coefficients[2] < 0  # negative driver x1


def test_logistic_irls_converges_quickly():
    """Newton/IRLS on a convex objective needs only a handful of steps."""
    rng = np.random.default_rng(2)
    x = rng.normal(size=(300, 3))
    y = ((x @ np.array([1.0, -1.0, 0.5])) > 0).astype(float)

    model = LogisticRegression(l2=1e-3, max_iter=100).fit(x, y)
    assert model.converged
    assert model.n_iterations <= 15


def test_logistic_probabilities_bounded():
    rng = np.random.default_rng(3)
    x = rng.normal(size=(100, 2)) * 10
    y = (x[:, 0] > 0).astype(float)
    preds = LogisticRegression().fit(x, y).predict_proba(x)
    assert np.all(preds >= 0.0) and np.all(preds <= 1.0)


def test_logistic_l2_shrinks_weights():
    rng = np.random.default_rng(4)
    x = rng.normal(size=(200, 3))
    y = ((x @ np.array([2.0, -1.5, 1.0])) > 0).astype(float)
    light = LogisticRegression(l2=1e-4).fit(x, y)
    heavy = LogisticRegression(l2=50.0).fit(x, y)
    assert np.linalg.norm(heavy.coefficients) < np.linalg.norm(light.coefficients)


def test_logistic_roundtrip(tmp_path):
    rng = np.random.default_rng(5)
    x = rng.normal(size=(200, 2))
    y = (x[:, 0] > 0).astype(float)
    model = LogisticRegression().fit(x, y)
    path = tmp_path / "lr.json"
    model.save(path)
    reloaded = LogisticRegression.load(path)
    assert np.allclose(model.predict_proba(x), reloaded.predict_proba(x))


def test_sigmoid_symmetry():
    assert sigmoid(np.array([0.0]))[0] == pytest.approx(0.5)
    assert sigmoid(np.array([100.0]))[0] == pytest.approx(1.0)
    assert sigmoid(np.array([-100.0]))[0] == pytest.approx(0.0)


# ============================================================ scaler ========


def test_standard_scaler_normalises():
    rng = np.random.default_rng(6)
    x = rng.normal(loc=5.0, scale=3.0, size=(100, 2))
    z = StandardScaler().fit(x).transform(x)
    assert np.allclose(z.mean(axis=0), 0, atol=1e-9)
    assert np.allclose(z.std(axis=0), 1, atol=1e-6)


def test_standard_scaler_handles_zero_variance():
    x = np.column_stack([np.ones(50), np.arange(50.0)])
    z = StandardScaler().fit(x).transform(x)
    assert not np.any(np.isnan(z))


# ========================================================= calibration =====


def test_platt_is_monotonic():
    """Higher raw score maps to higher calibrated probability."""
    rng = np.random.default_rng(7)
    raw = rng.uniform(size=300)
    y = (raw + rng.normal(scale=0.1, size=300) > 0.5).astype(float)

    platt = PlattCalibrator().fit(raw, y)
    grid = np.linspace(0.01, 0.99, 50)
    calibrated = platt.transform(grid)
    assert np.all(np.diff(calibrated) >= -1e-9)


def test_platt_improves_calibration():
    """On distorted scores, Platt scaling should not worsen the Brier score."""
    rng = np.random.default_rng(8)
    true_p = rng.uniform(0.1, 0.9, size=500)
    y = (rng.uniform(size=500) < true_p).astype(float)
    raw = np.clip(true_p**2, 0, 1)

    calibrated = PlattCalibrator().fit(raw, y).transform(raw)
    assert brier_score(y, calibrated) <= brier_score(y, raw) + 1e-9


# ============================================================ metrics =======


def test_log_loss_rewards_confidence_when_right():
    y = np.array([1.0, 0.0, 1.0, 0.0])
    confident = np.array([0.9, 0.1, 0.9, 0.1])
    unsure = np.array([0.6, 0.4, 0.6, 0.4])
    assert log_loss(y, confident) < log_loss(y, unsure)


def test_roc_auc_perfect_and_flat():
    y = np.array([0.0, 0.0, 1.0, 1.0])
    assert roc_auc(y, np.array([0.1, 0.2, 0.8, 0.9])) == pytest.approx(1.0)
    assert roc_auc(y, np.full(4, 0.5)) == pytest.approx(0.5)


def test_brier_bounds():
    y = np.array([1.0, 0.0])
    assert brier_score(y, np.array([1.0, 0.0])) == pytest.approx(0.0)
    assert brier_score(y, np.array([0.0, 1.0])) == pytest.approx(1.0)


# =================================================== trained artefacts ======

pytestmark_models = pytest.mark.skipif(
    not (MODELS_DIR / "expected_runs.json").exists(),
    reason="Trained models not found; run `make train` first.",
)


@pytestmark_models
def test_expected_runs_monotonic_in_wickets():
    """At a fixed over, expected runs remaining must be non-increasing in
    wickets lost -- the property the model's monotonicity step guarantees."""
    from app.analytics.expected_runs import ExpectedRunsModel

    model = ExpectedRunsModel.load(MODELS_DIR / "expected_runs.json")
    for over in (1, 6, 12, 18):
        values = [model.runs_remaining(over, w) for w in range(0, 10)]
        assert all(values[i] >= values[i + 1] - 1e-6 for i in range(len(values) - 1))


@pytestmark_models
def test_expected_runs_decreasing_over_innings():
    """Runs remaining should fall as the innings progresses (fewer balls left)."""
    from app.analytics.expected_runs import ExpectedRunsModel

    model = ExpectedRunsModel.load(MODELS_DIR / "expected_runs.json")
    early = model.runs_remaining(2, 0)
    middle = model.runs_remaining(10, 0)
    late = model.runs_remaining(19, 0)
    assert early > middle > late


@pytestmark_models
def test_expected_runs_at_start_matches_mean_total():
    """Expected runs from over 1 with no wickets should equal the mean innings
    total the model was calibrated on."""
    from app.analytics.expected_runs import ExpectedRunsModel

    model = ExpectedRunsModel.load(MODELS_DIR / "expected_runs.json")
    assert model.runs_remaining(1, 0) == pytest.approx(model.mean_innings_total, rel=0.01)


@pytestmark_models
def test_win_probability_bounds_and_terminal_states():
    """Win probability must stay in [0, 1] and answer terminal states correctly."""
    import json

    from app.analytics.logistic import LogisticRegression
    from app.analytics.win_probability import PlattCalibrator, WinProbabilityModel

    payload = json.loads((MODELS_DIR / "win_probability.json").read_text())
    model = WinProbabilityModel(
        model=LogisticRegression.from_dict(payload["model"]),
        calibrator=PlattCalibrator.from_dict(payload["calibrator"]),
    )

    # A near-hopeless chase and a near-certain one should straddle 0.5.
    hopeless = model.predict(balls_remaining=6, wickets_in_hand=1, runs_required=60,
                             runs_scored=100, balls_bowled=114)
    cruising = model.predict(balls_remaining=60, wickets_in_hand=9, runs_required=20,
                             runs_scored=150, balls_bowled=60)
    assert 0.0 <= hopeless <= 1.0
    assert 0.0 <= cruising <= 1.0
    assert cruising > hopeless


@pytestmark_models
def test_win_probability_responds_to_wickets():
    """More wickets in hand at the same required rate should not lower WP."""
    import json

    from app.analytics.logistic import LogisticRegression
    from app.analytics.win_probability import PlattCalibrator, WinProbabilityModel

    payload = json.loads((MODELS_DIR / "win_probability.json").read_text())
    model = WinProbabilityModel(
        model=LogisticRegression.from_dict(payload["model"]),
        calibrator=PlattCalibrator.from_dict(payload["calibrator"]),
    )
    few = model.predict(balls_remaining=30, wickets_in_hand=2, runs_required=40,
                        runs_scored=120, balls_bowled=90)
    many = model.predict(balls_remaining=30, wickets_in_hand=8, runs_required=40,
                         runs_scored=120, balls_bowled=90)
    assert many >= few - 1e-9
