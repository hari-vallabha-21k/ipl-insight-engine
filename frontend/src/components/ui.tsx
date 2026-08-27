/**
 * UI primitives.
 *
 * The vocabulary every page is built from. Kept deliberately small and
 * composable -- a Card is a surface, a StatCard is the scoreboard readout, and
 * the state components (loading / error / empty) exist so every data view
 * handles all three cases the same way rather than each page inventing its own.
 */

import { motion } from "framer-motion";
import type { ReactNode } from "react";
import clsx from "clsx";

// ------------------------------------------------------------------- surface

export function Card({
  children,
  className,
  interactive = false,
}: {
  children: ReactNode;
  className?: string;
  interactive?: boolean;
}) {
  return (
    <div
      className={clsx(
        "rounded-card border border-line bg-surface shadow-card",
        interactive && "transition-colors hover:border-signal/40 hover:bg-surface-raised",
        className,
      )}
    >
      {children}
    </div>
  );
}

// ------------------------------------------------------------------- eyebrow

export function Eyebrow({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p className={clsx("text-eyebrow font-semibold uppercase text-ink-faint", className)}>
      {children}
    </p>
  );
}

// ------------------------------------------------------------------ stat card

/**
 * The scoreboard readout: a large tabular number over a small label. The number
 * uses the mono data face; an optional accent tints it for hero KPIs. This is
 * intentionally *not* the template "big number + gradient" card -- the accent is
 * used sparingly and most cards are ink-coloured.
 */
export function StatCard({
  label,
  value,
  sub,
  accent = false,
  delay = 0,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  accent?: boolean;
  delay?: number;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay, ease: [0.16, 1, 0.3, 1] }}
    >
      <Card className="p-5">
        <Eyebrow>{label}</Eyebrow>
        <p
          className={clsx(
            "mt-3 font-mono text-stat-lg font-semibold tnum",
            accent ? "text-signal" : "text-ink",
          )}
        >
          {value}
        </p>
        {sub && <p className="mt-1 text-sm text-ink-muted">{sub}</p>}
      </Card>
    </motion.div>
  );
}

// --------------------------------------------------------------------- badge

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "signal" | "positive" | "negative" | "warning";
}) {
  const tones: Record<string, string> = {
    neutral: "bg-surface-raised text-ink-muted border-line",
    signal: "bg-signal/10 text-signal border-signal/25",
    positive: "bg-positive/10 text-positive border-positive/25",
    negative: "bg-negative/10 text-negative border-negative/25",
    warning: "bg-warning/10 text-warning border-warning/25",
  };
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-pill border px-2.5 py-0.5 text-xs font-medium",
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}

// -------------------------------------------------------------------- states

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-ink-muted">
      <div className="relative h-8 w-8">
        <div className="absolute inset-0 rounded-full border-2 border-line" />
        <div className="absolute inset-0 animate-spin rounded-full border-2 border-transparent border-t-signal" />
      </div>
      {label && <p className="text-sm">{label}</p>}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
}: {
  title?: string;
  message?: string;
  onRetry?: () => void;
}) {
  // Error copy states what happened and how to recover, in the interface's
  // voice -- no apology, no vagueness (per the design brief on failure states).
  return (
    <Card className="flex flex-col items-center gap-3 p-10 text-center">
      <div className="flex h-10 w-10 items-center justify-center rounded-full bg-negative/10 text-negative">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M12 8v5M12 16h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
      <div>
        <p className="font-semibold text-ink">{title}</p>
        {message && <p className="mt-1 text-sm text-ink-muted">{message}</p>}
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-2 rounded-lg border border-line bg-surface-raised px-4 py-2 text-sm font-medium text-ink transition-colors hover:border-signal/40"
        >
          Try again
        </button>
      )}
    </Card>
  );
}

export function EmptyState({ title, message, action }: { title: string; message?: string; action?: ReactNode }) {
  // An empty screen is an invitation to act, not a dead end.
  return (
    <Card className="flex flex-col items-center gap-3 p-12 text-center">
      <div className="flex h-10 w-10 items-center justify-center rounded-full bg-surface-raised text-ink-faint">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" strokeLinecap="round" />
        </svg>
      </div>
      <div>
        <p className="font-semibold text-ink">{title}</p>
        {message && <p className="mt-1 text-sm text-ink-muted">{message}</p>}
      </div>
      {action}
    </Card>
  );
}

// ----------------------------------------------------------------- skeleton

export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={clsx("relative overflow-hidden rounded-lg bg-surface-raised", className)}>
      <div className="absolute inset-0 -translate-x-full animate-shimmer bg-gradient-to-r from-transparent via-line/40 to-transparent" />
    </div>
  );
}

// -------------------------------------------------------------------- pills

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="inline-flex rounded-lg border border-line bg-surface p-1">
      {options.map((option) => (
        <button
          key={option.value}
          onClick={() => onChange(option.value)}
          className={clsx(
            "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
            value === option.value
              ? "bg-signal/15 text-signal"
              : "text-ink-muted hover:text-ink",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
