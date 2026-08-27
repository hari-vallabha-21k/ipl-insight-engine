/**
 * Horizontal or vertical bar series with a single accent. Used for season
 * splits, leaderboards and distributions. Values are labelled directly on the
 * bars so no axis-reading is required for the common "compare a handful of
 * items" case.
 */

interface Bar {
  label: string;
  value: number;
  highlight?: boolean;
}

export function BarSeries({
  bars,
  formatValue = (v) => String(v),
  height = 220,
}: {
  bars: Bar[];
  formatValue?: (v: number) => string;
  height?: number;
}) {
  const max = Math.max(...bars.map((b) => b.value), 1);
  const barHeight = 26;
  const gap = 10;
  const totalHeight = bars.length * (barHeight + gap);
  const labelWidth = 120;
  const width = 640;
  const trackWidth = width - labelWidth - 60;

  return (
    <svg viewBox={`0 0 ${width} ${Math.max(totalHeight, height)}`} className="w-full" role="img" aria-label="Bar chart">
      <defs>
        <linearGradient id="bar-fill" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="rgb(var(--signal))" />
          <stop offset="100%" stopColor="rgb(var(--signal-2))" />
        </linearGradient>
      </defs>
      {bars.map((bar, i) => {
        const y = i * (barHeight + gap);
        const w = (bar.value / max) * trackWidth;
        return (
          <g key={bar.label}>
            <text x={labelWidth - 10} y={y + barHeight / 2 + 4} textAnchor="end" className="fill-[rgb(var(--ink-muted))]" fontSize="12">
              {bar.label}
            </text>
            <rect x={labelWidth} y={y} width={trackWidth} height={barHeight} rx="4" className="fill-[rgb(var(--surface-raised))]" />
            <rect
              x={labelWidth}
              y={y}
              width={Math.max(w, 2)}
              height={barHeight}
              rx="4"
              fill={bar.highlight === false ? "rgb(var(--ink-faint))" : "url(#bar-fill)"}
            />
            <text x={labelWidth + Math.max(w, 2) + 8} y={y + barHeight / 2 + 4} className="fill-[rgb(var(--ink))] font-mono tnum" fontSize="12">
              {formatValue(bar.value)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
