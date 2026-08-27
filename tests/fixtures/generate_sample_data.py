"""Generate a synthetic dataset in the exact schema of the public IPL release.

Purpose is threefold:

1. CI can exercise the full ETL without shipping a licensed dataset into the repo.
2. Contributors can run the stack end to end before sourcing the real data.
3. Regression tests get a deterministic fixture (fixed seed) whose expected
   aggregates are known analytically.

The simulator is deliberately cricket-aware -- phase-dependent scoring rates,
wides and no-balls that do not advance the over, wickets that bring in a new
batter, chases that stop on the winning run. A naive random generator would
produce data that passes no validation check worth having.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

TEAMS = [
    "Chennai Super Kings", "Mumbai Indians", "Royal Challengers Bangalore",
    "Kolkata Knight Riders", "Delhi Daredevils", "Kings XI Punjab",
    "Rajasthan Royals", "Sunrisers Hyderabad",
]
VENUES = [
    ("M Chinnaswamy Stadium", "Bangalore"), ("Wankhede Stadium", "Mumbai"),
    ("Eden Gardens", "Kolkata"), ("Feroz Shah Kotla", "Delhi"),
    ("MA Chidambaram Stadium, Chepauk", "Chennai"),
    ("Rajiv Gandhi International Stadium, Uppal", "Hyderabad"),
]
DISMISSALS = ["caught", "bowled", "run out", "lbw", "stumped", "caught and bowled"]

# Per-phase (overs 1-6, 7-15, 16-20) probability of each batter-run outcome.
RUN_PROFILES = {
    # Calibrated so aggregate output matches real IPL rates: ~8.2 RPO in the
    # powerplay, ~8.0 through the middle, ~10.7 at the death.
    "powerplay": ([0, 1, 2, 3, 4, 6], [0.42, 0.31, 0.07, 0.01, 0.13, 0.06]),
    "middle":    ([0, 1, 2, 3, 4, 6], [0.34, 0.40, 0.10, 0.01, 0.10, 0.05]),
    "death":     ([0, 1, 2, 3, 4, 6], [0.30, 0.34, 0.10, 0.01, 0.14, 0.11]),
}
WICKET_PROB = {"powerplay": 0.035, "middle": 0.042, "death": 0.070}


def _phase(over_no: int) -> str:
    return "powerplay" if over_no <= 6 else ("middle" if over_no <= 15 else "death")


def _squad(rng: np.random.Generator, team: str) -> list[str]:
    initials = "ABCDEFGHIJKLMNOPRSTVY"
    tag = "".join(w[0] for w in team.split())
    return [f"{initials[i % len(initials)]} {tag}player{i:02d}" for i in range(11)]


def simulate_innings(
    rng: np.random.Generator, match_id: int, innings_no: int,
    batting: str, bowling: str, target: int | None,
) -> list[dict]:
    batters = _squad(rng, batting)
    bowlers = _squad(rng, bowling)[5:]

    rows: list[dict] = []
    striker, non_striker, next_in = batters[0], batters[1], 2
    total, wickets = 0, 0

    for over_no in range(1, 21):
        if wickets >= 10 or (target is not None and total >= target):
            break
        bowler = bowlers[(over_no - 1) % len(bowlers)]
        phase = _phase(over_no)
        values, weights = RUN_PROFILES[phase]

        legal, ball_no = 0, 0
        while legal < 6:
            if wickets >= 10 or (target is not None and total >= target):
                break
            ball_no += 1
            extras_type, extra_runs, batter_runs = None, 0, 0

            roll = rng.random()
            if roll < 0.025:
                extras_type, extra_runs = "wides", 1
            elif roll < 0.035:
                extras_type, extra_runs = "noballs", 1
                batter_runs = int(rng.choice(values, p=weights))
            else:
                legal += 1
                if rng.random() < WICKET_PROB[phase]:
                    kind = str(rng.choice(DISMISSALS))
                    out = striker if kind != "run out" else str(rng.choice([striker, non_striker]))
                    wickets += 1
                    rows.append(_row(match_id, innings_no, batting, bowling, over_no,
                                     ball_no, striker, non_striker, bowler, 0, 0,
                                     None, 1, out, kind,
                                     str(rng.choice(bowlers)) if kind in ("caught", "stumped") else None))
                    if wickets >= 10:
                        break
                    if out == striker:
                        striker = batters[next_in]
                    else:
                        non_striker = batters[next_in]
                    next_in += 1
                    continue
                batter_runs = int(rng.choice(values, p=weights))
                if rng.random() < 0.035:
                    extras_type = str(rng.choice(["byes", "legbyes"]))
                    extra_runs, batter_runs = max(batter_runs, 1), 0

            total += batter_runs + extra_runs
            rows.append(_row(match_id, innings_no, batting, bowling, over_no, ball_no,
                             striker, non_striker, bowler, batter_runs, extra_runs,
                             extras_type, 0, None, None, None))
            if batter_runs % 2 == 1:
                striker, non_striker = non_striker, striker
        striker, non_striker = non_striker, striker
    return rows


def _row(match_id, inning, bat, bowl, over_no, ball, striker, non_striker, bowler,
         batter_runs, extra_runs, extras_type, is_wicket, dismissed, kind, fielder) -> dict:
    return {
        "match_id": match_id, "inning": inning, "batting_team": bat, "bowling_team": bowl,
        "over": over_no - 1,  # source data is 0-indexed
        "ball": ball, "batter": striker, "non_striker": non_striker, "bowler": bowler,
        "batsman_runs": batter_runs, "extra_runs": extra_runs,
        "total_runs": batter_runs + extra_runs, "extras_type": extras_type,
        "is_wicket": is_wicket, "player_dismissed": dismissed,
        "dismissal_kind": kind, "fielder": fielder,
    }


def generate(seasons: range, matches_per_season: int, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    match_rows: list[dict] = []
    delivery_rows: list[dict] = []
    match_id = 0

    for year in seasons:
        for fixture in range(matches_per_season):
            match_id += 1
            t1, t2 = rng.choice(TEAMS, size=2, replace=False)
            venue, city = VENUES[int(rng.integers(len(VENUES)))]
            toss_winner = str(rng.choice([t1, t2]))
            toss_decision = str(rng.choice(["bat", "field"], p=[0.35, 0.65]))
            bat_first = toss_winner if toss_decision == "bat" else (t2 if toss_winner == t1 else t1)
            bowl_first = t2 if bat_first == t1 else t1

            first = simulate_innings(rng, match_id, 1, bat_first, bowl_first, None)
            first_total = sum(r["total_runs"] for r in first)
            second = simulate_innings(rng, match_id, 2, bowl_first, bat_first, first_total + 1)
            second_total = sum(r["total_runs"] for r in second)
            delivery_rows.extend(first)
            delivery_rows.extend(second)

            chased = second_total > first_total
            winner = bowl_first if chased else bat_first
            result = "wickets" if chased else "runs"
            margin = (10 - sum(r["is_wicket"] for r in second)) if chased else (first_total - second_total)
            if second_total == first_total:
                result, margin = "tie", 0

            is_final = fixture == matches_per_season - 1
            match_rows.append({
                "id": match_id,
                "season": f"{year}" if year != 2008 else "2007/08",
                "city": city,
                "date": f"{year}-04-{(fixture % 28) + 1:02d}",
                "match_type": "Final" if is_final else "League",
                "player_of_match": str(rng.choice(_squad(rng, winner))),
                "venue": venue, "team1": str(t1), "team2": str(t2),
                "toss_winner": toss_winner, "toss_decision": toss_decision,
                "winner": winner, "result": result, "result_margin": int(margin),
                "target_runs": first_total + 1, "target_overs": 20.0,
                "super_over": "N", "method": None,
                "umpire1": "Umpire A", "umpire2": "Umpire B",
            })

    return pd.DataFrame(match_rows), pd.DataFrame(delivery_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data/raw")
    parser.add_argument("--seasons", default="2008:2013")
    parser.add_argument("--matches-per-season", type=int, default=14)
    parser.add_argument("--seed", type=int, default=20240419)
    args = parser.parse_args()

    start, end = (int(x) for x in args.seasons.split(":"))
    matches, deliveries = generate(range(start, end + 1), args.matches_per_season, args.seed)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    matches.to_csv(out / "matches.csv", index=False)
    deliveries.to_csv(out / "deliveries.csv", index=False)
    print(f"wrote {len(matches)} matches and {len(deliveries)} deliveries to {out}/")


if __name__ == "__main__":
    main()
