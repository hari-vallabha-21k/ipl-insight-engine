/**
 * Players — searchable list and the full profile.
 *
 * The list is search-and-sort over the player universe. The profile is the
 * richest view in the app: career batting and bowling readouts, a radar that
 * captures the player's shape, season-by-season trends, and the advanced metrics
 * from the analytics engine (clearly labelled as derived, and shown only when
 * the qualification threshold was met — an unqualified metric renders as a dash,
 * never a fabricated number).
 */

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "framer-motion";

import { usePlayer, usePlayers } from "@/api/hooks";
import { Card, Eyebrow, Spinner, ErrorState, EmptyState, Badge, StatCard, SegmentedControl } from "@/components/ui";
import { RadarChart } from "@/components/charts/RadarChart";
import { LineSeries } from "@/components/charts/LineSeries";
import type { PlayerSummary } from "@/api/types";
import { int, stat, titleCase } from "@/lib/format";

// ---------------------------------------------------------------- list page

const SORTS = [
  { value: "runs", label: "Runs" },
  { value: "wickets", label: "Wickets" },
  { value: "player_name", label: "Name" },
] as const;

export function PlayersPage() {
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<string>("runs");
  const players = usePlayers({ search: search || undefined, sort_by: sortBy, order: sortBy === "player_name" ? "asc" : "desc", limit: 36 });

  return (
    <div className="space-y-6">
      <header>
        <Eyebrow>Player Analytics</Eyebrow>
        <h1 className="mt-2 text-2xl font-semibold text-ink">Players</h1>
      </header>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 sm:max-w-xs">
          <svg viewBox="0 0 24 24" className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="11" cy="11" r="7" />
            <path d="m21 21-4.3-4.3" strokeLinecap="round" />
          </svg>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search players…"
            className="w-full rounded-lg border border-line bg-surface py-2.5 pl-9 pr-3 text-sm text-ink outline-none placeholder:text-ink-faint focus:border-signal/40"
          />
        </div>
        <SegmentedControl value={sortBy} onChange={setSortBy} options={SORTS.map((s) => ({ ...s }))} />
      </div>

      {players.isLoading ? (
        <Spinner label="Loading players…" />
      ) : players.isError ? (
        <ErrorState onRetry={() => players.refetch()} />
      ) : players.data && players.data.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {players.data.data.map((player, i) => (
            <PlayerCard key={player.player_id} player={player} index={i} />
          ))}
        </div>
      ) : (
        <EmptyState title="No players match" message="Try a different search." />
      )}
    </div>
  );
}

function PlayerCard({ player, index }: { player: PlayerSummary; index: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: Math.min(index * 0.02, 0.3) }}
    >
      <Link to={`/players/${player.player_id}`}>
        <Card interactive className="flex items-center gap-3 p-4">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-signal/20 to-signal-2/10 font-mono text-sm font-semibold text-signal">
            {player.display_name.split(" ").map((w) => w[0]).slice(0, 2).join("")}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate font-medium text-ink">{player.display_name}</p>
            <p className="text-xs text-ink-faint">
              {titleCase(player.primary_role)}
              {player.first_season && ` · ${player.first_season}–${player.last_season}`}
            </p>
          </div>
          <svg viewBox="0 0 24 24" className="h-4 w-4 shrink-0 text-ink-faint" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="m9 18 6-6-6-6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </Card>
      </Link>
    </motion.div>
  );
}

// -------------------------------------------------------------- detail page

