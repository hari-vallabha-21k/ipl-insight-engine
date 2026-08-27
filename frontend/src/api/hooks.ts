/**
 * React Query hooks — one per endpoint.
 *
 * Query keys are structured arrays so related caches invalidate together and
 * the devtools read clearly. `staleTime` is generous (five minutes) because the
 * underlying data is a static historical warehouse that only changes on a
 * reload; there is no benefit to refetching a player's career on window focus.
 */

import { useQuery } from "@tanstack/react-query";

import { api, type MatchListParams, type PlayerListParams } from "./client";

const FIVE_MINUTES = 5 * 60 * 1000;

const shared = { staleTime: FIVE_MINUTES, retry: 1 } as const;

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: api.health, ...shared });

export const useKpis = () =>
  useQuery({ queryKey: ["dashboard", "kpis"], queryFn: api.dashboard.kpis, ...shared });

export const useTimeline = () =>
  useQuery({ queryKey: ["dashboard", "timeline"], queryFn: api.dashboard.timeline, ...shared });

export const usePlayers = (params: PlayerListParams) =>
  useQuery({ queryKey: ["players", params], queryFn: () => api.players.list(params), ...shared });

export const usePlayer = (id: number | null) =>
  useQuery({
    queryKey: ["player", id],
    queryFn: () => api.players.get(id as number),
    enabled: id != null,
    ...shared,
  });

export const useLeaderboard = (metric: string, limit = 10, season?: number) =>
  useQuery({
    queryKey: ["leaderboard", metric, limit, season ?? null],
    queryFn: () => api.players.leaderboard(metric, limit, season),
    ...shared,
  });

export const useTeams = (activeOnly = false) =>
  useQuery({ queryKey: ["teams", activeOnly], queryFn: () => api.teams.list(activeOnly), ...shared });

export const useTeam = (id: number | null) =>
  useQuery({
    queryKey: ["team", id],
    queryFn: () => api.teams.get(id as number),
    enabled: id != null,
    ...shared,
  });

export const useHeadToHead = (id: number | null) =>
  useQuery({
    queryKey: ["team", id, "h2h"],
    queryFn: () => api.teams.headToHead(id as number),
    enabled: id != null,
    ...shared,
  });

export const useVenues = (params: { limit?: number; offset?: number; search?: string }) =>
  useQuery({ queryKey: ["venues", params], queryFn: () => api.venues.list(params), ...shared });

export const useVenue = (id: number | null) =>
  useQuery({
    queryKey: ["venue", id],
    queryFn: () => api.venues.get(id as number),
    enabled: id != null,
    ...shared,
  });

export const useSeasons = () =>
  useQuery({ queryKey: ["seasons"], queryFn: api.seasons.list, ...shared });

export const useSeason = (year: number | null) =>
  useQuery({
    queryKey: ["season", year],
    queryFn: () => api.seasons.get(year as number),
    enabled: year != null,
    ...shared,
  });

export const useMatches = (params: MatchListParams) =>
  useQuery({ queryKey: ["matches", params], queryFn: () => api.matches.list(params), ...shared });

export const useMatch = (id: number | null) =>
  useQuery({
    queryKey: ["match", id],
    queryFn: () => api.matches.get(id as number),
    enabled: id != null,
    ...shared,
  });

export const useMomentum = (matchId: number | null) =>
  useQuery({
    queryKey: ["momentum", matchId],
    queryFn: () => api.analytics.momentum(matchId as number),
    enabled: matchId != null,
    ...shared,
  });

export const useComparison = (a: number | null, b: number | null) =>
  useQuery({
    queryKey: ["compare", a, b],
    queryFn: () => api.analytics.compare(a as number, b as number),
    enabled: a != null && b != null && a !== b,
    ...shared,
  });
