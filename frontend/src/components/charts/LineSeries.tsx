/**
 * Multi-series line chart for season trends (runs by season, average over time).
 * Shares the ribbon's visual language -- signal-coloured lines, tabular axis
 * labels -- so charts across the app feel like one family.
 */

interface SeriesPoint {
  x: number | string;
  y: number | null;
}

interface Series {
  name: string;
  color: string;
  points: SeriesPoint[];
}

export function LineSeries({
  series,
  height = 240,
  yLabel,
}: {
  series: Series[];
  height?: number;
  yLabel?: string;
}) {
  const width = 680;
  const pad = { top: 16, right: 20, bottom: 32, left: 44 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;

  const allPoints = series.flatMap((s) => s.points.filter((p) => p.y !== null));
  const yMax = Math.max(...allPoints.map((p) => p.y as number), 1);
  const yMin = Math.min(...allPoints.map((p) => p.y as number), 0);
  const yScale = (v: number) => pad.top + (1 - (v - yMin) / (yMax - yMin || 1)) * innerH;

  const xs = Array.from(new Set(series.flatMap((s) => s.points.map((p) => String(p.x))))).sort();
  const xScale = (x: string) => {
    const idx = xs.indexOf(x);
    return pad.left + (xs.length <= 1 ? innerW / 2 : (idx / (xs.length - 1)) * innerW);
  };

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={yLabel ?? "Trend chart"}>
      {[0, 0.5, 1].map((t) => {
        const v = yMin + t * (yMax - yMin);
        const y = yScale(v);
        return (
          <g key={t}>
            <line x1={pad.left} y1={y} x2={width - pad.right} y2={y} stroke="rgb(var(--line))" strokeDasharray="2 4" strokeWidth="1" />
            <text x={pad.left - 8} y={y + 3} textAnchor="end" className="fill-[rgb(var(--ink-faint))] font-mono" fontSize="9">
              {Math.round(v)}
            </text>
          </g>
        );
      })}
      {xs.map((x) => (
        <text key={x} x={xScale(x)} y={height - 12} textAnchor="middle" className="fill-[rgb(var(--ink-faint))] font-mono" fontSize="9">
          {x}
        </text>
      ))}
      {series.map((s) => {
        const pts = s.points
          .filter((p) => p.y !== null)
          .map((p) => `${xScale(String(p.x)).toFixed(1)},${yScale(p.y as number).toFixed(1)}`);
        if (pts.length === 0) return null;
        return (
          <g key={s.name}>
            <path d={`M${pts.join(" L")}`} fill="none" stroke={s.color} strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
            {s.points
              .filter((p) => p.y !== null)
              .map((p, i) => (
                <circle key={i} cx={xScale(String(p.x))} cy={yScale(p.y as number)} r="3" fill={s.color} />
              ))}
          </g>
        );
      })}
    </svg>
  );
}
