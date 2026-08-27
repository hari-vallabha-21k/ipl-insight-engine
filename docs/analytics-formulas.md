# Analytics Formulas

Every metric the platform exposes, with its exact definition, the edge cases it
handles, and where it is implemented.

Status legend: **Shipped** = implemented and reconciled against source data.
**Milestone 2** = specified here, implemented in the analytics engine sprint.

---

## 1. Scoring conventions

These four rules decide whether the platform's numbers agree with Cricinfo. They
are applied consistently everywhere and are the most common source of silent
disagreement between cricket datasets.

| Rule | Definition | Why |
|---|---|---|
| **Balls faced** | Excludes wides, **includes** no-balls | On a wide the batter never faced a legitimate delivery. On a no-ball they did. |
| **Balls bowled** | Excludes **both** wides and no-balls | The bowler must re-bowl, so the delivery does not count towards their over. |
| **Runs conceded** | Batter runs + wides + no-balls | Byes and leg-byes are the keeper's or fielders' concession, not the bowler's. |
| **Dismissals** | Excludes `retired_hurt` | A retired-hurt batter is not out; a `retired_out` batter is. |

A consequence worth stating, because it is a useful integrity check:

```
Σ balls_faced − Σ balls_bowled  ≡  count(no-balls)
Σ runs_conceded                 ≡  Σ total_runs − Σ (byes + leg-byes)
```

Both identities are asserted in the reconciliation suite and hold exactly.

---

## 2. Batting metrics — **Shipped**

Implemented in `sql/03_materialized_views.sql` → `mv_player_career_batting`,
`mv_player_season_batting`.

| Metric | Formula | Edge case |
|---|---|---|
| Runs | `Σ batter_runs` | — |
| Balls faced | `count(deliveries WHERE extras_type ≠ 'wide')` | See §1 |
| Batting average | `runs / dismissals` | **NULL** when dismissals = 0, never infinity |
| Strike rate | `100 × runs / balls_faced` | NULL when balls_faced = 0 |
| Boundary run % | `100 × (4·fours + 6·sixes) / runs` | Share of *runs* from boundaries, not share of balls |
| Dot-ball % | `100 × dot_balls / balls_faced` | Dot = legal delivery conceding zero runs of any kind |
| Highest score | `max(runs per innings)` | — |
| Fifties / hundreds | `count(innings WHERE 50 ≤ runs < 100)`, `count(innings WHERE runs ≥ 100)` | A hundred is not also counted as a fifty |
| Not-outs | `innings − dismissals` | — |
| Ducks | `count(innings WHERE runs = 0 AND dismissed)` | A not-out 0 is not a duck |

> **On boundary %:** two definitions are in circulation — share of runs from
> boundaries, and share of balls that were boundaries. This platform uses the
> former and names the column `boundary_run_pct` so the choice is explicit
> rather than implied.

---

## 3. Bowling metrics — **Shipped**

Implemented in `mv_player_career_bowling`, `mv_player_season_bowling`.

| Metric | Formula | Edge case |
|---|---|---|
| Wickets | `count(wickets WHERE is_bowler_credited)` | Run-outs, obstruction and retirements excluded |
| Balls bowled | `count(deliveries WHERE is_legal_delivery)` | See §1 |
| Runs conceded | `Σ (batter_runs + wide/no-ball extras)` | Byes and leg-byes excluded |
| Economy | `6 × runs_conceded / balls_bowled` | Per *over*, hence the factor of 6 |
| Bowling average | `runs_conceded / wickets` | NULL when wickets = 0 |
| Bowling strike rate | `balls_bowled / wickets` | NULL when wickets = 0 |
| Dot-ball % | `100 × dot_balls / balls_bowled` | — |
| 3-fers / 5-fers | `count(innings WHERE wickets ≥ 3 / ≥ 5)` | — |

**Bowler-credited dismissals:** bowled, caught, caught and bowled, lbw, stumped,
hit wicket. Everything else is credited to the fielding side but not the bowler.

---

## 4. Team metrics — **Shipped**

Implemented in `mv_team_season_summary`, `mv_head_to_head`.

| Metric | Formula | Note |
|---|---|---|
| Win % | `100 × wins / (matches − no_results)` | No-results excluded from the denominator: a washed-out match is not a loss |
| Toss-win conversion | `100 × wins_after_winning_toss / tosses_won` | Isolates toss advantage from overall strength |
| Run rate | `6 × runs_scored / balls_faced` | — |
| Economy | `6 × runs_conceded / balls_bowled` | — |
| Net run rate | `run_rate − economy` | See caveat below |
| Boundary dependency % | `100 × (4·fours + 6·sixes) / runs_scored` | High values indicate fragility when boundaries dry up |
| Powerplay / death runs | `Σ runs in overs 1–6 / 16–20` | Phase is precomputed per delivery |

