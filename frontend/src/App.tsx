/**
 * Route table. Each module is a list route and, where it applies, a detail
 * route. The shell wraps them all so navigation, search and theme persist
 * across page changes.
 */

import { Routes, Route } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { DashboardPage } from "@/pages/DashboardPage";
import { PlayersPage, PlayerDetailPage } from "@/pages/PlayersPage";
import { TeamsPage, TeamDetailPage } from "@/pages/TeamsPage";
import { MatchesPage, MatchDetailPage } from "@/pages/MatchesPage";
import {
  VenuesPage,
  VenueDetailPage,
  SeasonsPage,
  SeasonDetailPage,
  ComparePage,
} from "@/pages/ExplorerPages";
import { NotFoundPage } from "@/pages/NotFoundPage";

export default function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/players" element={<PlayersPage />} />
        <Route path="/players/:playerId" element={<PlayerDetailPage />} />
        <Route path="/teams" element={<TeamsPage />} />
        <Route path="/teams/:teamId" element={<TeamDetailPage />} />
        <Route path="/venues" element={<VenuesPage />} />
        <Route path="/venues/:venueId" element={<VenueDetailPage />} />
        <Route path="/seasons" element={<SeasonsPage />} />
        <Route path="/seasons/:seasonYear" element={<SeasonDetailPage />} />
        <Route path="/matches" element={<MatchesPage />} />
        <Route path="/matches/:matchId" element={<MatchDetailPage />} />
        <Route path="/compare" element={<ComparePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </AppShell>
  );
}
