-- =============================================================================
-- Analytics materialized views
-- =============================================================================
-- These are the read model. Every player/team/venue screen in the product reads
-- from a matview rather than aggregating 260k deliveries per request.
--
-- Cricket scoring rules encoded here, because getting them wrong is the single
-- most common source of "why don't these numbers match Cricinfo":
--
--   * Balls faced (batting) EXCLUDES wides but INCLUDES no-balls. On a wide the
--     batter never faced a legitimate delivery; on a no-ball they did.
--   * Balls bowled (bowling) EXCLUDES both, because the bowler must re-bowl.
--   * Runs conceded by a bowler = batter runs + wides + no-balls. Byes and
--     leg-byes are the keeper's/fielder's fault and are NOT charged to him.
--   * Dismissals for batting average EXCLUDE retired hurt (not an out).
--   * Not-outs are therefore innings - dismissals, and a batter with zero
--     dismissals has an undefined average, not an infinite one -> NULL.
--
-- Every view carries a UNIQUE index so that REFRESH ... CONCURRENTLY works and
-- reads are never blocked during a reload.
-- =============================================================================


-- ---------------------------------------------------------------- batting ---
-- Per-innings batting card. Base for career/season rollups and for the
-- fifty/hundred counts, which cannot be derived from career totals alone.
DROP MATERIALIZED VIEW IF EXISTS mv_batting_innings CASCADE;
CREATE MATERIALIZED VIEW mv_batting_innings AS
SELECT
    d.striker_id                                                    AS player_id,
    d.innings_id,
    d.match_id,
    i.batting_team_id                                               AS team_id,
    i.bowling_team_id                                               AS opposition_id,
    m.season_year,
    m.venue_id,
    SUM(d.batter_runs)::int                                         AS runs,
    COUNT(*) FILTER (
        WHERE d.extras_type IS DISTINCT FROM 'wide'
    )::int                                                          AS balls_faced,
    COUNT(*) FILTER (WHERE d.is_boundary_four)::int                 AS fours,
    COUNT(*) FILTER (WHERE d.is_boundary_six)::int                  AS sixes,
    COUNT(*) FILTER (
        WHERE d.is_dot_ball
    )::int                                                          AS dot_balls,
    EXISTS (
        SELECT 1 FROM wickets w
        WHERE w.innings_id = d.innings_id
          AND w.player_out_id = d.striker_id
          AND w.dismissal_kind <> 'retired_hurt'
    )                                                               AS was_dismissed
FROM deliveries d
JOIN innings i ON i.innings_id = d.innings_id
JOIN matches m ON m.match_id = d.match_id
GROUP BY d.striker_id, d.innings_id, d.match_id,
         i.batting_team_id, i.bowling_team_id, m.season_year, m.venue_id;

CREATE UNIQUE INDEX uq_mv_batting_innings ON mv_batting_innings (player_id, innings_id);
CREATE INDEX ix_mv_batting_innings_season ON mv_batting_innings (player_id, season_year);


