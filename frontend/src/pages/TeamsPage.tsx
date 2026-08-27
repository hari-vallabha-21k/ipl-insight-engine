/**
 * Teams — list and detail.
 *
 * The list shows every franchise with its own colour identity. The detail page
 * carries the team's season-by-season record, a win-percentage trend, and its
 * head-to-head record against every opponent — the Team Analytics module.
 */

import { Link, useParams } from "react-router-dom";
import { motion } from "framer-motion";

import { useHeadToHead, useTeam, useTeams } from "@/api/hooks";
import { Card, Eyebrow, Spinner, ErrorState, Badge, StatCard } from "@/components/ui";
import { LineSeries } from "@/components/charts/LineSeries";
import { DataTable, type Column } from "@/components/DataTable";
import { teamColor } from "@/lib/teamColors";
import type { HeadToHeadRecord } from "@/api/types";
import { int, pct, stat } from "@/lib/format";

// ---------------------------------------------------------------- list page

export function TeamsPage() {
  const teams = useTeams();

  return (
    <div className="space-y-6">
      <header>
        <Eyebrow>Team Analytics</Eyebrow>
        <h1 className="mt-2 text-2xl font-semibold text-ink">Teams</h1>
      </header>

      {teams.isLoading ? (
        <Spinner label="Loading teams…" />
      ) : teams.isError ? (
        <ErrorState onRetry={() => teams.refetch()} />
      ) : teams.data ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {teams.data.map((team, i) => {
            const colors = teamColor(team.primary_colour, team.secondary_colour);
            return (
              <motion.div
                key={team.team_id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.3, delay: Math.min(i * 0.03, 0.3) }}
              >
                <Link to={`/teams/${team.team_id}`}>
                  <Card interactive className="relative overflow-hidden p-5">
                    <div
                      className="absolute inset-y-0 left-0 w-1.5"
                      style={{ background: `linear-gradient(${colors.primary}, ${colors.secondary})` }}
                    />
                    <div className="flex items-center justify-between pl-2">
                      <div>
                        <p className="font-semibold text-ink">{team.team_name}</p>
                        <p className="text-xs text-ink-faint">{team.city}</p>
                      </div>
                      <span
                        className="flex h-10 w-10 items-center justify-center rounded-lg font-mono text-xs font-bold text-white"
                        style={{ backgroundColor: colors.primary }}
                      >
                        {team.short_name}
                      </span>
                    </div>
                    <div className="mt-3 pl-2">
                      {team.is_active ? <Badge tone="positive">Active</Badge> : <Badge>Defunct</Badge>}
                    </div>
                  </Card>
                </Link>
              </motion.div>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

// -------------------------------------------------------------- detail page

export function TeamDetailPage() {
  const { teamId } = useParams();
  const id = Number(teamId);
  const team = useTeam(id);
  const h2h = useHeadToHead(id);

  if (team.isLoading) return <Spinner label="Loading team…" />;
  if (team.isError || !team.data) return <ErrorState title="Team not found" onRetry={() => team.refetch()} />;

  const t = team.data;
  const colors = teamColor(t.primary_colour, t.secondary_colour);

  const h2hColumns: Column<HeadToHeadRecord>[] = [
    {
      key: "opp",
      header: "Opponent",
      render: (r) => (
        <Link to={`/teams/${r.opponent_id}`} className="font-medium text-ink hover:text-signal">
          {r.opponent_name}
        </Link>
      ),
    },
    { key: "p", header: "P", numeric: true, render: (r) => r.matches_played },
    { key: "w", header: "W", numeric: true, render: (r) => <span className="text-positive">{r.wins}</span> },
    { key: "l", header: "L", numeric: true, render: (r) => <span className="text-negative">{r.losses}</span> },
    { key: "wp", header: "Win %", numeric: true, render: (r) => pct(r.win_pct) },
  ];

  return (
    <div className="space-y-6">
      <Link to="/teams" className="inline-flex items-center gap-1.5 text-sm text-ink-muted transition-colors hover:text-ink">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="m15 18-6-6 6-6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        All teams
      </Link>

      <Card className="relative overflow-hidden p-6">
        <div className="absolute inset-x-0 top-0 h-1" style={{ background: `linear-gradient(90deg, ${colors.primary}, ${colors.secondary})` }} />
        <div className="flex flex-wrap items-center gap-4">
          <span
            className="flex h-14 w-14 items-center justify-center rounded-xl font-mono text-lg font-bold text-white"
            style={{ backgroundColor: colors.primary }}
          >
            {t.short_name}
          </span>
          <div>
            <h1 className="text-2xl font-semibold text-ink">{t.team_name}</h1>
            <p className="text-sm text-ink-faint">{t.city}</p>
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Matches" value={int(t.career_matches)} accent />
        <StatCard label="Wins" value={int(t.career_wins)} />
        <StatCard label="Win %" value={pct(t.career_win_pct)} />
        <StatCard label="Titles" value={int(t.titles)} />
      </div>

      {t.seasons.length > 1 && (
        <Card className="p-6">
          <Eyebrow>Win percentage by season</Eyebrow>
          <div className="mt-4">
            <LineSeries
              series={[
                {
                  name: "Win %",
                  color: colors.primary,
                  points: t.seasons.map((s) => ({ x: s.season_year, y: s.win_pct })),
                },
              ]}
            />
          </div>
        </Card>
      )}

      {/* Season record table. */}
      <Card className="p-6">
        <Eyebrow className="mb-4">Season record</Eyebrow>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-line">
                {["Season", "P", "W", "L", "Win %", "NRR"].map((h, i) => (
                  <th key={h} className={`px-3 py-2.5 text-eyebrow font-semibold uppercase text-ink-faint ${i === 0 ? "text-left" : "text-right"}`}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {t.seasons.map((s) => (
                <tr key={s.season_year} className="border-b border-line/60">
                  <td className="px-3 py-2.5 font-medium text-ink">{s.season_year}</td>
                  <td className="px-3 py-2.5 text-right font-mono tnum text-ink-muted">{s.matches_played}</td>
                  <td className="px-3 py-2.5 text-right font-mono tnum text-positive">{s.wins}</td>
                  <td className="px-3 py-2.5 text-right font-mono tnum text-negative">{s.losses}</td>
                  <td className="px-3 py-2.5 text-right font-mono tnum text-ink">{pct(s.win_pct)}</td>
                  <td className={`px-3 py-2.5 text-right font-mono tnum ${(s.net_run_rate ?? 0) >= 0 ? "text-positive" : "text-negative"}`}>
                    {s.net_run_rate !== null ? (s.net_run_rate > 0 ? "+" : "") + stat(s.net_run_rate, 2) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Head-to-head. */}
      <Card className="p-6">
        <Eyebrow className="mb-4">Head-to-head record</Eyebrow>
        {h2h.isLoading ? (
          <Spinner />
        ) : h2h.data && h2h.data.length > 0 ? (
          <DataTable columns={h2hColumns} rows={h2h.data} keyFor={(r) => r.opponent_id} />
        ) : (
          <p className="text-sm text-ink-faint">No head-to-head data.</p>
        )}
      </Card>
    </div>
  );
}