> **NRR caveat:** the official IPL rule treats a team that is bowled out as
> having faced its full 20-over quota, which slightly penalises them versus the
> naive calculation. The view computes NRR on balls actually faced; the
> quota-adjusted variant requires the all-out flag and is applied in the
> standings view. The two agree except where a side is dismissed early.

---

## 5. Venue metrics — **Shipped**

Implemented in `mv_venue_summary`.

| Metric | Formula | Note |
|---|---|---|
| Average first-innings score | `avg(first innings total)` | **Excludes D/L-affected matches** — a revised target is not a fair par score |
| Highest successful chase | `max(second-innings total WHERE chase won)` | — |
| Lowest defended total | `min(first-innings total WHERE chase failed)` | — |
| Chase win % | `100 × chases_won / decided_matches` | No-results excluded |
| Toss→win conversion | `100 × count(toss_winner = winner) / decided` | Venue-level toss advantage |
| Spin friendliness | `pace_economy − spin_economy` | Positive ⇒ spin is more economical ⇒ spin-friendly. Requires the optional player-attributes enrichment; NULL until loaded |

---

## 6. Advanced metrics — **Milestone 2**

Specified now so the definitions are fixed before implementation. Each is a
derived model, not a raw aggregate, and each is calibrated on the loaded data
rather than using hardcoded constants.

### 6.1 Expected Runs (foundation metric)

A phase- and wickets-aware baseline for how many runs an average team scores
from a given state. Every metric below is expressed relative to it, which is why
it is built first.

```
xR(over, wickets_lost) = mean runs scored from that state across all innings
```

Estimated empirically from the loaded ball-by-ball data as a smoothed lookup
over the 20 × 10 state grid, not from a closed-form assumption.

### 6.2 Batting Impact

```
Impact = (runs_scored − xR(balls_faced, phase)) + boundary_bonus − dismissal_cost
```

Rewards scoring above the phase-adjusted baseline. A 30-ball 40 in the powerplay
and a 12-ball 25 at the death are not equivalent, and a raw strike rate says they
nearly are.

### 6.3 Pressure Index

```
Pressure = w₁ · (required_rate − current_rate) / required_rate
         + w₂ · (wickets_lost / 10)
         + w₃ · (dot_balls_in_last_12 / 12)
```

Defined for the chasing innings. Weights fitted against observed win outcomes
rather than assigned by intuition.

### 6.4 Momentum Score

Exponentially weighted recent scoring relative to the required or par rate, so
the most recent overs dominate:

```
Momentum(t) = Σᵢ₌₀ⁿ λⁱ · (runs(t−i) − expected(t−i)),    λ ≈ 0.85
```

### 6.5 Win Probability

Logistic model over match state — balls remaining, wickets in hand, runs
required, venue par score — trained on completed matches with a temporal split
(train on earlier seasons, validate on later) so that reported accuracy is not
inflated by leakage.

### 6.6 Consistency Index

```
Consistency = 100 × (1 − σ(innings_runs) / μ(innings_runs))
```

Coefficient of variation inverted. Requires a minimum-innings qualifier (10) —
below that the statistic is noise, and the API enforces the threshold rather
than returning a flattering number from a 2-innings sample.

### 6.7 Clutch Rating

Performance in high-pressure states (Pressure Index above its 75th percentile)
versus the player's own baseline:

```
Clutch = strike_rate_under_pressure / career_strike_rate
```

Self-referential by design: it measures whether a player rises relative to
themselves, not relative to the league.

---

## 7. Qualification thresholds

Rate statistics on tiny samples are misleading, so leaderboards apply minimums.
These are enforced in the API layer, not left to the caller.

| Leaderboard | Minimum |
|---|---|
| Batting average / strike rate | 200 balls faced (career), 60 (season) |
| Bowling average / economy | 240 balls bowled (career), 60 (season) |
| Consistency Index | 10 innings |
| Venue metrics | 5 matches hosted |

---

## 8. Known data limitations

Stated plainly because a portfolio project that hides its caveats is worth less
than one that names them.

1. **Player role is inferred**, not sourced. Ball-by-ball data carries no squad
   metadata, so role is derived from workload (≥60 balls bowled ⇒ bowler,
   ≥120 faced ⇒ batter, both ⇒ all-rounder). The API marks it as derived.
2. **Bowling style and batting hand are unavailable** in the base dataset. They
   are nullable and populated from an optional enrichment file. Spin-friendliness
   is NULL until that file is loaded, rather than being guessed.
3. **Fielding statistics are partial.** Catches are recoverable from dismissals,
   but drops, saves and run-out assists are not recorded in ball-by-ball data.
4. **Deccan Chargers and Sunrisers Hyderabad are separate franchises.** The
   Chargers were terminated in 2012 and Sunrisers awarded in 2013. Merging them
   would fabricate a title.
5. **D/L-affected matches are excluded from par-score baselines** but included in
   win/loss records, since the result stands.