DROP MATERIALIZED VIEW IF EXISTS mv_player_career_batting CASCADE;
CREATE MATERIALIZED VIEW mv_player_career_batting AS
SELECT
    b.player_id,
    COUNT(*)::int                                                   AS innings_played,
    COUNT(DISTINCT b.match_id)::int                                 AS matches_played,
    SUM(b.runs)::int                                                AS runs,
    SUM(b.balls_faced)::int                                         AS balls_faced,
    COUNT(*) FILTER (WHERE b.was_dismissed)::int                    AS dismissals,
    COUNT(*) FILTER (WHERE NOT b.was_dismissed)::int                AS not_outs,
    MAX(b.runs)::int                                                AS highest_score,
    SUM(b.fours)::int                                               AS fours,
    SUM(b.sixes)::int                                               AS sixes,
    COUNT(*) FILTER (WHERE b.runs >= 50 AND b.runs < 100)::int      AS fifties,
    COUNT(*) FILTER (WHERE b.runs >= 100)::int                      AS hundreds,
    COUNT(*) FILTER (WHERE b.runs = 0 AND b.was_dismissed)::int     AS ducks,
    -- Average is NULL, never infinite, when a batter has never been dismissed.
    ROUND(
        SUM(b.runs)::numeric / NULLIF(COUNT(*) FILTER (WHERE b.was_dismissed), 0), 2
    )                                                               AS batting_average,
    ROUND(
        100.0 * SUM(b.runs)::numeric / NULLIF(SUM(b.balls_faced), 0), 2
    )                                                               AS strike_rate,
    -- Boundary % = share of runs scored in boundaries (not share of balls).
    ROUND(
        100.0 * (4 * SUM(b.fours) + 6 * SUM(b.sixes))::numeric
            / NULLIF(SUM(b.runs), 0), 2
    )                                                               AS boundary_run_pct,
    ROUND(
        100.0 * SUM(b.dot_balls)::numeric / NULLIF(SUM(b.balls_faced), 0), 2
    )                                                               AS dot_ball_pct,
    MIN(b.season_year)::smallint                                    AS first_season,
    MAX(b.season_year)::smallint                                    AS last_season
FROM mv_batting_innings b
GROUP BY b.player_id;

CREATE UNIQUE INDEX uq_mv_player_career_batting ON mv_player_career_batting (player_id);
CREATE INDEX ix_mv_player_career_batting_runs ON mv_player_career_batting (runs DESC);


DROP MATERIALIZED VIEW IF EXISTS mv_player_season_batting CASCADE;
CREATE MATERIALIZED VIEW mv_player_season_batting AS
SELECT
    b.player_id,
    b.season_year,
    COUNT(*)::int                                                   AS innings_played,
    SUM(b.runs)::int                                                AS runs,
    SUM(b.balls_faced)::int                                         AS balls_faced,
    COUNT(*) FILTER (WHERE b.was_dismissed)::int                    AS dismissals,
    MAX(b.runs)::int                                                AS highest_score,
    SUM(b.fours)::int                                               AS fours,
    SUM(b.sixes)::int                                               AS sixes,
    COUNT(*) FILTER (WHERE b.runs >= 50 AND b.runs < 100)::int      AS fifties,
    COUNT(*) FILTER (WHERE b.runs >= 100)::int                      AS hundreds,
    ROUND(SUM(b.runs)::numeric
          / NULLIF(COUNT(*) FILTER (WHERE b.was_dismissed), 0), 2)  AS batting_average,
    ROUND(100.0 * SUM(b.runs)::numeric
          / NULLIF(SUM(b.balls_faced), 0), 2)                       AS strike_rate
FROM mv_batting_innings b
GROUP BY b.player_id, b.season_year;

CREATE UNIQUE INDEX uq_mv_player_season_batting
    ON mv_player_season_batting (player_id, season_year);
-- Orange Cap: top run scorer per season.
CREATE INDEX ix_mv_player_season_batting_orange
    ON mv_player_season_batting (season_year, runs DESC);


-- ---------------------------------------------------------------- bowling ---
DROP MATERIALIZED VIEW IF EXISTS mv_bowling_innings CASCADE;
CREATE MATERIALIZED VIEW mv_bowling_innings AS
SELECT
    d.bowler_id                                                     AS player_id,
    d.innings_id,
    d.match_id,
    i.bowling_team_id                                               AS team_id,
    i.batting_team_id                                               AS opposition_id,
    m.season_year,
    m.venue_id,
    COUNT(*) FILTER (WHERE d.is_legal_delivery)::int                AS balls_bowled,
    -- Byes and leg-byes are excluded: they are not charged to the bowler.
    SUM(
        d.batter_runs
        + CASE WHEN d.extras_type IN ('wide', 'no_ball') THEN d.extra_runs ELSE 0 END
    )::int                                                          AS runs_conceded,
    COUNT(*) FILTER (WHERE d.is_dot_ball)::int                      AS dot_balls,
    COUNT(*) FILTER (WHERE d.extras_type = 'wide')::int             AS wides,
    COUNT(*) FILTER (WHERE d.extras_type = 'no_ball')::int          AS no_balls,
    COUNT(*) FILTER (WHERE d.is_boundary_four OR d.is_boundary_six)::int AS boundaries_conceded,
    (
        SELECT COUNT(*) FROM wickets w
        WHERE w.innings_id = d.innings_id
          AND w.bowler_id = d.bowler_id
          AND w.is_bowler_credited
    )::int                                                          AS wickets
