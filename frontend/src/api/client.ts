/**
 * HTTP client and endpoint bindings.
 *
 * One thin fetch wrapper that understands the backend's error envelope, plus a
 * flat `api` object of typed endpoint functions. React Query hooks call these;
 * components never touch fetch directly. The `ApiError` it throws carries the
 * server's stable error code so the UI can branch on `not_found`,
 * `model_unavailable`, etc. rather than string-matching a message.
 */

import type {
  DashboardKpis,
  HeadToHeadComparison,
  HeadToHeadRecord,
  HealthResponse,
  Leaderboard,
  MatchDetail,
  MatchMomentum,
  MatchSummary,
  Page,
  PlayerDetail,
  PlayerSummary,
  SearchResponse,
  SeasonDetail,
  SeasonSummary,
  SeasonTimelinePoint,
  TeamDetail,
  TeamSummary,
  VenueIntelligence,
  VenueSummary,
  WinProbabilityState,
} from "./types";

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  get isModelUnavailable(): boolean {
    return this.code === "model_unavailable";
  }
}

function toQuery(params: Record<string, unknown>): string {
  const entries = Object.entries(params).filter(
    ([, v]) => v !== undefined && v !== null && v !== "",
  );
  if (entries.length === 0) return "";
  const search = new URLSearchParams();
  for (const [key, value] of entries) search.set(key, String(value));
  return `?${search.toString()}`;
}

async function request<T>(path: string, params: Record<string, unknown> = {}): Promise<T> {
  const response = await fetch(`${path}${toQuery(params)}`, {
    headers: { Accept: "application/json" },
  });

  if (!response.ok) {
    let code = "http_error";
    let message = `Request failed with status ${response.status}`;
    let details: Record<string, unknown> = {};
    try {
      const body = await response.json();
      if (body?.error) {
        code = body.error.code ?? code;
        message = body.error.message ?? message;
        details = body.error.details ?? {};
      }
    } catch {
      // Non-JSON error body; keep the generic message.
    }
    throw new ApiError(response.status, code, message, details);
  }

  return (await response.json()) as T;
}

export interface PlayerListParams {
  [key: string]: unknown;
  limit?: number;
  offset?: number;
  sort_by?: string;
  order?: "asc" | "desc";
  search?: string;
  role?: string;
  season?: number;
}

export interface MatchListParams {
  [key: string]: unknown;
  limit?: number;
  offset?: number;
  season?: number;
  team_id?: number;
  venue_id?: number;
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  dashboard: {
    kpis: () => request<DashboardKpis>(`${BASE}/dashboard/kpis`),
    timeline: () => request<SeasonTimelinePoint[]>(`${BASE}/dashboard/timeline`),
  },

  players: {
    list: (params: PlayerListParams = {}) =>
      request<Page<PlayerSummary>>(`${BASE}/players`, params),
    get: (id: number) => request<PlayerDetail>(`${BASE}/players/${id}`),
    leaderboard: (metric: string, limit = 10, season?: number) =>
      request<Leaderboard>(`${BASE}/players/leaderboard`, { metric, limit, season }),
  },

  teams: {
    list: (activeOnly = false) =>
      request<TeamSummary[]>(`${BASE}/teams`, { active_only: activeOnly }),
    get: (id: number) => request<TeamDetail>(`${BASE}/teams/${id}`),
    headToHead: (id: number) =>
      request<HeadToHeadRecord[]>(`${BASE}/teams/${id}/head-to-head`),
  },

  venues: {
    list: (params: { limit?: number; offset?: number; search?: string } = {}) =>
      request<Page<VenueSummary>>(`${BASE}/venues`, params),
    get: (id: number) => request<VenueIntelligence>(`${BASE}/venues/${id}`),
  },

  seasons: {
    list: () => request<SeasonSummary[]>(`${BASE}/seasons`),
    get: (year: number) => request<SeasonDetail>(`${BASE}/seasons/${year}`),
  },

  matches: {
    list: (params: MatchListParams = {}) =>
      request<Page<MatchSummary>>(`${BASE}/matches`, params),
    get: (id: number) => request<MatchDetail>(`${BASE}/matches/${id}`),
  },

  search: (q: string, limit = 10) =>
    request<SearchResponse>(`${BASE}/search`, { q, limit }),

  analytics: {
    momentum: (matchId: number) =>
      request<MatchMomentum>(`${BASE}/analytics/matches/${matchId}/momentum`),
    winProbability: (ballsRemaining: number, wicketsInHand: number, runsRequired: number) =>
      request<WinProbabilityState>(`${BASE}/analytics/win-probability`, {
        balls_remaining: ballsRemaining,
        wickets_in_hand: wicketsInHand,
        runs_required: runsRequired,
      }),
    compare: (playerA: number, playerB: number) =>
      request<HeadToHeadComparison>(`${BASE}/analytics/compare`, {
        player_a: playerA,
        player_b: playerB,
      }),
  },
};
