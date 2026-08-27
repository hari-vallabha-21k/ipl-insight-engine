/**
 * Venues, Seasons, and Compare.
 *
 * Venues → the Venue Intelligence module (par scores, chase bias, spin
 * friendliness). Seasons → the Season Explorer (Orange/Purple cap, leaders).
 * Compare → the Head-to-Head module, pitting two players across their career
 * metrics with a per-metric winner call.
 */

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "framer-motion";

import {
  useComparison,
  usePlayers,
  useSeason,
  useSeasons,
  useVenue,
  useVenues,
} from "@/api/hooks";
import { Card, Eyebrow, Spinner, ErrorState, EmptyState, Badge, StatCard } from "@/components/ui";
import { BarSeries } from "@/components/charts/BarSeries";
import type { PlayerSummary, VenueSummary } from "@/api/types";
import { int, pct, stat } from "@/lib/format";

// ============================================================ VENUES ========

export function VenuesPage() {
  const [search, setSearch] = useState("");
  const venues = useVenues({ search: search || undefined, limit: 48 });

  return (
    <div className="space-y-6">
      <header>
        <Eyebrow>Venue Intelligence</Eyebrow>
        <h1 className="mt-2 text-2xl font-semibold text-ink">Venues</h1>
      </header>

      <div className="relative sm:max-w-xs">
        <svg viewBox="0 0 24 24" className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="11" cy="11" r="7" />
          <path d="m21 21-4.3-4.3" strokeLinecap="round" />
        </svg>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search venues…"
          className="w-full rounded-lg border border-line bg-surface py-2.5 pl-9 pr-3 text-sm text-ink outline-none placeholder:text-ink-faint focus:border-signal/40"
        />
      </div>

      {venues.isLoading ? (
        <Spinner label="Loading venues…" />
      ) : venues.isError ? (
        <ErrorState onRetry={() => venues.refetch()} />
      ) : venues.data && venues.data.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {venues.data.data.map((venue, i) => (
            <VenueCard key={venue.venue_id} venue={venue} index={i} />
          ))}
        </div>
      ) : (
        <EmptyState title="No venues match" message="Try a different search." />
      )}
    </div>
  );
}

function VenueCard({ venue, index }: { venue: VenueSummary; index: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: Math.min(index * 0.02, 0.3) }}
    >
      <Link to={`/venues/${venue.venue_id}`}>
        <Card interactive className="p-5">
          <p className="font-medium text-ink">{venue.venue_name}</p>
          <p className="mt-1 text-xs text-ink-faint">
            {venue.city}
            {venue.country !== "India" && `, ${venue.country}`}
          </p>
        </Card>
      </Link>
    </motion.div>
  );
}

export function VenueDetailPage() {
  const { venueId } = useParams();
  const id = Number(venueId);
  const venue = useVenue(id);

  if (venue.isLoading) return <Spinner label="Loading venue…" />;
  if (venue.isError || !venue.data) return <ErrorState title="Venue not found" onRetry={() => venue.refetch()} />;

  const v = venue.data;

  if (v.matches_hosted === 0) {
    return (
      <div className="space-y-6">
        <BackLink to="/venues" label="All venues" />
        <Card className="p-6">
          <h1 className="text-2xl font-semibold text-ink">{v.venue_name}</h1>
          <p className="mt-1 text-sm text-ink-faint">{v.city}</p>
        </Card>
        <EmptyState title="No matches at this venue yet" message="This ground is in the dataset but hasn't hosted a fixture in the loaded seasons." />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <BackLink to="/venues" label="All venues" />

      <Card className="p-6">
        <h1 className="text-2xl font-semibold text-ink">{v.venue_name}</h1>
        <p className="mt-1 text-sm text-ink-faint">
          {v.city}
          {v.country !== "India" && `, ${v.country}`} · {v.matches_hosted} matches
          {v.first_season && ` · ${v.first_season}–${v.last_season}`}
        </p>
      </Card>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Avg 1st innings" value={stat(v.avg_first_innings_score, 1)} accent />
        <StatCard label="Highest total" value={int(v.highest_first_innings_score)} />
        <StatCard label="Highest chase" value={int(v.highest_successful_chase)} />
        <StatCard label="Lowest defended" value={int(v.lowest_defended_total)} />
      </div>

      {/* Bat-first vs chase split — the venue's character. */}
      <Card className="p-6">
        <Eyebrow>Bat first vs chase</Eyebrow>
        <p className="mb-4 mt-1 text-sm text-ink-muted">Share of decided matches won by each approach.</p>
        <div className="grid grid-cols-2 gap-4">
          <SplitBar label="Bat first" value={v.bat_first_win_pct} color="rgb(var(--signal))" />
          <SplitBar label="Chase" value={v.chase_win_pct} color="rgb(var(--signal-2))" />
        </div>
        {v.spin_friendliness !== null && (
          <div className="mt-6 border-t border-line pt-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-ink">Spin friendliness</p>
                <p className="text-xs text-ink-faint">Pace economy minus spin economy</p>
              </div>
              <Badge tone={v.spin_friendliness > 0 ? "warning" : "neutral"}>
                {v.spin_friendliness > 0 ? "Spin-friendly" : "Pace-friendly"} · {stat(v.spin_friendliness, 2)}
              </Badge>
            </div>
          </div>
        )}
        {v.toss_win_to_match_win_pct !== null && (
          <div className="mt-4 flex items-center justify-between border-t border-line pt-4">
            <div>
              <p className="text-sm font-medium text-ink">Toss advantage</p>
              <p className="text-xs text-ink-faint">Toss winners who also won the match</p>
            </div>
            <span className="font-mono text-lg font-semibold tnum text-ink">{pct(v.toss_win_to_match_win_pct)}</span>
          </div>
        )}
      </Card>
    </div>
  );
}

function SplitBar({ label, value, color }: { label: string; value: number | null; color: string }) {
  const v = value ?? 0;
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <span className="text-sm text-ink-muted">{label}</span>
        <span className="font-mono text-lg font-semibold tnum text-ink">{pct(value)}</span>
      </div>
      <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-surface-raised">
        <motion.div
          initial={{ width: 0 }}
          animate={{ width: `${v}%` }}
          transition={{ duration: 0.6, ease: "easeOut" }}
          className="h-full rounded-full"
          style={{ backgroundColor: color }}
        />
      </div>
    </div>
  );
}