FROM deliveries d
JOIN innings i ON i.innings_id = d.innings_id
JOIN matches m ON m.match_id = d.match_id
GROUP BY d.bowler_id, d.innings_id, d.match_id,
         i.bowling_team_id, i.batting_team_id, m.season_year, m.venue_id;

CREATE UNIQUE INDEX uq_mv_bowling_innings ON mv_bowling_innings (player_id, innings_id);
CREATE INDEX ix_mv_bowling_innings_season ON mv_bowling_innings (player_id, season_year);


DROP MATERIALIZED VIEW IF EXISTS mv_player_career_bowling CASCADE;
CREATE MATERIALIZED VIEW mv_player_career_bowling AS
SELECT
    b.player_id,
    COUNT(*)::int                                                   AS innings_bowled,
    COUNT(DISTINCT b.match_id)::int                                 AS matches_bowled,
    SUM(b.balls_bowled)::int                                        AS balls_bowled,
    SUM(b.runs_conceded)::int                                       AS runs_conceded,
    SUM(b.wickets)::int                                             AS wickets,
    SUM(b.dot_balls)::int                                           AS dot_balls,
    MAX(b.wickets)::int                                             AS best_innings_wickets,
    COUNT(*) FILTER (WHERE b.wickets >= 3)::int                     AS three_wicket_hauls,
    COUNT(*) FILTER (WHERE b.wickets >= 5)::int                     AS five_wicket_hauls,
    ROUND(6.0 * SUM(b.runs_conceded)::numeric
          / NULLIF(SUM(b.balls_bowled), 0), 2)                      AS economy,
    ROUND(SUM(b.runs_conceded)::numeric
          / NULLIF(SUM(b.wickets), 0), 2)                           AS bowling_average,
    ROUND(SUM(b.balls_bowled)::numeric
          / NULLIF(SUM(b.wickets), 0), 2)                           AS bowling_strike_rate,
    ROUND(100.0 * SUM(b.dot_balls)::numeric
          / NULLIF(SUM(b.balls_bowled), 0), 2)                      AS dot_ball_pct
FROM mv_bowling_innings b
GROUP BY b.player_id;

CREATE UNIQUE INDEX uq_mv_player_career_bowling ON mv_player_career_bowling (player_id);
CREATE INDEX ix_mv_player_career_bowling_wickets ON mv_player_career_bowling (wickets DESC);


DROP MATERIALIZED VIEW IF EXISTS mv_player_season_bowling CASCADE;
CREATE MATERIALIZED VIEW mv_player_season_bowling AS
SELECT
    b.player_id,
    b.season_year,
    COUNT(*)::int                                                   AS innings_bowled,
    SUM(b.balls_bowled)::int                                        AS balls_bowled,
    SUM(b.runs_conceded)::int                                       AS runs_conceded,
    SUM(b.wickets)::int                                             AS wickets,
    ROUND(6.0 * SUM(b.runs_conceded)::numeric
          / NULLIF(SUM(b.balls_bowled), 0), 2)                      AS economy,
    ROUND(SUM(b.runs_conceded)::numeric
          / NULLIF(SUM(b.wickets), 0), 2)                           AS bowling_average,
    ROUND(SUM(b.balls_bowled)::numeric
          / NULLIF(SUM(b.wickets), 0), 2)                           AS bowling_strike_rate
