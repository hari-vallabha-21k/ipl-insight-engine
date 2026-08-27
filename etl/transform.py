"""Transform: clean, resolve entities, and engineer the load-ready frames.

Everything here is vectorised pandas. The deliveries frame is ~260k rows; a
per-row Python loop would turn a two-second transform into a two-minute one and
would be the wrong shape for the larger multi-league dataset in the roadmap.

Output is a set of frames that map 1:1 onto the ORM tables, with surrogate keys
already assigned so the loader can stream them straight into ``COPY``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.core.logging import get_logger
from etl.normalize import (
    DISMISSAL_KIND_MAP,
    EXTRAS_TYPE_MAP,
    MATCH_STAGE_MAP,
    TEAM_SEEDS,
    VENUE_SEEDS,
    build_player_resolver,
    build_team_resolver,
    build_venue_resolver,
    clean_display,
    normalise_key,
)
from etl.extract import RawData

logger = get_logger(__name__)

#: Bowler-credited dismissals, mirrored from the enum for vectorised use.
BOWLER_CREDITED = frozenset(
    {"bowled", "caught", "caught_and_bowled", "lbw", "stumped", "hit_wicket"}
)

#: Role-derivation thresholds. Chosen so that a player must have a genuine
#: sustained workload in a discipline before it is claimed as their role --
#: 60 balls is ten overs bowled, 120 balls faced is roughly four T20 innings.
MIN_BALLS_BOWLED_FOR_BOWLER = 60
MIN_BALLS_FACED_FOR_BATTER = 120
MIN_BALLS_FACED_FOR_TAIL = 30


@dataclass
class TransformedData:
    teams: pd.DataFrame
    team_aliases: pd.DataFrame
    venues: pd.DataFrame
    venue_aliases: pd.DataFrame
    players: pd.DataFrame
    seasons: pd.DataFrame
    matches: pd.DataFrame
    innings: pd.DataFrame
    deliveries: pd.DataFrame
    wickets: pd.DataFrame

    def row_counts(self) -> dict[str, int]:
        return {
            name: len(getattr(self, name))
            for name in (
                "teams", "team_aliases", "venues", "venue_aliases", "players",
                "seasons", "matches", "innings", "deliveries", "wickets",
            )
        }


# ---------------------------------------------------------------------------
# Dimensions
# ---------------------------------------------------------------------------


def build_team_dimension() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Teams come from the curated seed list, not from the data.

    Deriving the dimension from observed strings would produce one row per
    historical name. The seed list is the authority; the data must conform to it.
    """
    rows, alias_rows = [], []
    for idx, seed in enumerate(TEAM_SEEDS, start=1):
        rows.append(
            {
                "team_id": idx,
                "team_name": seed.name,
                "short_name": seed.short_name,
                "city": seed.city,
                "primary_colour": seed.primary_colour,
                "secondary_colour": seed.secondary_colour,
                "logo_url": None,
                "first_season": seed.first_season,
                "last_season": seed.last_season,
                "is_active": seed.is_active,
            }
        )
        for alias in seed.aliases:
            alias_rows.append(
                {"team_id": idx, "alias": alias, "is_historical_name": True}
            )
        alias_rows.append(
            {"team_id": idx, "alias": seed.short_name, "is_historical_name": False}
        )

    aliases = pd.DataFrame(alias_rows)
    aliases.insert(0, "alias_id", range(1, len(aliases) + 1))
    return pd.DataFrame(rows), aliases


def build_venue_dimension() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, alias_rows = [], []
    for idx, seed in enumerate(VENUE_SEEDS, start=1):
        rows.append(
            {
                "venue_id": idx,
                "venue_name": seed.name,
                "city": seed.city,
                "country": seed.country,
                "capacity": None,
                "latitude": None,
                "longitude": None,
            }
        )
        for alias in seed.aliases:
            alias_rows.append({"venue_id": idx, "alias": alias})

    aliases = pd.DataFrame(alias_rows or [{"venue_id": 1, "alias": "__none__"}])
    aliases = aliases[aliases["alias"] != "__none__"]
    if not aliases.empty:
        aliases.insert(0, "alias_id", range(1, len(aliases) + 1))
    return pd.DataFrame(rows), aliases


