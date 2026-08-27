-- =============================================================================
-- Extensions and enum types
-- =============================================================================
-- Applied by Alembic revision 0001 before any table is created. Kept as a
-- standalone script so the schema can also be stood up without Alembic (CI,
-- a scratch database, a reviewer poking at it locally).
-- =============================================================================

-- Trigram matching powers the global search module. Postgres full-text search
-- was considered and rejected: search here is over short proper nouns with
-- frequent misspellings ("Dhoni" vs "Dhoney"), where similarity beats stemming.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
-- Removes duplicate-name ambiguity when ranking search results.
CREATE EXTENSION IF NOT EXISTS unaccent;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'toss_decision') THEN
        CREATE TYPE toss_decision AS ENUM ('bat', 'field');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'match_result_type') THEN
        CREATE TYPE match_result_type AS ENUM ('runs', 'wickets', 'tie', 'no_result');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'match_stage') THEN
        CREATE TYPE match_stage AS ENUM (
            'league', 'qualifier_1', 'qualifier_2', 'eliminator',
            'semi_final', 'third_place', 'final'
        );
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'extras_type') THEN
        CREATE TYPE extras_type AS ENUM ('wide', 'no_ball', 'bye', 'leg_bye', 'penalty');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'dismissal_kind') THEN
        CREATE TYPE dismissal_kind AS ENUM (
            'bowled', 'caught', 'caught_and_bowled', 'lbw', 'stumped', 'run_out',
            'hit_wicket', 'retired_hurt', 'retired_out', 'obstructing_the_field',
            'hit_the_ball_twice', 'timed_out'
        );
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'match_phase') THEN
        CREATE TYPE match_phase AS ENUM ('powerplay', 'middle', 'death');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'player_role') THEN
        CREATE TYPE player_role AS ENUM (
            'batter', 'bowler', 'all_rounder', 'wicketkeeper_batter', 'unknown'
        );
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'batting_hand') THEN
        CREATE TYPE batting_hand AS ENUM ('right', 'left', 'unknown');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'bowling_style') THEN
        CREATE TYPE bowling_style AS ENUM (
            'right_arm_fast', 'right_arm_medium', 'left_arm_fast', 'left_arm_medium',
            'off_spin', 'leg_spin', 'left_arm_orthodox', 'left_arm_wrist_spin', 'unknown'
        );
    END IF;
END
$$;