FROM mv_bowling_innings b
GROUP BY b.player_id, b.season_year;

CREATE UNIQUE INDEX uq_mv_player_season_bowling
    ON mv_player_season_bowling (player_id, season_year);
-- Purple Cap: top wicket taker per season.
CREATE INDEX ix_mv_player_season_bowling_purple
    ON mv_player_season_bowling (season_year, wickets DESC);


-- ------------------------------------------------------------------ teams ---
DROP MATERIALIZED VIEW IF EXISTS mv_team_season_summary CASCADE;
CREATE MATERIALIZED VIEW mv_team_season_summary AS
WITH participation AS (
    -- One row per team per match, so a team's fixtures can be counted without
    -- a UNION of the team1/team2 columns at query time.
    SELECT m.match_id, m.season_year, m.venue_id, m.team1_id AS team_id,
           m.team2_id AS opponent_id, m.winner_id, m.toss_winner_id,
           m.toss_decision, m.result_type
    FROM matches m
    UNION ALL
    SELECT m.match_id, m.season_year, m.venue_id, m.team2_id,
           m.team1_id, m.winner_id, m.toss_winner_id,
           m.toss_decision, m.result_type
    FROM matches m
),
batting AS (
    SELECT i.batting_team_id AS team_id, m.season_year,
           SUM(i.total_runs)      AS runs_scored,
           SUM(i.legal_balls)     AS balls_faced,
           SUM(i.powerplay_runs)  AS powerplay_runs,
           SUM(i.death_runs)      AS death_runs,
           SUM(i.boundary_fours)  AS fours,
           SUM(i.boundary_sixes)  AS sixes,
           SUM(i.dot_balls)       AS dot_balls
    FROM innings i JOIN matches m ON m.match_id = i.match_id
    WHERE NOT i.is_super_over
    GROUP BY i.batting_team_id, m.season_year
),
bowling AS (
    SELECT i.bowling_team_id AS team_id, m.season_year,
           SUM(i.total_runs)  AS runs_conceded,
           SUM(i.legal_balls) AS balls_bowled
    FROM innings i JOIN matches m ON m.match_id = i.match_id
    WHERE NOT i.is_super_over
    GROUP BY i.bowling_team_id, m.season_year
)
SELECT
    p.team_id,
    p.season_year,
    COUNT(*)::int                                                   AS matches_played,
    COUNT(*) FILTER (WHERE p.winner_id = p.team_id)::int            AS wins,
    COUNT(*) FILTER (
        WHERE p.winner_id IS NOT NULL AND p.winner_id <> p.team_id
    )::int                                                          AS losses,
    COUNT(*) FILTER (WHERE p.result_type = 'no_result')::int        AS no_results,
    -- Win % excludes no-results from the denominator. Including them would
    -- penalise a team for a rained-off match it never got to play.
    ROUND(100.0 * COUNT(*) FILTER (WHERE p.winner_id = p.team_id)::numeric
          / NULLIF(COUNT(*) FILTER (WHERE p.result_type <> 'no_result'), 0), 2)
                                                                    AS win_pct,
    COUNT(*) FILTER (WHERE p.toss_winner_id = p.team_id)::int       AS tosses_won,
    ROUND(100.0 * COUNT(*) FILTER (
              WHERE p.toss_winner_id = p.team_id AND p.winner_id = p.team_id
          )::numeric
          / NULLIF(COUNT(*) FILTER (WHERE p.toss_winner_id = p.team_id), 0), 2)
                                                                    AS win_pct_after_winning_toss,
    bt.runs_scored::int, bt.balls_faced::int,
    bw.runs_conceded::int, bw.balls_bowled::int,
    bt.powerplay_runs::int, bt.death_runs::int,
    ROUND(6.0 * bt.runs_scored::numeric / NULLIF(bt.balls_faced, 0), 3)   AS run_rate,
    ROUND(6.0 * bw.runs_conceded::numeric / NULLIF(bw.balls_bowled, 0), 3) AS economy,
    -- Net Run Rate, computed on the balls actually bowled. The official IPL
    -- rule treats a team bowled out as having faced the full quota; that
    -- adjustment needs the all-out flag and is applied in the standings view.
    ROUND(
        6.0 * bt.runs_scored::numeric / NULLIF(bt.balls_faced, 0)
        - 6.0 * bw.runs_conceded::numeric / NULLIF(bw.balls_bowled, 0), 3
    )                                                               AS net_run_rate,
    ROUND(100.0 * (4 * bt.fours + 6 * bt.sixes)::numeric
          / NULLIF(bt.runs_scored, 0), 2)                           AS boundary_dependency_pct,
    ROUND(100.0 * bt.dot_balls::numeric / NULLIF(bt.balls_faced, 0), 2) AS dot_ball_pct
