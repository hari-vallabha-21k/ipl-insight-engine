/**
 * Application shell: the persistent frame around every page.
 *
 * A left rail for primary navigation, a top bar carrying the global search and
 * the theme toggle. The rail collapses to a bottom bar on mobile. The wordmark
 * is set in the mono data face to tie the brand to the scoreboard identity.
 */

import { useEffect, useRef, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import clsx from "clsx";

import { useTheme } from "@/lib/theme";
import { api } from "@/api/client";
import type { SearchResult } from "@/api/types";

interface NavItem {
  to: string;
  label: string;
  icon: JSX.Element;
}

const icon = (path: string) => (
  <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    {path.split("|").map((d, i) => (
      <path key={i} d={d} />
    ))}
  </svg>
);

const NAV: NavItem[] = [
  { to: "/", label: "Dashboard", icon: icon("M3 13h8V3H3zM13 21h8V11h-8zM13 3v6h8V3zM3 21h8v-6H3z") },
  { to: "/players", label: "Players", icon: icon("M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2|M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8|M22 21v-2a4 4 0 0 0-3-3.87|M16 3.13a4 4 0 0 1 0 7.75") },
  { to: "/teams", label: "Teams", icon: icon("M12 2 2 7l10 5 10-5zM2 17l10 5 10-5M2 12l10 5 10-5") },
  { to: "/venues", label: "Venues", icon: icon("M12 21s-7-5.4-7-11a7 7 0 0 1 14 0c0 5.6-7 11-7 11z|M12 10a1 1 0 1 0 0-2 1 1 0 0 0 0 2") },
  { to: "/seasons", label: "Seasons", icon: icon("M8 2v4|M16 2v4|M3 10h18|M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z") },
  { to: "/matches", label: "Matches", icon: icon("M4 4v16|M4 12h12|M20 4v16|M8 8h8|M8 16h8") },
  { to: "/compare", label: "Compare", icon: icon("M18 20V10|M12 20V4|M6 20v-6") },
];

function ThemeToggle() {
  const { theme, toggle } = useTheme();
  return (
    <button
      onClick={toggle}
      aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
      className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-surface text-ink-muted transition-colors hover:text-ink"
    >
      {theme === "dark" ? (
        <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
          <path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z" />
        </svg>
      )}
    </button>
  );
}

function GlobalSearch() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  // Keyboard: Cmd/Ctrl-K opens, Escape closes.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
      }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (open) setTimeout(() => inputRef.current?.focus(), 40);
    else {
      setQuery("");
      setResults([]);
    }
  }, [open]);

  // Debounced search.
  useEffect(() => {
    if (query.trim().length < 1) {
      setResults([]);
      return;
    }
    const handle = setTimeout(async () => {
      try {
        const response = await api.search(query, 8);
        setResults(response.results);
        setActive(0);
      } catch {
        setResults([]);
      }
    }, 180);
    return () => clearTimeout(handle);
  }, [query]);

  const go = (result: SearchResult) => {
    const routes: Record<string, string> = {
      player: `/players/${result.entity_id}`,
      team: `/teams/${result.entity_id}`,
      venue: `/venues/${result.entity_id}`,
      season: `/seasons/${result.entity_id}`,
    };
    navigate(routes[result.entity_type]);
    setOpen(false);
  };

  return (
    <>
      <button
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink-faint transition-colors hover:text-ink-muted sm:min-w-[240px]"
      >
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="11" cy="11" r="7" />
          <path d="m21 21-4.3-4.3" strokeLinecap="round" />
        </svg>
        <span className="hidden sm:inline">Search players, teams, venues…</span>
        <span className="ml-auto hidden rounded border border-line px-1.5 py-0.5 font-mono text-[10px] sm:inline">⌘K</span>
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-start justify-center bg-canvas/70 px-4 pt-[12vh] backdrop-blur-sm"
            onClick={() => setOpen(false)}
          >
            <motion.div
              initial={{ opacity: 0, y: -8, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -8, scale: 0.98 }}
              transition={{ duration: 0.16 }}
              className="w-full max-w-xl overflow-hidden rounded-card border border-line bg-surface shadow-glow"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center gap-3 border-b border-line px-4">
                <svg viewBox="0 0 24 24" className="h-5 w-5 text-ink-faint" fill="none" stroke="currentColor" strokeWidth="2">
                  <circle cx="11" cy="11" r="7" />
                  <path d="m21 21-4.3-4.3" strokeLinecap="round" />
                </svg>
                <input
                  ref={inputRef}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "ArrowDown") setActive((a) => Math.min(a + 1, results.length - 1));
                    if (e.key === "ArrowUp") setActive((a) => Math.max(a - 1, 0));
                    if (e.key === "Enter" && results[active]) go(results[active]);
                  }}
                  placeholder="Search…"
                  className="w-full bg-transparent py-4 text-ink outline-none placeholder:text-ink-faint"
                />
              </div>
              {results.length > 0 && (
                <ul className="max-h-80 overflow-y-auto p-2">
                  {results.map((result, i) => (
                    <li key={`${result.entity_type}-${result.entity_id}`}>
                      <button
                        onMouseEnter={() => setActive(i)}
                        onClick={() => go(result)}
                        className={clsx(
                          "flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors",
                          i === active ? "bg-signal/10" : "hover:bg-surface-raised",
                        )}
                      >
                        <span className="rounded border border-line px-1.5 py-0.5 text-[10px] uppercase text-ink-faint">
                          {result.entity_type}
                        </span>
                        <span className="text-sm text-ink">{result.name}</span>
                        {result.subtitle && <span className="ml-auto text-xs text-ink-faint">{result.subtitle}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {query.trim() && results.length === 0 && (
                <p className="px-4 py-6 text-center text-sm text-ink-faint">No matches for “{query}”.</p>
              )}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="floodlight min-h-screen">
      <div className="relative z-10 mx-auto flex max-w-[1400px] gap-0">
        {/* Left rail (desktop). */}
        <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-line px-4 py-6 lg:flex">
          <Wordmark />
          <nav className="mt-8 flex flex-col gap-1">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  clsx(
                    "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                    isActive ? "bg-signal/10 text-signal" : "text-ink-muted hover:bg-surface hover:text-ink",
                  )
                }
              >
                {item.icon}
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto flex items-center gap-2 text-xs text-ink-faint">
            <span className="inline-block h-1.5 w-1.5 animate-pulse-dot rounded-full bg-positive" />
            Data through 2013
          </div>
        </aside>

        {/* Main column. */}
        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-line bg-canvas/80 px-4 py-3 backdrop-blur-md sm:px-6">
            <div className="lg:hidden">
              <Wordmark compact />
            </div>
            <div className="ml-auto flex items-center gap-2">
              <GlobalSearch />
              <ThemeToggle />
            </div>
          </header>

          <main className="px-4 pb-24 pt-6 sm:px-6 lg:pb-10">{children}</main>
        </div>
      </div>

      {/* Bottom nav (mobile). */}
      <nav className="fixed inset-x-0 bottom-0 z-40 flex justify-around border-t border-line bg-surface/95 px-2 py-2 backdrop-blur-md lg:hidden">
        {NAV.slice(0, 5).map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            className={({ isActive }) =>
              clsx(
                "flex flex-col items-center gap-1 rounded-lg px-3 py-1.5 text-[10px] font-medium",
                isActive ? "text-signal" : "text-ink-faint",
              )
            }
          >
            {item.icon}
            {item.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

function Wordmark({ compact = false }: { compact?: boolean }) {
  return (
    <NavLink to="/" className="flex items-center gap-2.5">
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-signal to-signal-2 font-mono text-sm font-bold text-white">
        IPL
      </span>
      {!compact && (
        <span className="font-mono text-sm font-semibold leading-tight text-ink">
          Insight
          <br />
          Engine
        </span>
      )}
    </NavLink>
  );
}