def build_player_dimension(deliveries: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    """Every name appearing in any player-bearing column becomes a player row."""
    resolver = build_player_resolver()

    name_series = [
        deliveries["striker"], deliveries["non_striker"], deliveries["bowler"],
        deliveries["player_dismissed"], deliveries["fielder"],
        matches["player_of_match"],
    ]
    raw_names = pd.concat(name_series, ignore_index=True).dropna().astype(str)
    # The fielder column can hold multiple names for a joint effort.
    raw_names = raw_names.str.split(r"[,/]").explode().str.strip()
    raw_names = raw_names[raw_names.str.len() > 0]

    canonical = {
        clean_display(n): resolver.resolve(n, strict=False) for n in raw_names.unique()
    }
    unique_players = sorted(set(canonical.values()))

    players = pd.DataFrame(
        {
            "player_id": range(1, len(unique_players) + 1),
            "player_name": unique_players,
            "display_name": unique_players,
            "batting_hand": "unknown",
            "bowling_style": "unknown",
            "primary_role": "unknown",
            "country": None,
            "is_overseas": None,
            "date_of_birth": None,
        }
    )
    logger.info("built player dimension", extra={"players": len(players)})
    return players


def derive_player_roles(
    players: pd.DataFrame, deliveries: pd.DataFrame
) -> pd.DataFrame:
    """Infer ``primary_role`` from observed workload.

    Source ball-by-ball data carries no squad metadata, so role is inferred
    rather than known. This is stated explicitly in the API response schema so
    that consumers do not mistake it for authoritative. A curated override file
    at ``data/external/player_attributes.csv`` takes precedence when present.
    """
    faced = (
        deliveries[deliveries["is_legal_delivery"]]
        .groupby("striker_id")
        .size()
        .rename("balls_faced")
    )
    bowled = (
        deliveries[deliveries["is_legal_delivery"]]
        .groupby("bowler_id")
        .size()
        .rename("balls_bowled")
    )
    workload = (
        players[["player_id"]]
        .join(faced, on="player_id")
        .join(bowled, on="player_id")
        .fillna({"balls_faced": 0, "balls_bowled": 0})
    )

    is_bowler = workload["balls_bowled"] >= MIN_BALLS_BOWLED_FOR_BOWLER
    is_batter = workload["balls_faced"] >= MIN_BALLS_FACED_FOR_BATTER
    is_tail = workload["balls_faced"] >= MIN_BALLS_FACED_FOR_TAIL

    workload["primary_role"] = np.select(
        [is_bowler & is_batter, is_bowler, is_batter, is_tail],
        ["all_rounder", "bowler", "batter", "batter"],
        default="unknown",
    )

    out = players.drop(columns=["primary_role"]).merge(
        workload[["player_id", "primary_role"]], on="player_id", how="left"
    )
    out["primary_role"] = out["primary_role"].fillna("unknown")
    logger.info(
        "derived player roles",
        extra=out["primary_role"].value_counts().to_dict(),
    )
    return out


def build_season_dimension(matches: pd.DataFrame) -> pd.DataFrame:
    """Season year is taken from the match date, not the season label.

    Labels are inconsistent across releases -- ``2007/08`` means IPL 2008 but
    ``2020/21`` means IPL 2020 -- so parsing them yields the wrong year for at
    least one edition. Every IPL season has been contained within a single
    calendar year, which makes the date an unambiguous source. The raw label is
    retained purely for display.
    """
    frame = matches[["season_year", "season_label", "match_date"]].copy()
    grouped = frame.groupby("season_year")
    seasons = pd.DataFrame(
        {
            "season_year": grouped.size().index,
            "label": grouped["season_label"].agg(
                lambda s: s.mode().iat[0] if not s.mode().empty else str(s.iat[0])
            ),
            "start_date": grouped["match_date"].min(),
            "end_date": grouped["match_date"].max(),
            "num_matches": grouped.size().values,
        }
    ).reset_index(drop=True)
    seasons["host_country"] = "India"
    seasons["num_teams"] = None
    for col in (
        "champion_team_id", "runner_up_team_id",
        "orange_cap_player_id", "purple_cap_player_id",
    ):
        seasons[col] = None
    return seasons


# ---------------------------------------------------------------------------
# Matches
# ---------------------------------------------------------------------------


def transform_matches(
    raw: pd.DataFrame, teams: pd.DataFrame, venues: pd.DataFrame
) -> pd.DataFrame:
    team_resolver = build_team_resolver()
    venue_resolver = build_venue_resolver()
    team_id = dict(zip(teams["team_name"], teams["team_id"]))
    venue_id = dict(zip(venues["venue_name"], venues["venue_id"]))

    df = raw.copy()
    df["match_date"] = pd.to_datetime(
        df["match_date"], errors="coerce", format="mixed", dayfirst=False
    )
    unparsed = int(df["match_date"].isna().sum())
    if unparsed:
        raise ValueError(f"{unparsed} match rows have an unparseable date.")

    df["season_year"] = df["match_date"].dt.year.astype(int)
    df["season_label"] = df["season"].astype(str).str.strip()
    df["match_date"] = df["match_date"].dt.date

    def _team(col: str) -> pd.Series:
        return df[col].map(
            lambda v: team_id[team_resolver.resolve(v)] if pd.notna(v) else None
        )

    df["team1_id"] = _team("team1")
    df["team2_id"] = _team("team2")
    df["toss_winner_id"] = _team("toss_winner")
    df["winner_id"] = _team("winner")
    df["venue_id"] = df["venue"].map(lambda v: venue_id[venue_resolver.resolve(v)])

    df["toss_decision"] = (
        df["toss_decision"].astype("string").str.strip().str.lower()
        .map({"bat": "bat", "field": "field", "bowl": "field"})
    )

    result_raw = df["result"].astype("string").str.strip().str.lower()
    df["result_type"] = result_raw.map(
        {
            "runs": "runs", "wickets": "wickets", "tie": "tie",
            "no result": "no_result", "no_result": "no_result",
        }
    )
    # Older releases omit `result`; infer it from who won and by what margin.
    inferred = np.where(
        df["winner_id"].isna(), "no_result",
        np.where(df["winner_id"] == df["team1_id"], "runs", "wickets"),
    )
    df["result_type"] = df["result_type"].fillna(pd.Series(inferred, index=df.index))
    # A super over is recorded as a tie in the source but has a winner; the
    # schema's no_result check demands the two agree.
    df["is_super_over"] = (
        df["super_over"].astype("string").str.strip().str.upper().isin(["Y", "YES", "TRUE", "1"])
    )
    df.loc[df["is_super_over"] & df["winner_id"].notna(), "result_type"] = "tie"
    df.loc[df["winner_id"].isna() & ~df["is_super_over"], "result_type"] = "no_result"

    df["applied_dls"] = (
        df["method"].astype("string").str.strip().str.upper()
        .isin(["D/L", "DL", "D/L METHOD", "DLS", "Y", "1"])
    )
    df["result_margin"] = pd.to_numeric(df["result_margin"], errors="coerce")
    df["target_runs"] = pd.to_numeric(df["target_runs"], errors="coerce")
    df["target_overs"] = pd.to_numeric(df["target_overs"], errors="coerce")
    df["match_number"] = pd.to_numeric(df["match_number"], errors="coerce")
    df["city"] = df["city"].map(lambda v: clean_display(v) if pd.notna(v) else None)

    stage = (
        df["match_type"].astype("string").str.strip().str.lower().map(MATCH_STAGE_MAP)
    )
    df["stage"] = stage.fillna("league")
    # Fallback for releases with no fixture-type column: the chronologically
    # last match of each season is the final. Flagged as a heuristic in docs.
    if stage.isna().all():
        last = df.sort_values("match_date").groupby("season_year").tail(1).index
        df.loc[last, "stage"] = "final"
        logger.warning(
            "source has no match_type column; final inferred from date ordering"
        )

    df["source_match_id"] = df["source_match_id"].astype(str).str.strip()
    df = df.sort_values(["match_date", "source_match_id"]).reset_index(drop=True)
    df.insert(0, "match_id", range(1, len(df) + 1))

    df["player_of_match"] = df["player_of_match"].map(
        lambda v: clean_display(v) if pd.notna(v) else None
    )

    columns = [
        "match_id", "source_match_id", "season_year", "season_label", "match_date",
        "match_number", "stage", "venue_id", "city", "team1_id", "team2_id",
        "toss_winner_id", "toss_decision", "winner_id", "result_type",
        "result_margin", "is_super_over", "applied_dls", "target_runs",
        "target_overs", "player_of_match",
    ]
    logger.info("transformed matches", extra={"rows": len(df)})
    return df[columns]


# ---------------------------------------------------------------------------
# Deliveries
# ---------------------------------------------------------------------------


def transform_deliveries(
    raw: pd.DataFrame, matches: pd.DataFrame, players: pd.DataFrame
) -> pd.DataFrame:
    """Clean deliveries and engineer per-ball features.

    Engineered columns: ``ball_sequence``, ``legal_ball_sequence``, ``phase``,
    the boolean event flags, and the running ``runs_cumulative`` /
    ``wickets_cumulative`` state that drives worm graphs and win probability.
    """
    resolver = build_player_resolver()
    pid = dict(zip(players["player_name"], players["player_id"]))

    def to_pid(series: pd.Series) -> pd.Series:
        lookup = {
            n: pid.get(resolver.resolve(n, strict=False))
            for n in series.dropna().astype(str).unique()
        }
        return series.map(lambda v: lookup.get(str(v)) if pd.notna(v) else None)

    df = raw.copy()
    df["source_match_id"] = df["source_match_id"].astype(str).str.strip()
    match_key = dict(zip(matches["source_match_id"], matches["match_id"]))
    df["match_id"] = df["source_match_id"].map(match_key)

    orphans = int(df["match_id"].isna().sum())
    if orphans:
        raise ValueError(
            f"{orphans} delivery rows reference a match_id absent from matches.csv. "
            "The two files are from different dataset releases."
        )
    df["match_id"] = df["match_id"].astype(int)

    df["innings_no"] = pd.to_numeric(df["innings_no"], errors="raise").astype(int)
    df["over_no"] = pd.to_numeric(df["over_no"], errors="raise").astype(int)
    df["ball_no"] = pd.to_numeric(df["ball_no"], errors="raise").astype(int)
    # Some releases number overs 0..19, others 1..20. Normalise to 1-indexed.
    if df["over_no"].min() == 0:
        df["over_no"] += 1
        logger.info("source overs were 0-indexed; shifted to 1-indexed")

    df["batter_runs"] = pd.to_numeric(df["batter_runs"], errors="coerce").fillna(0).astype(int)
    df["extra_runs"] = pd.to_numeric(df["extra_runs"], errors="coerce").fillna(0).astype(int)
    df["total_runs"] = df["batter_runs"] + df["extra_runs"]

    df["extras_type"] = (
        df["extras_type"].astype("string").str.strip().str.lower().map(EXTRAS_TYPE_MAP)
    )
    df.loc[df["extra_runs"] == 0, "extras_type"] = pd.NA
    # An extras_type with no runs, or runs with no type, both violate the schema
    # check; default an untyped positive extra to a leg bye, the commonest case.
    df.loc[(df["extra_runs"] > 0) & df["extras_type"].isna(), "extras_type"] = "leg_bye"

    df["is_legal_delivery"] = ~df["extras_type"].isin(["wide", "no_ball"])

    df["striker_id"] = to_pid(df["striker"])
    df["non_striker_id"] = to_pid(df["non_striker"])
    df["bowler_id"] = to_pid(df["bowler"])

    df = df.sort_values(["match_id", "innings_no", "over_no", "ball_no"], kind="mergesort")
    grp = df.groupby(["match_id", "innings_no"], sort=False)
    df["ball_sequence"] = grp.cumcount() + 1
    df["legal_ball_sequence"] = grp["is_legal_delivery"].cumsum().astype(int)

    df["phase"] = np.select(
        [df["over_no"] <= 6, df["over_no"] <= 15], ["powerplay", "middle"], default="death"
    )

    df["is_boundary_four"] = df["batter_runs"] == 4
    df["is_boundary_six"] = df["batter_runs"] == 6
    df["is_dot_ball"] = df["is_legal_delivery"] & (df["total_runs"] == 0)

    dismissal = (
        df["dismissal_kind"].astype("string").str.strip().str.lower().map(DISMISSAL_KIND_MAP)
    )
    has_player_out = df["player_dismissed"].notna() & (
        df["player_dismissed"].astype("string").str.strip().str.len() > 0
    )
    df["dismissal_kind_clean"] = dismissal
    df["is_wicket"] = has_player_out & dismissal.notna()

    df["runs_cumulative"] = grp["total_runs"].cumsum().astype(int)
    df["wickets_cumulative"] = grp["is_wicket"].cumsum().astype(int)

    df = df.reset_index(drop=True)
    df.insert(0, "delivery_id", range(1, len(df) + 1))
    logger.info(
        "transformed deliveries",
        extra={"rows": len(df), "wickets": int(df["is_wicket"].sum())},
    )
    return df


def build_innings(deliveries: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    """Aggregate deliveries into innings rows, then back-fill ``innings_id``."""
    teams = matches.set_index("match_id")[["team1_id", "team2_id"]]

    agg = deliveries.groupby(["match_id", "innings_no"], sort=True).agg(
        total_runs=("total_runs", "sum"),
        total_wickets=("is_wicket", "sum"),
        legal_balls=("is_legal_delivery", "sum"),
        total_extras=("extra_runs", "sum"),
        boundary_fours=("is_boundary_four", "sum"),
        boundary_sixes=("is_boundary_six", "sum"),
        dot_balls=("is_dot_ball", "sum"),
    ).reset_index()

    phase = (
        deliveries.pivot_table(
            index=["match_id", "innings_no"], columns="phase",
            values=["total_runs", "is_wicket"], aggfunc="sum", fill_value=0,
        )
    )
    phase.columns = [f"{a}_{b}" for a, b in phase.columns]
    phase = phase.reset_index()
    agg = agg.merge(phase, on=["match_id", "innings_no"], how="left")

    for src, dest in (
        ("total_runs_powerplay", "powerplay_runs"), ("is_wicket_powerplay", "powerplay_wickets"),
        ("total_runs_middle", "middle_runs"), ("is_wicket_middle", "middle_wickets"),
        ("total_runs_death", "death_runs"), ("is_wicket_death", "death_wickets"),
    ):
        agg[dest] = agg[src].fillna(0).astype(int) if src in agg else 0
    agg = agg.drop(columns=[c for c in agg.columns if c.startswith(("total_runs_", "is_wicket_"))])

    # Batting side: innings 1 and 3 are batted by whichever team batted first.
    bat_first = np.where(
        matches["toss_decision"].eq("bat"),
        matches["toss_winner_id"],
        np.where(
            matches["toss_winner_id"] == matches["team1_id"],
            matches["team2_id"], matches["team1_id"],
        ),
    )
    bat_first = pd.Series(bat_first, index=matches["match_id"]).astype("Int64")
    # Fall back to team1 where the toss is unrecorded.
    bat_first = bat_first.fillna(matches.set_index("match_id")["team1_id"])

    agg["bat_first_id"] = agg["match_id"].map(bat_first)
    agg = agg.join(teams, on="match_id")
    other = np.where(
        agg["bat_first_id"] == agg["team1_id"], agg["team2_id"], agg["team1_id"]
    )
    first_batting = agg["innings_no"] % 2 == 1
    agg["batting_team_id"] = np.where(first_batting, agg["bat_first_id"], other).astype(int)
    agg["bowling_team_id"] = np.where(first_batting, other, agg["bat_first_id"]).astype(int)

    agg["is_super_over"] = agg["innings_no"] > 2
    first_totals = (
        agg[agg["innings_no"] == 1].set_index("match_id")["total_runs"] + 1
    )
    agg["target"] = np.where(
        agg["innings_no"] == 2, agg["match_id"].map(first_totals), np.nan
    )

    agg = agg.sort_values(["match_id", "innings_no"]).reset_index(drop=True)
    agg.insert(0, "innings_id", range(1, len(agg) + 1))

    for col in (
        "total_runs", "total_wickets", "legal_balls", "total_extras",
        "boundary_fours", "boundary_sixes", "dot_balls",
    ):
        agg[col] = agg[col].astype(int)

    columns = [
        "innings_id", "match_id", "innings_no", "batting_team_id", "bowling_team_id",
        "total_runs", "total_wickets", "legal_balls", "total_extras",
        "boundary_fours", "boundary_sixes", "dot_balls",
        "powerplay_runs", "powerplay_wickets", "middle_runs", "middle_wickets",
        "death_runs", "death_wickets", "target", "is_super_over",
    ]
    logger.info("built innings", extra={"rows": len(agg)})
    return agg[columns]


def build_wickets(deliveries: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """Explode dismissal events out of the deliveries frame."""
    resolver = build_player_resolver()
    pid = dict(zip(players["player_name"], players["player_id"]))

    def to_pid(series: pd.Series) -> pd.Series:
        lookup = {
            n: pid.get(resolver.resolve(n, strict=False))
            for n in series.dropna().astype(str).unique()
        }
        return series.map(lambda v: lookup.get(str(v)) if pd.notna(v) else None)

    src = deliveries[deliveries["is_wicket"]].copy()
    # A joint catch lists several fielders; credit the first named.
    fielder = (
        src["fielder"].astype("string").str.split(r"[,/]").str[0].str.strip()
    )

    out = pd.DataFrame(
        {
            "delivery_id": src["delivery_id"].values,
            "match_id": src["match_id"].values,
            "innings_id": src["innings_id"].values,
            "player_out_id": to_pid(src["player_dismissed"]).values,
            "dismissal_kind": src["dismissal_kind_clean"].values,
            "fielder_id": to_pid(fielder).values,
        }
    )
    out["is_bowler_credited"] = out["dismissal_kind"].isin(BOWLER_CREDITED)
    out["bowler_id"] = np.where(
        out["is_bowler_credited"], src["bowler_id"].values, None
    )
    out["wicket_number"] = src["wickets_cumulative"].values

    unmatched = int(out["player_out_id"].isna().sum())
    if unmatched:
        raise ValueError(f"{unmatched} dismissals name a player absent from the dimension.")

    out = out.reset_index(drop=True)
    out.insert(0, "wicket_id", range(1, len(out) + 1))
    out["player_out_id"] = out["player_out_id"].astype(int)
    logger.info("built wickets", extra={"rows": len(out)})
    return out


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def transform(raw: RawData) -> TransformedData:
    teams, team_aliases = build_team_dimension()
    venues, venue_aliases = build_venue_dimension()

    matches = transform_matches(raw.matches, teams, venues)
    players = build_player_dimension(raw.deliveries, raw.matches)

    deliveries = transform_deliveries(raw.deliveries, matches, players)
    innings = build_innings(deliveries, matches)

    innings_key = {
        (m, i): iid
        for m, i, iid in zip(innings["match_id"], innings["innings_no"], innings["innings_id"])
    }
    deliveries["innings_id"] = [
        innings_key[(m, i)]
        for m, i in zip(deliveries["match_id"], deliveries["innings_no"])
    ]

    wickets = build_wickets(deliveries, players)
    players = derive_player_roles(players, deliveries)
    seasons = build_season_dimension(matches)

    # Player-of-match resolves after the dimension exists.
    pid = dict(zip(players["player_name"], players["player_id"]))
    resolver = build_player_resolver()
    matches["player_of_match_id"] = matches["player_of_match"].map(
        lambda v: pid.get(resolver.resolve(v, strict=False)) if pd.notna(v) else None
    )
    matches = matches.drop(columns=["player_of_match", "season_label"])

    # First/last season per player, for the search and profile screens.
    match_season = matches.set_index("match_id")["season_year"]
    appearances = pd.concat(
        [
            deliveries[["striker_id", "match_id"]].rename(columns={"striker_id": "player_id"}),
            deliveries[["bowler_id", "match_id"]].rename(columns={"bowler_id": "player_id"}),
        ]
    )
    appearances["season_year"] = appearances["match_id"].map(match_season)
    span = appearances.groupby("player_id")["season_year"].agg(["min", "max"])
    players = players.join(span, on="player_id")
    players = players.rename(columns={"min": "first_season", "max": "last_season"})

    data = TransformedData(
        teams=teams, team_aliases=team_aliases, venues=venues,
        venue_aliases=venue_aliases, players=players, seasons=seasons,
        matches=matches, innings=innings,
        deliveries=deliveries, wickets=wickets,
    )
    logger.info("transform complete", extra=data.row_counts())
    return data
