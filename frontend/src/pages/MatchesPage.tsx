/**
 * Matches — list and the full Match Explorer.
 *
 * The list is a filterable feed. The detail page is where the signature Momentum
 * Ribbon lives: it opens on the innings that had a chase (where win probability
 * is defined) and lets the reader step between innings. Scorecard totals,
 * partnerships and the phase breakdown sit beneath.
 */

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "framer-motion";

import { useMatch, useMatches, useMomentum, useSeasons } from "@/api/hooks";
import { Card, Eyebrow, Spinner, ErrorState, EmptyState, Badge, SegmentedControl } from "@/components/ui";
import { MomentumRibbon } from "@/components/charts/MomentumRibbon";
import { DataTable, type Column } from "@/components/DataTable";
import type { MatchSummary, PartnershipEntry } from "@/api/types";
import { formatDate, int, resultText, stat, titleCase } from "@/lib/format";

// ---------------------------------------------------------------- list page

export function MatchesPage() {
  const [season, setSeason] = useState<number | undefined>(undefined);
  const seasons = useSeasons();
  const matches = useMatches({ season, limit: 40 });

  const columns: Column<MatchSummary>[] = [
    { key: "date", header: "Date", render: (m) => <span className="text-ink-muted">{formatDate(m.match_date)}</span> },
    {
      key: "teams",
      header: "Match",
      render: (m) => (
        <span className="font-medium text-ink">
          {m.team1_name} <span className="text-ink-faint">v</span> {m.team2_name}
        </span>
      ),
    },
    { key: "venue", header: "Venue", render: (m) => <span className="text-ink-muted">{m.city ?? m.venue_name}</span> },
    {
      key: "stage",
      header: "Stage",
      render: (m) => (m.stage === "league" ? <span className="text-ink-faint">League</span> : <Badge tone="warning">{titleCase(m.stage)}</Badge>),
    },
    {
      key: "result",
      header: "Result",
      render: (m) => <span className="text-sm text-ink-muted">{resultText(m.result_type, m.result_margin, m.winner_name)}</span>,
    },
  ];

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Eyebrow>Match Explorer</Eyebrow>
          <h1 className="mt-2 text-2xl font-semibold text-ink">Matches</h1>
        </div>
        {seasons.data && (
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setSeason(undefined)}
              className={`rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors ${
                season === undefined ? "border-signal/40 bg-signal/10 text-signal" : "border-line bg-surface text-ink-muted hover:text-ink"
              }`}
            >
              All
            </button>
            {seasons.data.map((s) => (
              <button
                key={s.season_year}
                onClick={() => setSeason(s.season_year)}
                className={`rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors ${
                  season === s.season_year ? "border-signal/40 bg-signal/10 text-signal" : "border-line bg-surface text-ink-muted hover:text-ink"
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>
        )}
      </header>

      {matches.isLoading ? (
        <Spinner label="Loading matches…" />
      ) : matches.isError ? (
        <ErrorState onRetry={() => matches.refetch()} />
      ) : matches.data && matches.data.data.length > 0 ? (
        <Card>
          <MatchTableLinked columns={columns} rows={matches.data.data} />
        </Card>
      ) : (
        <EmptyState title="No matches found" message="Try a different season." />
      )}
    </div>
  );
}

// A thin wrapper making each row a link to the explorer.
function MatchTableLinked({ columns, rows }: { columns: Column<MatchSummary>[]; rows: MatchSummary[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-line">
            {columns.map((c) => (
              <th key={c.key} className="px-4 py-3 text-left text-eyebrow font-semibold uppercase text-ink-faint">
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => (
            <tr key={m.match_id} className="border-b border-line/60 transition-colors hover:bg-surface-raised">
              {columns.map((c) => (
                <td key={c.key} className="px-4 py-3">
                  <Link to={`/matches/${m.match_id}`} className="block">
                    {c.render(m)}
                  </Link>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// -------------------------------------------------------------- detail page

export function MatchDetailPage() {
  const { matchId } = useParams();
  const id = Number(matchId);
  const match = useMatch(id);
  const momentum = useMomentum(id);

  if (match.isLoading) return <Spinner label="Loading match…" />;
  if (match.isError || !match.data) return <ErrorState title="Match not found" onRetry={() => match.refetch()} />;

  const m = match.data;

  return (
    <div className="space-y-6">
      <Link to="/matches" className="inline-flex items-center gap-1.5 text-sm text-ink-muted transition-colors hover:text-ink">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="m15 18-6-6 6-6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        All matches
      </Link>

      {/* Match header. */}
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4 }}>
        <Card className="p-6">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="signal">IPL {m.season_year}</Badge>
            {m.stage !== "league" && <Badge tone="warning">{titleCase(m.stage)}</Badge>}
            <span className="text-sm text-ink-faint">{formatDate(m.match_date)}</span>
            <span className="text-sm text-ink-faint">· {m.venue_name}</span>
          </div>

          <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
            {m.innings.slice(0, 2).map((inn, i) => (
              <div key={inn.innings_id} className={i === 1 ? "sm:text-right" : ""}>
                <p className="text-lg font-semibold text-ink">{inn.batting_team_name}</p>
                <p className="mt-1 font-mono text-stat-lg font-semibold tnum text-ink">
                  {inn.total_runs}
                  <span className="text-ink-muted">/{inn.total_wickets}</span>
                </p>
                <p className="text-sm text-ink-muted">
                  {inn.overs} ov · RR {stat(inn.run_rate, 2)}
                </p>
              </div>
            ))}
            {m.innings.length >= 2 && (
              <div className="hidden font-mono text-sm text-ink-faint sm:block">vs</div>
            )}
          </div>

          <div className="mt-5 border-t border-line pt-4">
            <p className="font-medium text-signal">{resultText(m.result_type, m.result_margin, m.winner_name)}</p>
            {m.player_of_match_name && (
              <p className="mt-1 text-sm text-ink-muted">
                Player of the match · <span className="text-ink">{m.player_of_match_name}</span>
              </p>
            )}
            {m.toss_winner_name && (
              <p className="mt-0.5 text-sm text-ink-faint">
                {m.toss_winner_name} won the toss, chose to {m.toss_decision}
              </p>
            )}
          </div>
        </Card>
      </motion.div>

      {/* Momentum ribbon — the signature. */}
      {momentum.isLoading ? (
        <Card className="p-6">
          <Spinner label="Computing momentum…" />
        </Card>
      ) : momentum.data && momentum.data.innings.length > 0 ? (
        <MomentumSection innings={momentum.data.innings} />
      ) : momentum.isError ? (
        <Card className="p-6">
          <ErrorState
            title="Momentum unavailable"
            message="The analytics models may not be trained. Run `make train` and refresh."
            onRetry={() => momentum.refetch()}
          />
        </Card>
      ) : null}

      {/* Phase breakdown. */}
      <Card className="p-6">
        <Eyebrow>Innings phases</Eyebrow>
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          {m.innings.slice(0, 2).map((inn) => (
            <div key={inn.innings_id} className="rounded-lg border border-line bg-surface-raised p-4">
              <p className="text-sm font-medium text-ink">{inn.batting_team_name}</p>
              <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                <PhaseCell label="Powerplay" value={inn.powerplay_runs} />
                <PhaseCell label="Death" value={inn.death_runs} />
                <PhaseCell label="Boundaries" value={inn.boundary_fours + inn.boundary_sixes} />
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

function PhaseCell({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <p className="font-mono text-xl font-semibold tnum text-ink">{int(value)}</p>
      <p className="text-eyebrow uppercase text-ink-faint">{label}</p>
    </div>
  );
}

function MomentumSection({ innings }: { innings: import("@/api/types").InningsMomentum[] }) {
  const [active, setActive] = useState(() => {
    // Open on the chase if there is one — it's where win probability lives.
    const chase = innings.findIndex((i) => i.target !== null);
    return chase >= 0 ? chase : 0;
  });
  const current = innings[active];

  const partnershipColumns: Column<PartnershipEntry>[] = [
    { key: "wkt", header: "Wkt", numeric: true, render: (p) => p.wicket_number },
    {
      key: "pair",
      header: "Partnership",
      render: (p) => (
        <span className="text-ink">
          {p.batter_a_name} <span className="text-ink-faint">&amp;</span> {p.batter_b_name}
        </span>
      ),
    },
    { key: "runs", header: "Runs", numeric: true, render: (p) => p.runs },
    { key: "balls", header: "Balls", numeric: true, render: (p) => p.balls },
    { key: "rr", header: "RR", numeric: true, render: (p) => stat(p.run_rate, 2) },
  ];

  return (
    <Card className="p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Eyebrow>Match Momentum</Eyebrow>
          <p className="mt-1 text-sm text-ink-muted">
            {current.target !== null
              ? `${current.batting_team_name} chasing ${current.target}`
              : `${current.batting_team_name} batting first`}
          </p>
        </div>
        {innings.length > 1 && (
          <SegmentedControl
            value={String(active)}
            onChange={(v) => setActive(Number(v))}
            options={innings.map((inn, i) => ({ value: String(i), label: inn.batting_team_name ?? `Innings ${i + 1}` }))}
          />
        )}
      </div>

      <div className="mt-5">
        <MomentumRibbon
          balls={current.balls}
          target={current.target}
          battingTeamName={current.batting_team_name}
        />
      </div>

      {current.partnerships.length > 0 && (
        <div className="mt-6 border-t border-line pt-5">
          <Eyebrow className="mb-3">Partnerships</Eyebrow>
          <DataTable columns={partnershipColumns} rows={current.partnerships} keyFor={(p) => p.wicket_number} />
        </div>
      )}
    </Card>
  );
}
