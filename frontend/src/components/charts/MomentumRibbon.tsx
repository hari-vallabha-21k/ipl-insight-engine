/**
 * The Momentum Ribbon — the product's signature element.
 *
 * This is the one place the design spends its boldness. It renders a full
 * chasing innings as a single continuous story: the win-probability area filled
 * with the signal gradient (blue when the chase is winning, magenta when it is
 * slipping), the momentum line woven over it, wicket falls as struck markers,
 * and boundaries as faint upticks. It is built as bespoke SVG rather than pulled
 * from a charting library because the gradient-along-a-path treatment and the
 * cricket-specific markers are exactly the details a generic chart would flatten.
 *
 * All geometry is pure math (no D3 runtime dependency): linear scales mapping
 * ball index -> x and value -> y, and an SVG path built from the points.
 */

import { useMemo, useState } from "react";
import type { BallEvent } from "@/api/types";

interface Props {
  balls: BallEvent[];
  target: number | null;
  battingTeamName: string | null;
  height?: number;
}

interface Point {
  x: number;
  y: number;
  ball: BallEvent;
}

const PAD = { top: 16, right: 16, bottom: 28, left: 40 };

function linePath(points: Point[]): string {
  if (points.length === 0) return "";
  return points.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
}

function areaPath(points: Point[], baselineY: number): string {
  if (points.length === 0) return "";
  const line = linePath(points);
  const last = points[points.length - 1];
  const first = points[0];
  return `${line} L${last.x.toFixed(1)},${baselineY} L${first.x.toFixed(1)},${baselineY} Z`;
}

