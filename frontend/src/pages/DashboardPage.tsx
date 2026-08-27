/**
 * Dashboard — the landing page and the product's thesis.
 *
 * The hero opens on the most characteristic thing in the subject's world: a live
 * headline stat with the signal gradient, framed as a broadcast lower-third
 * rather than the generic "big number + label" card. Below it, a scoreboard grid
 * of KPIs, the per-season scoring timeline, and a peek at the run-scoring
 * leaderboard that invites a click through to the players module.
 */

import { motion } from "framer-motion";
import { Link } from "react-router-dom";

import { useKpis, useLeaderboard, useTimeline } from "@/api/hooks";
import { StatCard, Card, Eyebrow, Spinner, ErrorState } from "@/components/ui";
import { LineSeries } from "@/components/charts/LineSeries";
import { BarSeries } from "@/components/charts/BarSeries";
import { compact, int, pct, stat } from "@/lib/format";

export function DashboardPage() {
  const kpis = useKpis();
  const timeline = useTimeline();
  const runsBoard = useLeaderboard("runs", 8);

  if (kpis.isError) {
    return (
      <ErrorState
        title="Couldn't load the dashboard"
        message="The API may not be running. Start it with `make api` and refresh."
        onRetry={() => kpis.refetch()}
      />
    );
  }

  return (
    <div className="space-y-8">
      {/* Hero. */}
      <motion.section
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
        className="relative overflow-hidden rounded-card border border-line bg-surface p-8 sm:p-10"
      >
        <div className="pointer-events-none absolute -right-16 -top-16 h-64 w-64 rounded-full bg-gradient-to-br from-signal/20 to-signal-2/10 blur-3xl" />
        <div className="relative">
          <Eyebrow>Interactive Cricket Analytics</Eyebrow>
          <h1 className="mt-4 max-w-2xl text-3xl font-semibold leading-tight text-ink sm:text-4xl">
            Every ball of the IPL, turned into a story you can{" "}
            <span className="bg-gradient-to-r from-signal to-signal-2 bg-clip-text text-transparent">read and explore</span>.
          </h1>
          <p className="mt-4 max-w-xl text-ink-muted">
            Ball-by-ball data across {kpis.data ? `${kpis.data.total_seasons} seasons` : "every season"}, advanced metrics
            derived from an expected-runs model, and live match momentum with calibrated win probability.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              to="/matches"
              className="rounded-lg bg-signal px-5 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-90"
            >
              Explore matches
            </Link>
            <Link
              to="/players"
              className="rounded-lg border border-line bg-surface-raised px-5 py-2.5 text-sm font-semibold text-ink transition-colors hover:border-signal/40"
            >
              Browse players
            </Link>
          </div>
        </div>
      </motion.section>

      {/* KPI grid. */}
      {kpis.isLoading ? (
        <Spinner label="Loading tournament totals…" />
      ) : kpis.data ? (
        <section>
          <Eyebrow className="mb-3">Tournament at a glance</Eyebrow>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
            <StatCard label="Matches" value={int(kpis.data.total_matches)} accent delay={0} />
            <StatCard label="Runs scored" value={compact(kpis.data.total_runs)} delay={0.04} />
            <StatCard label="Wickets" value={int(kpis.data.total_wickets)} delay={0.08} />
            <StatCard label="Players" value={int(kpis.data.total_players)} delay={0.12} />
            <StatCard label="Boundaries" value={int(kpis.data.total_boundaries)} delay={0.16} />
            <StatCard label="Highest total" value={int(kpis.data.highest_team_score)} delay={0.2} />
          </div>
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatCard
              label="Avg first innings"
              value={stat(kpis.data.avg_first_innings_score, 1)}
              sub="Runs, batting first"
            />
            <StatCard label="Chase success" value={pct(kpis.data.chase_success_pct)} sub="Second-innings win rate" />
            <StatCard label="Teams" value={int(kpis.data.total_teams)} sub="Franchises, all-time" />
          </div>
        </section>
      ) : null}

      {/* Timeline + leaderboard. */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-6">
          <Eyebrow>Scoring by season</Eyebrow>
          <p className="mb-4 mt-1 text-sm text-ink-muted">Average first-innings total per edition.</p>
          {timeline.isLoading ? (
            <Spinner />
          ) : timeline.data ? (
            <LineSeries
              series={[
                {
                  name: "Avg first innings",
                  color: "rgb(var(--signal))",
                  points: timeline.data.map((p) => ({ x: p.season_year, y: p.avg_first_innings })),
                },
              ]}
            />
          ) : null}
        </Card>

        <Card className="p-6">
          <div className="flex items-center justify-between">
            <div>
              <Eyebrow>Leading run scorers</Eyebrow>
              <p className="mb-4 mt-1 text-sm text-ink-muted">All-time, across the dataset.</p>
            </div>
            <Link to="/players" className="text-sm font-medium text-signal hover:underline">
              View all
            </Link>
          </div>
          {runsBoard.isLoading ? (
            <Spinner />
          ) : runsBoard.data ? (
            <BarSeries
              bars={runsBoard.data.entries.map((e, i) => ({
                label: e.player_name,
                value: e.value,
                highlight: i === 0,
              }))}
              formatValue={(v) => int(v)}
            />
          ) : null}
        </Card>
      </div>
    </div>
  );
}