// ============================================================ SEASONS =======

export function SeasonsPage() {
  const seasons = useSeasons();

  return (
    <div className="space-y-6">
      <header>
        <Eyebrow>Season Explorer</Eyebrow>
        <h1 className="mt-2 text-2xl font-semibold text-ink">Seasons</h1>
      </header>

      {seasons.isLoading ? (
        <Spinner label="Loading seasons…" />
      ) : seasons.isError ? (
        <ErrorState onRetry={() => seasons.refetch()} />
      ) : seasons.data ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {seasons.data.map((season, i) => (
            <motion.div
              key={season.season_year}
              initial={{ opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.3, delay: Math.min(i * 0.03, 0.3) }}
            >
              <Link to={`/seasons/${season.season_year}`}>
                <Card interactive className="p-6 text-center">
                  <p className="font-mono text-stat-lg font-semibold tnum text-ink">{season.season_year}</p>
                  <p className="mt-1 text-xs text-ink-faint">{season.num_matches} matches</p>
                </Card>
              </Link>
            </motion.div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function SeasonDetailPage() {
  const { seasonYear } = useParams();
  const year = Number(seasonYear);
  const season = useSeason(year);

  if (season.isLoading) return <Spinner label="Loading season…" />;
  if (season.isError || !season.data) return <ErrorState title="Season not found" onRetry={() => season.refetch()} />;

  const s = season.data;

  return (
    <div className="space-y-6">
      <BackLink to="/seasons" label="All seasons" />

      <Card className="p-6">
        <Eyebrow>Season</Eyebrow>
        <h1 className="mt-2 font-mono text-stat-lg font-semibold tnum text-ink">IPL {s.label}</h1>
        <p className="mt-1 text-sm text-ink-faint">{s.num_matches} matches</p>
      </Card>

      {/* Cap holders. */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {s.orange_cap && (
          <Card className="p-6">
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full" style={{ backgroundColor: "#F7A721" }} />
              <Eyebrow>Orange Cap</Eyebrow>
            </div>
            <Link to={`/players/${s.orange_cap.player_id}`} className="mt-3 block">
              <p className="text-lg font-semibold text-ink hover:text-signal">{s.orange_cap.player_name}</p>
            </Link>
            <p className="mt-1 font-mono text-stat-lg font-semibold tnum text-ink">{int(s.orange_cap.value)}</p>
            <p className="text-sm text-ink-muted">runs {s.orange_cap.secondary !== null && `· SR ${stat(s.orange_cap.secondary)}`}</p>
          </Card>
        )}
        {s.purple_cap && (
          <Card className="p-6">
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full" style={{ backgroundColor: "#8B5CF6" }} />
              <Eyebrow>Purple Cap</Eyebrow>
            </div>
            <Link to={`/players/${s.purple_cap.player_id}`} className="mt-3 block">
              <p className="text-lg font-semibold text-ink hover:text-signal">{s.purple_cap.player_name}</p>
            </Link>
            <p className="mt-1 font-mono text-stat-lg font-semibold tnum text-ink">{int(s.purple_cap.value)}</p>
            <p className="text-sm text-ink-muted">wickets {s.purple_cap.secondary !== null && `· Econ ${stat(s.purple_cap.secondary)}`}</p>
          </Card>
        )}
      </div>

      {/* Leaderboards. */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-6">
          <Eyebrow className="mb-4">Top run scorers</Eyebrow>
          <BarSeries
            bars={s.top_run_scorers.slice(0, 8).map((e, i) => ({ label: e.player_name, value: e.value, highlight: i === 0 }))}
            formatValue={(v) => int(v)}
          />
        </Card>
        <Card className="p-6">
          <Eyebrow className="mb-4">Top wicket takers</Eyebrow>
          <BarSeries
            bars={s.top_wicket_takers.slice(0, 8).map((e, i) => ({ label: e.player_name, value: e.value, highlight: i === 0 }))}
            formatValue={(v) => int(v)}
          />
        </Card>
      </div>
    </div>
  );
}

// ============================================================ COMPARE =======

export function ComparePage() {
  const [a, setA] = useState<PlayerSummary | null>(null);
  const [b, setB] = useState<PlayerSummary | null>(null);
  const comparison = useComparison(a?.player_id ?? null, b?.player_id ?? null);

  return (
    <div className="space-y-6">
      <header>
        <Eyebrow>Head-to-Head</Eyebrow>
        <h1 className="mt-2 text-2xl font-semibold text-ink">Compare players</h1>
        <p className="mt-1 text-sm text-ink-muted">Pick two players to see their career metrics side by side.</p>
      </header>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <PlayerPicker label="Player A" selected={a} onSelect={setA} accent="signal" />
        <PlayerPicker label="Player B" selected={b} onSelect={setB} accent="signal-2" />
      </div>

      {a && b && a.player_id === b.player_id && (
        <EmptyState title="Pick two different players" message="Choose distinct players to compare." />
      )}

      {comparison.isLoading && <Spinner label="Comparing…" />}
      {comparison.data && (
        <Card className="overflow-hidden p-0">
          <div className="grid grid-cols-[1fr_auto_1fr] items-center border-b border-line bg-surface-raised px-6 py-4">
            <p className="font-semibold text-signal">{comparison.data.entity_a_name}</p>
            <p className="text-eyebrow uppercase text-ink-faint">vs</p>
            <p className="text-right font-semibold" style={{ color: "rgb(var(--signal-2))" }}>
              {comparison.data.entity_b_name}
            </p>
          </div>
          <div>
            {comparison.data.metrics.map((metric) => (
              <div key={metric.metric} className="grid grid-cols-[1fr_auto_1fr] items-center gap-3 border-b border-line/60 px-6 py-3 last:border-0">
                <span
                  className={`font-mono text-lg font-semibold tnum ${
                    metric.better === "a" ? "text-positive" : "text-ink"
                  }`}
                >
                  {metric.player_a !== null ? stat(metric.player_a) : "—"}
                  {metric.better === "a" && <span className="ml-1.5 text-xs">◄</span>}
                </span>
                <span className="min-w-[120px] text-center text-xs uppercase tracking-wide text-ink-faint">{metric.label}</span>
                <span
                  className={`text-right font-mono text-lg font-semibold tnum ${
                    metric.better === "b" ? "text-positive" : "text-ink"
                  }`}
                >
                  {metric.better === "b" && <span className="mr-1.5 text-xs">►</span>}
                  {metric.player_b !== null ? stat(metric.player_b) : "—"}
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function PlayerPicker({
  label,
  selected,
  onSelect,
  accent,
}: {
  label: string;
  selected: PlayerSummary | null;
  onSelect: (p: PlayerSummary | null) => void;
  accent: "signal" | "signal-2";
}) {
  const [query, setQuery] = useState("");
  const players = usePlayers({ search: query || undefined, sort_by: "runs", order: "desc", limit: 6 });
  const accentColor = accent === "signal" ? "rgb(var(--signal))" : "rgb(var(--signal-2))";

  if (selected) {
    return (
      <Card className="flex items-center gap-3 p-4" >
        <div className="flex h-11 w-11 items-center justify-center rounded-full font-mono text-sm font-semibold text-white" style={{ backgroundColor: accentColor }}>
          {selected.display_name.split(" ").map((w) => w[0]).slice(0, 2).join("")}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-xs uppercase text-ink-faint">{label}</p>
          <p className="truncate font-medium text-ink">{selected.display_name}</p>
        </div>
        <button onClick={() => onSelect(null)} className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink-muted hover:text-ink">
          Change
        </button>
      </Card>
    );
  }

  return (
    <Card className="p-4">
      <p className="mb-2 text-xs uppercase text-ink-faint">{label}</p>
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search a player…"
        className="w-full rounded-lg border border-line bg-surface py-2 px-3 text-sm text-ink outline-none placeholder:text-ink-faint focus:border-signal/40"
      />
      {players.data && players.data.data.length > 0 && (
        <ul className="mt-2 space-y-1">
          {players.data.data.map((player) => (
            <li key={player.player_id}>
              <button
                onClick={() => onSelect(player)}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm text-ink transition-colors hover:bg-surface-raised"
              >
                <span className="text-ink">{player.display_name}</span>
                <span className="ml-auto text-xs text-ink-faint">{player.primary_role.replace(/_/g, " ")}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- shared

function BackLink({ to, label }: { to: string; label: string }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1.5 text-sm text-ink-muted transition-colors hover:text-ink">
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="m15 18-6-6 6-6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {label}
    </Link>
  );
}
