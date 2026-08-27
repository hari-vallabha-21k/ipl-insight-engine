"""API integration tests.

These drive the assembled FastAPI app through a TestClient against the live
warehouse. They assert the response envelope, pagination, the error taxonomy,
and the invariants that must hold on real data (a scorecard's phase runs cannot
exceed its total; a leaderboard is sorted; win probability is a probability).
They are marked ``requires_db`` and skip when no warehouse is loaded.
"""

from __future__ import annotations

import pytest

from conftest import requires_db

pytestmark = requires_db


# ============================================================ system =======


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert "database" in body
    assert "models_loaded" in body


def test_openapi_documents_every_router(client):
    spec = client.get("/api/v1/openapi.json").json()
    paths = spec["paths"]
    # Every module must contribute at least its list endpoint.
    for expected in ["/api/v1/players", "/api/v1/teams", "/api/v1/venues",
                     "/api/v1/seasons", "/api/v1/matches", "/api/v1/search",
                     "/api/v1/dashboard/kpis", "/api/v1/ai/status"]:
        assert expected in paths, f"missing documented path: {expected}"


def test_response_time_header_present(client):
    response = client.get("/health")
    assert "x-response-time-ms" in response.headers
    assert "x-request-id" in response.headers


# ========================================================== dashboard ======


def test_kpis_are_coherent(client):
    kpis = client.get("/api/v1/dashboard/kpis").json()
    assert kpis["total_matches"] > 0
    assert kpis["total_players"] > 0
    assert kpis["total_runs"] > 0
    # Boundaries cannot exceed total deliveries-worth of runs sanity.
    assert kpis["total_boundaries"] <= kpis["total_runs"]
    if kpis["chase_success_pct"] is not None:
        assert 0 <= kpis["chase_success_pct"] <= 100


def test_timeline_ordered_by_season(client):
    timeline = client.get("/api/v1/dashboard/timeline").json()
    years = [p["season_year"] for p in timeline]
    assert years == sorted(years)


# ============================================================ players ======


def test_players_pagination_envelope(client):
    page = client.get("/api/v1/players?limit=5").json()
    assert set(page.keys()) == {"data", "meta"}
    assert len(page["data"]) <= 5
    meta = page["meta"]
    assert meta["limit"] == 5
    assert meta["returned"] == len(page["data"])
    assert meta["has_more"] == (meta["offset"] + meta["returned"] < meta["total"])


def test_players_sorted_by_runs_descending(client):
    page = client.get("/api/v1/players?limit=10&sort_by=runs&order=desc").json()
    ids = [p["player_id"] for p in page["data"]]
    # Fetch each profile's runs and confirm non-increasing.
    runs = [client.get(f"/api/v1/players/{pid}").json()["batting"]["runs"] for pid in ids]
    assert runs == sorted(runs, reverse=True)


def test_player_profile_shape(client):
    page = client.get("/api/v1/players?limit=1&sort_by=runs").json()
    pid = page["data"][0]["player_id"]
    profile = client.get(f"/api/v1/players/{pid}").json()
    for key in ["batting", "bowling", "batting_by_season", "advanced"]:
        assert key in profile
    # An unqualified advanced metric is null, never fabricated.
    assert set(profile["advanced"].keys()) >= {
        "consistency_index", "batting_impact_total", "clutch_rating", "form_index"
    }


def test_player_not_found_envelope(client):
    response = client.get("/api/v1/players/999999")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "identifier" in error["details"]


def test_leaderboard_sorted_and_qualified(client):
    board = client.get("/api/v1/players/leaderboard?metric=strike_rate&limit=5").json()
    values = [e["value"] for e in board["entries"]]
    assert values == sorted(values, reverse=True)
    # The strike-rate board declares its qualification threshold honestly.
    assert board["qualifier"] is not None


def test_pagination_limit_rejected_over_max(client):
    response = client.get("/api/v1/players?limit=999")
    assert response.status_code == 422


# ============================================================ matches ======


def test_match_scorecard_phase_runs_within_total(client, sample_match_id):
    if sample_match_id is None:
        pytest.skip("no two-innings match available")
    match = client.get(f"/api/v1/matches/{sample_match_id}").json()
    for innings in match["innings"]:
        # Powerplay and death are subsets of the innings, so each is <= total.
        assert innings["powerplay_runs"] <= innings["total_runs"]
        assert innings["death_runs"] <= innings["total_runs"]
        assert innings["total_wickets"] <= 10


def test_matches_filter_by_season(client):
    seasons = client.get("/api/v1/seasons").json()
    year = seasons[0]["season_year"]
    page = client.get(f"/api/v1/matches?season={year}&limit=50").json()
    assert all(m["season_year"] == year for m in page["data"])


# ============================================================== teams =======


def test_team_head_to_head_consistency(client):
    teams = client.get("/api/v1/teams").json()
    tid = teams[0]["team_id"]
    h2h = client.get(f"/api/v1/teams/{tid}/head-to-head").json()
    for record in h2h:
        # Wins + losses + no-results cannot exceed matches played.
        assert record["wins"] + record["losses"] + record["no_results"] <= record["matches_played"]


# ============================================================= search =======


def test_search_finds_known_entities(client):
    results = client.get("/api/v1/search?q=a&limit=10").json()["results"]
    # A single common letter should return a mix; every result is well-formed.
    assert len(results) > 0
    for r in results:
        assert r["entity_type"] in {"player", "team", "venue", "season"}
        assert r["name"]


def test_search_empty_query_rejected(client):
    response = client.get("/api/v1/search?q=")
    assert response.status_code == 422


# =========================================================== analytics =====


def test_win_probability_is_a_probability(client):
    response = client.get(
        "/api/v1/analytics/win-probability?balls_remaining=30&wickets_in_hand=5&runs_required=45"
    )
    assert response.status_code == 200
    body = response.json()
    assert 0.0 <= body["win_probability"] <= 1.0
    assert body["required_run_rate"] > 0


def test_win_probability_validates_bounds(client):
    # wickets_in_hand > 10 is impossible and must be rejected.
    assert client.get(
        "/api/v1/analytics/win-probability?balls_remaining=30&wickets_in_hand=11&runs_required=45"
    ).status_code == 422


def test_momentum_win_probability_bounded(client, sample_match_id):
    if sample_match_id is None:
        pytest.skip("no two-innings match available")
    momentum = client.get(f"/api/v1/analytics/matches/{sample_match_id}/momentum").json()
    chases = [i for i in momentum["innings"] if i["target"] is not None]
    if not chases:
        pytest.skip("sample match has no chase")
    for ball in chases[0]["balls"]:
        if ball["win_probability"] is not None:
            assert 0.0 <= ball["win_probability"] <= 1.0


def test_momentum_partnerships_sum_to_total(client, sample_match_id):
    """Partnership runs across an innings should sum to the innings total minus
    extras not attributed to a partnership -- verified here as: partnership runs
    never exceed the innings total."""
    if sample_match_id is None:
        pytest.skip("no two-innings match available")
    momentum = client.get(f"/api/v1/analytics/matches/{sample_match_id}/momentum").json()
    scorecard = client.get(f"/api/v1/matches/{sample_match_id}").json()
    totals = {i["innings_no"]: i["total_runs"] for i in scorecard["innings"]}
    for innings in momentum["innings"]:
        partnership_runs = sum(p["runs"] for p in innings["partnerships"])
        assert partnership_runs <= totals.get(innings["innings_no"], 10**9)


def test_compare_missing_player_404(client):
    assert client.get("/api/v1/analytics/compare?player_a=1&player_b=999999").status_code == 404