export function MomentumRibbon({ balls, battingTeamName, height = 260 }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const width = 720;

  const model = useMemo(() => {
    const innerW = width - PAD.left - PAD.right;
    const innerH = height - PAD.top - PAD.bottom;
    const n = balls.length;
    const xFor = (i: number) => PAD.left + (n <= 1 ? 0 : (i / (n - 1)) * innerW);

    // Win-probability track (0..1), only meaningful for a chase.
    const hasWp = balls.some((b) => b.win_probability !== null);
    const wpY = (p: number) => PAD.top + (1 - p) * innerH;
    const wpPoints: Point[] = balls.map((b, i) => ({
      x: xFor(i),
      y: wpY(b.win_probability ?? 0.5),
      ball: b,
    }));

    // Momentum track, scaled to its own observed range so the line uses the
    // full height regardless of how volatile the innings was.
    const momenta = balls.map((b) => b.momentum);
    const mMin = Math.min(...momenta, 0);
    const mMax = Math.max(...momenta, 0);
    const mSpan = mMax - mMin || 1;
    const mY = (m: number) => PAD.top + (1 - (m - mMin) / mSpan) * innerH;
    const momentumPoints: Point[] = balls.map((b, i) => ({ x: xFor(i), y: mY(b.momentum), ball: b }));

    const wickets = balls
      .map((b, i) => ({ b, i }))
      .filter(({ b }) => b.is_wicket)
      .map(({ b, i }) => ({ x: xFor(i), y: hasWp ? wpY(b.win_probability ?? 0.5) : mY(b.momentum), ball: b, index: i }));

    // Over gridlines every 6 legal balls, for orientation.
    const overMarks: { x: number; over: number }[] = [];
    let lastOver = 0;
    balls.forEach((b, i) => {
      if (b.over_no !== lastOver) {
        lastOver = b.over_no;
        if (b.over_no % 4 === 1 || b.over_no === 1) overMarks.push({ x: xFor(i), over: b.over_no });
      }
    });

    return { innerH, hasWp, wpPoints, momentumPoints, wickets, overMarks, baselineY: PAD.top + innerH };
  }, [balls, height]);

  if (balls.length === 0) return null;

  const hovered = hover !== null ? balls[hover] : null;
  const hoveredPoint = hover !== null ? model.wpPoints[hover] : null;

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full"
        role="img"
        aria-label={`Win probability and momentum for ${battingTeamName ?? "the batting side"}'s innings`}
        onMouseLeave={() => setHover(null)}
      >
        <defs>
          {/* The signal gradient: blue at high win probability, magenta at low. */}
          <linearGradient id="ribbon-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="rgb(var(--signal))" stopOpacity="0.55" />
            <stop offset="55%" stopColor="rgb(var(--signal))" stopOpacity="0.14" />
            <stop offset="100%" stopColor="rgb(var(--signal-2))" stopOpacity="0.05" />
          </linearGradient>
          <linearGradient id="ribbon-line" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="rgb(var(--signal))" />
            <stop offset="100%" stopColor="rgb(var(--signal-2))" />
          </linearGradient>
        </defs>

        {/* Horizontal reference lines at 25/50/75% win probability. */}
        {model.hasWp &&
          [0.25, 0.5, 0.75].map((p) => {
            const y = PAD.top + (1 - p) * model.innerH;
            return (
              <g key={p}>
                <line x1={PAD.left} y1={y} x2={width - PAD.right} y2={y} stroke="rgb(var(--line))" strokeDasharray="2 4" strokeWidth="1" />
                <text x={PAD.left - 6} y={y + 3} textAnchor="end" className="fill-[rgb(var(--ink-faint))] font-mono" fontSize="9">
                  {p * 100}
                </text>
              </g>
            );
          })}

        {/* Over gridlines. */}
        {model.overMarks.map((m) => (
          <g key={m.over}>
            <line x1={m.x} y1={PAD.top} x2={m.x} y2={model.baselineY} stroke="rgb(var(--line))" strokeWidth="1" opacity="0.4" />
            <text x={m.x} y={height - 10} textAnchor="middle" className="fill-[rgb(var(--ink-faint))] font-mono" fontSize="9">
              {m.over}
            </text>
          </g>
        ))}

        {/* Win-probability area + line (only for a chase). */}
        {model.hasWp && (
          <>
            <path d={areaPath(model.wpPoints, model.baselineY)} fill="url(#ribbon-fill)" />
            <path d={linePath(model.wpPoints)} fill="none" stroke="url(#ribbon-line)" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
          </>
        )}

        {/* Momentum line, dashed and quieter so it reads as a secondary layer.
            In a first innings (no win probability) it becomes the primary line. */}
        <path
          d={linePath(model.momentumPoints)}
          fill="none"
          stroke={model.hasWp ? "rgb(var(--ink-muted))" : "url(#ribbon-line)"}
          strokeWidth={model.hasWp ? 1.25 : 2.5}
          strokeDasharray={model.hasWp ? "3 3" : undefined}
          opacity={model.hasWp ? 0.55 : 1}
          strokeLinejoin="round"
        />

        {/* Wicket markers — the struck moments of the innings. */}
        {model.wickets.map((w) => (
          <g key={w.index}>
            <circle cx={w.x} cy={w.y} r="5" fill="rgb(var(--canvas))" stroke="rgb(var(--negative))" strokeWidth="2" />
            <line x1={w.x} y1={w.y - 8} x2={w.x} y2={w.y - 14} stroke="rgb(var(--negative))" strokeWidth="1.5" />
          </g>
        ))}

        {/* Hover crosshair + focus dot. */}
        {hoveredPoint && (
          <g>
            <line x1={hoveredPoint.x} y1={PAD.top} x2={hoveredPoint.x} y2={model.baselineY} stroke="rgb(var(--signal))" strokeWidth="1" opacity="0.5" />
            <circle cx={hoveredPoint.x} cy={hoveredPoint.y} r="4" fill="rgb(var(--signal))" stroke="rgb(var(--canvas))" strokeWidth="2" />
          </g>
        )}

        {/* Invisible hit targets spanning the full height for easy hovering. */}
        {model.wpPoints.map((p, i) => (
          <rect
            key={i}
            x={p.x - 3}
            y={PAD.top}
            width="6"
            height={model.innerH}
            fill="transparent"
            onMouseEnter={() => setHover(i)}
          />
        ))}
      </svg>

      {/* Tooltip. */}
      {hovered && (
        <div className="pointer-events-none absolute left-0 top-0 rounded-lg border border-line bg-surface-raised px-3 py-2 text-xs shadow-card">
          <div className="font-mono text-ink">
            Over {hovered.over_display} · {hovered.runs_cumulative}/{hovered.wickets_cumulative}
          </div>
          {hovered.win_probability !== null && (
            <div className="mt-0.5 text-signal">Win probability {Math.round(hovered.win_probability * 100)}%</div>
          )}
          {hovered.is_wicket && <div className="mt-0.5 text-negative">Wicket falls</div>}
          {hovered.is_boundary && !hovered.is_wicket && (
            <div className="mt-0.5 text-ink-muted">
              {hovered.batter_runs === 6 ? "Six" : "Four"} · {hovered.striker_name}
            </div>
          )}
        </div>
      )}

      {/* Legend. */}
      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-ink-muted">
        {model.hasWp && (
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-6 rounded-full bg-gradient-to-r from-signal to-signal-2" />
            Win probability
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <span className="h-0 w-6 border-t-2 border-dashed border-ink-muted" />
          Momentum
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-full border-2 border-negative bg-canvas" />
          Wicket
        </span>
      </div>
    </div>
  );
}