FROM participation p
LEFT JOIN batting bt ON bt.team_id = p.team_id AND bt.season_year = p.season_year
LEFT JOIN bowling bw ON bw.team_id = p.team_id AND bw.season_year = p.season_year
GROUP BY p.team_id, p.season_year, bt.runs_scored, bt.balls_faced,
         bw.runs_conceded, bw.balls_bowled, bt.powerplay_runs, bt.death_runs,
         bt.fours, bt.sixes, bt.dot_balls;

CREATE UNIQUE INDEX uq_mv_team_season_summary ON mv_team_season_summary (team_id, season_year);


-- ----------------------------------------------------------------- venues ---
DROP MATERIALIZED VIEW IF EXISTS mv_venue_summary CASCADE;
CREATE MATERIALIZED VIEW mv_venue_summary AS
WITH first_innings AS (
    SELECT m.venue_id, m.match_id, i.total_runs, i.legal_balls
    FROM innings i JOIN matches m ON m.match_id = i.match_id
    WHERE i.innings_no = 1 AND NOT i.is_super_over AND NOT m.applied_dls
),
chases AS (
    SELECT m.venue_id, m.match_id, i.total_runs, i.target,
           (m.winner_id = i.batting_team_id) AS chase_succeeded
    FROM innings i JOIN matches m ON m.match_id = i.match_id
    WHERE i.innings_no = 2 AND NOT i.is_super_over
      AND NOT m.applied_dls AND m.result_type <> 'no_result'
),
style AS (
    -- Spin friendliness: economy of spin vs pace at the ground. Requires the
    -- optional player-attributes enrichment; NULL until it is loaded.
    SELECT m.venue_id,
           ROUND(6.0 * SUM(d.total_runs) FILTER (WHERE p.bowling_style IN
                 ('off_spin','leg_spin','left_arm_orthodox','left_arm_wrist_spin'))::numeric
                 / NULLIF(COUNT(*) FILTER (WHERE d.is_legal_delivery AND p.bowling_style IN
                 ('off_spin','leg_spin','left_arm_orthodox','left_arm_wrist_spin')), 0), 2) AS spin_economy,
           ROUND(6.0 * SUM(d.total_runs) FILTER (WHERE p.bowling_style IN
                 ('right_arm_fast','right_arm_medium','left_arm_fast','left_arm_medium'))::numeric
                 / NULLIF(COUNT(*) FILTER (WHERE d.is_legal_delivery AND p.bowling_style IN
                 ('right_arm_fast','right_arm_medium','left_arm_fast','left_arm_medium')), 0), 2) AS pace_economy
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    JOIN players p ON p.player_id = d.bowler_id
    GROUP BY m.venue_id
)
SELECT
    v.venue_id,
    COUNT(DISTINCT m.match_id)::int                                 AS matches_hosted,
    MIN(m.season_year)::smallint                                    AS first_season,
    MAX(m.season_year)::smallint                                    AS last_season,
    ROUND(AVG(fi.total_runs), 1)                                    AS avg_first_innings_score,
    MAX(fi.total_runs)::int                                         AS highest_first_innings_score,
    MAX(c.total_runs) FILTER (WHERE c.chase_succeeded)::int         AS highest_successful_chase,
    MIN(fi.total_runs) FILTER (
        WHERE NOT EXISTS (SELECT 1 FROM chases c2
                          WHERE c2.match_id = fi.match_id AND c2.chase_succeeded)
    )::int                                                          AS lowest_defended_total,
    COUNT(DISTINCT c.match_id) FILTER (WHERE c.chase_succeeded)::int AS chases_won,
    ROUND(100.0 * COUNT(DISTINCT c.match_id) FILTER (WHERE c.chase_succeeded)::numeric
          / NULLIF(COUNT(DISTINCT c.match_id), 0), 2)               AS chase_win_pct,
    ROUND(100.0 - 100.0 * COUNT(DISTINCT c.match_id) FILTER (WHERE c.chase_succeeded)::numeric
          / NULLIF(COUNT(DISTINCT c.match_id), 0), 2)               AS bat_first_win_pct,
    ROUND(100.0 * COUNT(DISTINCT m.match_id) FILTER (
              WHERE m.toss_winner_id = m.winner_id)::numeric
          / NULLIF(COUNT(DISTINCT m.match_id) FILTER (
              WHERE m.winner_id IS NOT NULL), 0), 2)                AS toss_win_to_match_win_pct,
    s.spin_economy,
    s.pace_economy,
    ROUND(s.pace_economy - s.spin_economy, 2)                       AS spin_friendliness