export function PlayerDetailPage() {
  const { playerId } = useParams();
  const id = Number(playerId);
  const player = usePlayer(id);
  const [trend, setTrend] = useState<"batting" | "bowling">("batting");

  if (player.isLoading) return <Spinner label="Loading profile…" />;
  if (player.isError || !player.data) return <ErrorState title="Player not found" onRetry={() => player.refetch()} />;

  const p = player.data;
  const bat = p.batting;
  const bowl = p.bowling;
  const adv = p.advanced;
  const isBowler = bowl.wickets > 0 && (p.primary_role === "bowler" || p.primary_role === "all_rounder");

  // Radar axes, each normalised against a sensible ceiling for the format.
  const radarAxes = [
    { label: "Runs", value: bat.runs, max: 1200 },
    { label: "Average", value: bat.batting_average ?? 0, max: 55 },
    { label: "Strike rate", value: bat.strike_rate ?? 0, max: 175 },
    { label: "Boundary %", value: bat.boundary_run_pct ?? 0, max: 70 },
    { label: "Consistency", value: adv.consistency_index ?? 0, max: 60 },
    { label: "Impact/100", value: Math.max((adv.batting_impact_per_100 ?? 0) + 25, 0), max: 50 },
  ];

  return (
    <div className="space-y-6">
      <Link to="/players" className="inline-flex items-center gap-1.5 text-sm text-ink-muted transition-colors hover:text-ink">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="m15 18-6-6 6-6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        All players
      </Link>

      {/* Header. */}
      <Card className="flex flex-wrap items-center gap-5 p-6">
        <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-signal to-signal-2 font-mono text-xl font-bold text-white">
          {p.display_name.split(" ").map((w) => w[0]).slice(0, 2).join("")}
        </div>
        <div>
          <h1 className="text-2xl font-semibold text-ink">{p.display_name}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Badge tone="signal">{titleCase(p.primary_role)}</Badge>
            {p.batting_hand !== "unknown" && <Badge>{titleCase(p.batting_hand)}-hand bat</Badge>}
            {p.first_season && (
              <span className="text-sm text-ink-faint">
                {p.first_season}–{p.last_season}
              </span>
            )}
          </div>
          <p className="mt-2 text-xs text-ink-faint">Role inferred from workload — not sourced squad data.</p>
        </div>
      </Card>

      {/* Career readouts. */}
      <section>
        <Eyebrow className="mb-3">Batting</Eyebrow>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4 lg:grid-cols-6">
          <StatCard label="Runs" value={int(bat.runs)} accent />
          <StatCard label="Average" value={stat(bat.batting_average)} />
          <StatCard label="Strike rate" value={stat(bat.strike_rate)} />
          <StatCard label="High score" value={int(bat.highest_score)} />
          <StatCard label="50s / 100s" value={`${bat.fifties}/${bat.hundreds}`} />
          <StatCard label="Sixes" value={int(bat.sixes)} />
        </div>
      </section>

      {isBowler && (
        <section>
          <Eyebrow className="mb-3">Bowling</Eyebrow>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4 lg:grid-cols-6">
            <StatCard label="Wickets" value={int(bowl.wickets)} accent />
            <StatCard label="Economy" value={stat(bowl.economy)} />
            <StatCard label="Average" value={stat(bowl.bowling_average)} />
            <StatCard label="Strike rate" value={stat(bowl.bowling_strike_rate)} />
            <StatCard label="Best" value={`${bowl.best_innings_wickets}w`} />
            <StatCard label="3w hauls" value={int(bowl.three_wicket_hauls)} />
          </div>
        </section>
      )}

      {/* Radar + advanced. */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="flex flex-col items-center p-6">
          <Eyebrow className="self-start">Batting profile</Eyebrow>
          <div className="mt-2 flex flex-1 items-center">
            <RadarChart axes={radarAxes} />
          </div>
        </Card>

        <Card className="p-6">
          <Eyebrow>Advanced metrics</Eyebrow>
          <p className="mb-4 mt-1 text-sm text-ink-muted">
            Derived from the expected-runs model. A dash means the qualification threshold wasn't met.
          </p>
          <div className="space-y-3">
            <AdvancedRow
              label="Consistency Index"
              value={stat(adv.consistency_index)}
              hint="Inverse variance of scores, 0–100"
            />
            <AdvancedRow
              label="Batting Impact"
              value={adv.batting_impact_total !== null ? stat(adv.batting_impact_total, 1) : "—"}
              hint="Runs above the phase-adjusted baseline"
              tone={adv.batting_impact_total !== null ? (adv.batting_impact_total >= 0 ? "positive" : "negative") : undefined}
            />
            <AdvancedRow
              label="Clutch Rating"
              value={stat(adv.clutch_rating, 2)}
              hint="Strike rate under pressure vs own baseline"
              tone={adv.clutch_rating !== null ? (adv.clutch_rating >= 1 ? "positive" : "negative") : undefined}
            />
            <AdvancedRow
              label="Form Index"
              value={stat(adv.form_index, 2)}
              hint="Recent 10 innings vs career"
              tone={adv.form_index !== null ? (adv.form_index >= 1 ? "positive" : "negative") : undefined}
            />
            {isBowler && (
              <AdvancedRow
                label="Bowling Impact"
                value={adv.bowling_impact_total !== null ? stat(adv.bowling_impact_total, 1) : "—"}
                hint="Runs prevented vs baseline"
                tone={adv.bowling_impact_total !== null ? (adv.bowling_impact_total >= 0 ? "positive" : "negative") : undefined}
              />
            )}
          </div>
        </Card>
      </div>

      {/* Season trends. */}
      {(p.batting_by_season.length > 1 || p.bowling_by_season.length > 1) && (
        <Card className="p-6">
          <div className="flex items-center justify-between">
            <Eyebrow>Season trend</Eyebrow>
            {isBowler && (
              <SegmentedControl
                value={trend}
                onChange={setTrend}
                options={[
                  { value: "batting", label: "Batting" },
                  { value: "bowling", label: "Bowling" },
                ]}
              />
            )}
          </div>
          <div className="mt-4">
            {trend === "batting" ? (
              <LineSeries
                series={[
                  {
                    name: "Runs",
                    color: "rgb(var(--signal))",
                    points: p.batting_by_season.map((s) => ({ x: s.season_year, y: s.runs })),
                  },
                ]}
              />
            ) : (
              <LineSeries
                series={[
                  {
                    name: "Wickets",
                    color: "rgb(var(--signal-2))",
                    points: p.bowling_by_season.map((s) => ({ x: s.season_year, y: s.wickets })),
                  },
                ]}
              />
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

function AdvancedRow({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint: string;
  tone?: "positive" | "negative";
}) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-line/60 pb-3 last:border-0 last:pb-0">
      <div>
        <p className="text-sm font-medium text-ink">{label}</p>
        <p className="text-xs text-ink-faint">{hint}</p>
      </div>
      <span
        className={`font-mono text-lg font-semibold tnum ${
          tone === "positive" ? "text-positive" : tone === "negative" ? "text-negative" : "text-ink"
        }`}
      >
        {value}
      </span>
    </div>
  );
}
