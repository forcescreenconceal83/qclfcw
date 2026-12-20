// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/app-shell";
import { BackendStatus } from "@/components/backend-status";
import { DashboardPage } from "@/pages/dashboard";
import { PositionsPage } from "@/pages/positions";
import { PositionDetailPage } from "@/pages/position-detail";
import { CandidatesPage } from "@/pages/candidates";
import { JournalPage } from "@/pages/journal";
import { BacktestsPage } from "@/pages/backtests";
import { PostmortemsPage } from "@/pages/postmortems";
import { PlaceholderPage } from "@/pages/placeholder";
import { SettingsPage } from "@/pages/settings";
import { RevolutXPage } from "@/pages/revolutx";
import { GuidePage } from "@/pages/guide";
import { NewsPage } from "@/pages/news";
import { AutobotPage } from "@/pages/autobot";
import { ArenaOverviewPage } from "@/pages/arena/overview";
import { ArenaRankingPage } from "@/pages/arena/ranking";
import { ArenaGenerationsPage } from "@/pages/arena/generations";
import { ArenaGenerationDetailPage } from "@/pages/arena/generation-detail";
import { ArenaModelsPage } from "@/pages/arena/models";
import { ArenaAiEnginePage } from "@/pages/arena/ai-engine";
import { ArenaDataPage } from "@/pages/arena/data";
import { ArenaSettingsPage } from "@/pages/arena/settings";
import { ArenaAgentPage } from "@/pages/arena/agent-detail";

export { BackendStatus };

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/revolut-x" replace />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="news" element={<NewsPage />} />
        <Route path="autobot" element={<AutobotPage />} />
        <Route path="positions" element={<PositionsPage />} />
        <Route path="positions/:id" element={<PositionDetailPage />} />
        <Route path="candidats" element={<CandidatesPage />} />
        <Route path="journal" element={<JournalPage />} />
        <Route path="backtests" element={<BacktestsPage />} />
        <Route path="post-mortem" element={<PostmortemsPage />} />
        <Route path="revolut-x" element={<RevolutXPage />} />
        <Route path="configuration" element={<SettingsPage />} />
        <Route path="guide" element={<GuidePage />} />
        <Route path="guide/:slug" element={<GuidePage />} />
        {/* AI Arena : routes propres a l'application. */}
        <Route path="arena">
          <Route index element={<ArenaOverviewPage />} />
          <Route path="classement" element={<ArenaRankingPage />} />
          <Route path="generations" element={<ArenaGenerationsPage />} />
          <Route path="generations/:id" element={<ArenaGenerationDetailPage />} />
          <Route path="modeles" element={<ArenaModelsPage />} />
          <Route path="ai-engine" element={<ArenaAiEnginePage />} />
          <Route path="donnees" element={<ArenaDataPage />} />
          <Route path="reglages" element={<ArenaSettingsPage />} />
          <Route path="agents/:id" element={<ArenaAgentPage />} />
        </Route>
        {/* Anciens chemins conserves en redirection. */}
        <Route path="candidates" element={<Navigate to="/candidats" replace />} />
        <Route path="postmortems" element={<Navigate to="/post-mortem" replace />} />
        <Route path="*" element={<PlaceholderPage title="Page introuvable" notFound />} />
      </Route>
    </Routes>
  );
}
