/**
 * Radar chart for player profiles.
 *
 * Plots several normalised metrics on a polygon so a player's shape is legible
 * at a glance -- a big-hitting, low-consistency batter has a visibly different
 * silhouette from an accumulator. Each axis is normalised independently against
 * a supplied max, because raw runs and strike rate share no scale.
 */

interface Axis {
  label: string;
  value: number;
  max: number;
}

export function RadarChart({ axes, size = 260 }: { axes: Axis[]; size?: number }) {
  const cx = size / 2;
  const cy = size / 2;
  const radius = size / 2 - 44;
  const n = axes.length;
  if (n < 3) return null;

  const angleFor = (i: number) => (Math.PI * 2 * i) / n - Math.PI / 2;
  const pointFor = (i: number, r: number) => ({
    x: cx + Math.cos(angleFor(i)) * r,
    y: cy + Math.sin(angleFor(i)) * r,
  });

  const dataPoints = axes.map((a, i) => {
    const norm = a.max > 0 ? Math.min(a.value / a.max, 1) : 0;
    return pointFor(i, norm * radius);
  });
  const polygon = dataPoints.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="w-full max-w-[280px]" role="img" aria-label="Player metric radar">
      <defs>
        <linearGradient id="radar-fill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="rgb(var(--signal))" stopOpacity="0.35" />
          <stop offset="100%" stopColor="rgb(var(--signal-2))" stopOpacity="0.2" />
        </linearGradient>
      </defs>

      {/* Concentric reference rings. */}
      {[0.25, 0.5, 0.75, 1].map((r) => (
        <polygon
          key={r}
          points={axes.map((_, i) => {
            const p = pointFor(i, r * radius);
            return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
          }).join(" ")}
          fill="none"
          stroke="rgb(var(--line))"
          strokeWidth="1"
        />
      ))}

      {/* Spokes. */}
      {axes.map((_, i) => {
        const p = pointFor(i, radius);
        return <line key={i} x1={cx} y1={cy} x2={p.x} y2={p.y} stroke="rgb(var(--line))" strokeWidth="1" />;
      })}

      {/* Data polygon. */}
      <polygon points={polygon} fill="url(#radar-fill)" stroke="rgb(var(--signal))" strokeWidth="2" strokeLinejoin="round" />
      {dataPoints.map((p, i) => (
        <circle key={i} cx={p.x} cy={p.y} r="3" fill="rgb(var(--signal))" />
      ))}

      {/* Axis labels. */}
      {axes.map((a, i) => {
        const p = pointFor(i, radius + 20);
        const anchor = Math.abs(p.x - cx) < 8 ? "middle" : p.x > cx ? "start" : "end";
        return (
          <text key={i} x={p.x} y={p.y} textAnchor={anchor} dominantBaseline="middle" className="fill-[rgb(var(--ink-muted))]" fontSize="10">
            {a.label}
          </text>
        );
      })}
    </svg>
  );
}