FROM venues v
JOIN matches m       ON m.venue_id = v.venue_id
LEFT JOIN first_innings fi ON fi.match_id = m.match_id
LEFT JOIN chases c         ON c.match_id = m.match_id
LEFT JOIN style s          ON s.venue_id = v.venue_id
GROUP BY v.venue_id, s.spin_economy, s.pace_economy;

CREATE UNIQUE INDEX uq_mv_venue_summary ON mv_venue_summary (venue_id);


-- ---------------------------------------------------------- head to head ---
DROP MATERIALIZED VIEW IF EXISTS mv_head_to_head CASCADE;
CREATE MATERIALIZED VIEW mv_head_to_head AS
WITH pairs AS (
    SELECT m.match_id, m.season_year, m.team1_id AS team_id, m.team2_id AS opponent_id,
           m.winner_id, m.result_type
    FROM matches m
    UNION ALL
    SELECT m.match_id, m.season_year, m.team2_id, m.team1_id, m.winner_id, m.result_type
    FROM matches m
)
SELECT
    p.team_id,
    p.opponent_id,
    COUNT(*)::int                                            AS matches_played,
    COUNT(*) FILTER (WHERE p.winner_id = p.team_id)::int      AS wins,
    COUNT(*) FILTER (
        WHERE p.winner_id IS NOT NULL AND p.winner_id <> p.team_id
    )::int                                                   AS losses,
    COUNT(*) FILTER (WHERE p.result_type = 'no_result')::int  AS no_results,
    ROUND(100.0 * COUNT(*) FILTER (WHERE p.winner_id = p.team_id)::numeric
          / NULLIF(COUNT(*) FILTER (WHERE p.result_type <> 'no_result'), 0), 2) AS win_pct,
    MIN(p.season_year)::smallint                             AS first_meeting_season,
    MAX(p.season_year)::smallint                             AS last_meeting_season
FROM pairs p
GROUP BY p.team_id, p.opponent_id;

CREATE UNIQUE INDEX uq_mv_head_to_head ON mv_head_to_head (team_id, opponent_id);
