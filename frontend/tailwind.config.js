/**
 * Design system: "Floodlit Broadcast".
 *
 * The palette is drawn from the subject's own world -- a night IPL match under
 * floodlights -- rather than a generic dashboard theme. The canvas is a deep
 * midnight navy (the sky above a lit stadium), not pure black. The one saturated
 * gesture is the signal gradient (electric blue -> magenta), reserved for the
 * momentum/win-probability ribbon that is the product's signature element.
 * Everything else stays quiet so that ribbon carries the boldness alone.
 *
 * Colours are exposed as CSS custom properties (see index.css) so a single
 * `.light` class on <html> retheme the entire app; the Tailwind tokens below
 * reference those variables rather than hardcoding hex, which is what makes the
 * light/dark switch a one-line change instead of a per-component override.
 */

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class", '[data-theme="dark"]'],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--canvas) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        "surface-raised": "rgb(var(--surface-raised) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        ink: "rgb(var(--ink) / <alpha-value>)",
        "ink-muted": "rgb(var(--ink-muted) / <alpha-value>)",
        "ink-faint": "rgb(var(--ink-faint) / <alpha-value>)",
        // The signal gradient endpoints and its accents.
        signal: "rgb(var(--signal) / <alpha-value>)",
        "signal-2": "rgb(var(--signal-2) / <alpha-value>)",
        positive: "rgb(var(--positive) / <alpha-value>)",
        negative: "rgb(var(--negative) / <alpha-value>)",
        warning: "rgb(var(--warning) / <alpha-value>)",
      },
      fontFamily: {
        // Grotesk for UI; a monospaced face for every number, echoing a
        // scoreboard. The data face is what makes stats feel like readouts.
        sans: ["Space Grotesk", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      fontSize: {
        "stat-xl": ["3.5rem", { lineHeight: "1", letterSpacing: "-0.03em" }],
        "stat-lg": ["2.25rem", { lineHeight: "1", letterSpacing: "-0.02em" }],
        eyebrow: ["0.6875rem", { lineHeight: "1", letterSpacing: "0.18em" }],
      },
      borderRadius: {
        card: "14px",
        pill: "999px",
      },
      boxShadow: {
        card: "0 1px 2px rgb(0 0 0 / 0.20), 0 8px 24px -12px rgb(0 0 0 / 0.35)",
        glow: "0 0 0 1px rgb(var(--signal) / 0.25), 0 0 32px -8px rgb(var(--signal) / 0.45)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        "pulse-dot": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.35" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.4s cubic-bezier(0.16, 1, 0.3, 1) both",
        shimmer: "shimmer 1.6s infinite",
        "pulse-dot": "pulse-dot 1.8s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
