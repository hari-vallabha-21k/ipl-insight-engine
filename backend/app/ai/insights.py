"""Insight builders: turn computed analytics into grounded narrative facts.

This module is where the "AI" feature earns trust. For each narrative kind it
runs real queries and real analytics, assembles a list of already-true,
already-formatted factual statements, and hands them to the provider. The
provider phrases; this module supplies the substance. Nothing downstream can
introduce a number that did not originate here.

Each builder returns an ``InsightRequest`` so the provider is interchangeable.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.provider import InsightRequest
from app.core.exceptions import NotFoundError


class InsightBuilder:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------- match
    def match_report(self, match_id: int) -> InsightRequest:
        """A match narrative grounded in the result, margins and phase scoring."""
        match = self.db.execute(
            text(
                """
                SELECT m.match_id, m.season_year, m.result_type::text AS result_type,
                       m.result_margin, m.winner_id,
                       tw.team_name AS winner_name, v.venue_name, v.city,
                       t1.team_name AS team1_name, t2.team_name AS team2_name,
                       m.toss_winner_id, tt.team_name AS toss_winner_name,
                       m.toss_decision::text AS toss_decision,
                       pom.player_name AS pom_name
                FROM matches m
                JOIN venues v ON v.venue_id = m.venue_id
                JOIN teams t1 ON t1.team_id = m.team1_id
                JOIN teams t2 ON t2.team_id = m.team2_id
                LEFT JOIN teams tw ON tw.team_id = m.winner_id
                LEFT JOIN teams tt ON tt.team_id = m.toss_winner_id
                LEFT JOIN players pom ON pom.player_id = m.player_of_match_id
                WHERE m.match_id = :mid
                """
            ),
            {"mid": match_id},
        ).mappings().first()
        if match is None:
            raise NotFoundError("Match", match_id)

        innings = self.db.execute(
            text(
                """
                SELECT i.innings_no, bt.team_name AS batting_team, i.total_runs,
                       i.total_wickets, i.legal_balls, i.powerplay_runs, i.death_runs,
                       i.boundary_fours, i.boundary_sixes
                FROM innings i JOIN teams bt ON bt.team_id = i.batting_team_id
                WHERE i.match_id = :mid AND NOT i.is_super_over
                ORDER BY i.innings_no
                """
            ),
            {"mid": match_id},
        ).mappings().all()

        facts: list[str] = []
        numbers: dict[str, Any] = {"match_id": match_id, "season": match["season_year"]}

        # Result sentence.
        if match["result_type"] == "no_result":
            facts.append(f"The match at {match['venue_name']} ended with no result")
        elif match["winner_name"]:
            unit = "runs" if match["result_type"] == "runs" else "wickets"
            margin = match["result_margin"]
            facts.append(
                f"{match['winner_name']} beat "
                f"{match['team2_name'] if match['winner_name'] == match['team1_name'] else match['team1_name']} "
                f"by {margin} {unit} at {match['venue_name']}"
            )
            numbers["margin"] = margin
            numbers["margin_unit"] = unit

        # Innings scores and the phase story.
        for inn in innings:
            overs = f"{inn['legal_balls'] // 6}.{inn['legal_balls'] % 6}"
            facts.append(
                f"{inn['batting_team']} scored {inn['total_runs']}/{inn['total_wickets']} "
                f"in {overs} overs, with {inn['powerplay_runs']} in the powerplay and "
                f"{inn['death_runs']} at the death"
            )
            numbers[f"innings{inn['innings_no']}_runs"] = inn["total_runs"]
            numbers[f"innings{inn['innings_no']}_boundaries"] = (
                inn["boundary_fours"] + inn["boundary_sixes"]
            )

        # A comparative note when both innings exist.
        if len(innings) == 2:
            first, second = innings[0], innings[1]
            diff = first["powerplay_runs"] - second["powerplay_runs"]
            if abs(diff) >= 12:
                ahead = first["batting_team"] if diff > 0 else second["batting_team"]
                facts.append(
                    f"The powerplay was decisive: {ahead} were {abs(diff)} runs more "
                    "productive in the first six overs"
                )

        # Toss and player of the match.
        if match["toss_winner_name"] and match["toss_decision"]:
            facts.append(
                f"{match['toss_winner_name']} won the toss and chose to "
                f"{match['toss_decision']}"
            )
        if match["pom_name"]:
            facts.append(f"{match['pom_name']} was named player of the match")

        subject = f"{match['team1_name']} v {match['team2_name']}, IPL {match['season_year']}"
        return InsightRequest(kind="match_report", subject=subject, facts=facts, numbers=numbers)

    # ------------------------------------------------------------ player
    def player_scouting(self, player_id: int) -> InsightRequest:
        """A scouting note grounded in career stats and advanced metrics."""
        base = self.db.execute(
            text(
                """
                SELECT player_id, display_name, primary_role::text AS role,
                       first_season, last_season
                FROM players WHERE player_id = :pid
                """
            ),
            {"pid": player_id},
        ).mappings().first()
        if base is None:
            raise NotFoundError("Player", player_id)

        bat = self.db.execute(
            text("SELECT * FROM mv_player_career_batting WHERE player_id = :pid"),
            {"pid": player_id},
        ).mappings().first()
        bowl = self.db.execute(
            text("SELECT * FROM mv_player_career_bowling WHERE player_id = :pid"),
            {"pid": player_id},
        ).mappings().first()
        adv = self.db.execute(
            text(
                "SELECT * FROM player_advanced_metrics WHERE player_id = :pid"
                if self.db.execute(text("SELECT to_regclass('player_advanced_metrics')")).scalar()
                else "SELECT NULL WHERE false"
            ),
            {"pid": player_id},
        ).mappings().first()

        facts: list[str] = []
        numbers: dict[str, Any] = {"player_id": player_id}

        span = ""
        if base["first_season"]:
            span = f" between {base['first_season']} and {base['last_season']}"
        facts.append(f"{base['display_name']} is classified as a {base['role'].replace('_', ' ')}{span}")

        if bat and bat["runs"]:
            avg = bat["batting_average"]
            sr = bat["strike_rate"]
            facts.append(
                f"they have {bat['runs']} runs at a strike rate of "
                f"{sr:.1f}" + (f" and an average of {avg:.1f}" if avg is not None else "")
            )
            numbers["runs"] = bat["runs"]
            numbers["strike_rate"] = round(float(sr), 1) if sr is not None else None
            if bat["sixes"]:
                facts.append(f"their scoring includes {bat['sixes']} sixes and {bat['fours']} fours")

        if bowl and bowl["wickets"]:
            econ = bowl["economy"]
            facts.append(
                f"with the ball they have taken {bowl['wickets']} wickets"
                + (f" at an economy of {econ:.2f}" if econ is not None else "")
            )
            numbers["wickets"] = bowl["wickets"]

        # Advanced metrics turn raw stats into a judgement -- the interesting part.
        if adv:
            if adv["batting_impact_per_100"] is not None:
                impact = float(adv["batting_impact_per_100"])
                verdict = (
                    "score faster than the phase-adjusted baseline"
                    if impact > 0
                    else "score below the phase-adjusted baseline, suggesting accumulation over dominance"
                )
                facts.append(f"their batting impact of {impact:+.1f} per 100 balls means they {verdict}")
                numbers["batting_impact_per_100"] = round(impact, 1)
            if adv["consistency_index"] is not None:
                ci = float(adv["consistency_index"])
                facts.append(f"a consistency index of {ci:.0f} reflects their innings-to-innings reliability")
            if adv["clutch_rating"] is not None:
                clutch = float(adv["clutch_rating"])
                if clutch >= 1.05:
                    facts.append(f"a clutch rating of {clutch:.2f} shows they lift their scoring under pressure")
                elif clutch <= 0.95:
                    facts.append(f"a clutch rating of {clutch:.2f} indicates they slow down under pressure")

        return InsightRequest(
            kind="player_scouting", subject=base["display_name"], facts=facts, numbers=numbers
        )

    # -------------------------------------------------------------- team
    def team_form(self, team_id: int) -> InsightRequest:
        """A team narrative grounded in season record and trend."""
        base = self.db.execute(
            text("SELECT team_id, team_name FROM teams WHERE team_id = :tid"),
            {"tid": team_id},
        ).mappings().first()
        if base is None:
            raise NotFoundError("Team", team_id)

        seasons = self.db.execute(
            text(
                """
                SELECT season_year, matches_played, wins, losses, win_pct, net_run_rate
                FROM mv_team_season_summary WHERE team_id = :tid ORDER BY season_year
                """
            ),
            {"tid": team_id},
        ).mappings().all()

        facts: list[str] = []
        numbers: dict[str, Any] = {"team_id": team_id}

        if not seasons:
            facts.append(f"{base['team_name']} has no recorded season data in this dataset")
            return InsightRequest(kind="team_form", subject=base["team_name"], facts=facts, numbers=numbers)

        total_matches = sum(s["matches_played"] for s in seasons)
        total_wins = sum(s["wins"] for s in seasons)
        win_pct = round(100 * total_wins / total_matches, 1) if total_matches else 0
        facts.append(
            f"{base['team_name']} have played {total_matches} matches across "
            f"{len(seasons)} seasons, winning {win_pct}% of them"
        )
        numbers["career_win_pct"] = win_pct

        best = max(seasons, key=lambda s: s["win_pct"] or 0)
        facts.append(
            f"their strongest season was {best['season_year']} at a "
            f"{best['win_pct']:.0f}% win rate"
        )

        # Trend across the last two available seasons.
        if len(seasons) >= 2:
            last, prev = seasons[-1], seasons[-2]
            if last["win_pct"] is not None and prev["win_pct"] is not None:
                delta = last["win_pct"] - prev["win_pct"]
                if abs(delta) >= 10:
                    direction = "improved" if delta > 0 else "declined"
                    facts.append(
                        f"form has {direction} recently, with win rate moving from "
                        f"{prev['win_pct']:.0f}% in {prev['season_year']} to "
                        f"{last['win_pct']:.0f}% in {last['season_year']}"
                    )

        return InsightRequest(kind="team_form", subject=base["team_name"], facts=facts, numbers=numbers)
