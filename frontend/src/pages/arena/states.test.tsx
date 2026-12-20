// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Etats communs des pages de l'arene (lot 10.11) : chargement, erreur serveur et etats vides.
// Les cas nominaux restent dans le fichier de test de chaque page.
import type { ReactElement } from "react";
import { screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { ArenaAgentPage } from "@/pages/arena/agent-detail";
import { ArenaAiEnginePage } from "@/pages/arena/ai-engine";
import { ArenaDataPage } from "@/pages/arena/data";
import { ArenaGenerationDetailPage } from "@/pages/arena/generation-detail";
import { ArenaGenerationsPage } from "@/pages/arena/generations";
import { ArenaModelsPage } from "@/pages/arena/models";
import { ArenaOverviewPage } from "@/pages/arena/overview";
import { ArenaRankingPage } from "@/pages/arena/ranking";
import { ArenaSettingsPage } from "@/pages/arena/settings";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import { ARENA_AGENT, ARENA_GEN_DETAIL, ARENA_RANKING } from "@/test/arena-fixtures";

interface PageCase {
  name: string;
  route: string;
  element: ReactElement;
  loading: RegExp;
}

const PAGES: PageCase[] = [
  {
    name: "Vue d'ensemble",
    route: "/arena",
    element: <ArenaOverviewPage />,
    loading: /Chargement de l'arène/,
  },
  {
    name: "Classement",
    route: "/arena/classement",
    element: <ArenaRankingPage />,
    loading: /Chargement du classement/,
  },
  {
    name: "Générations",
    route: "/arena/generations",
    element: <ArenaGenerationsPage />,
    loading: /Chargement des générations/,
  },
  {
    name: "Détail d'une génération",
    route: "/arena/generations/7",
    element: (
      <Routes>
        <Route path="/arena/generations/:id" element={<ArenaGenerationDetailPage />} />
      </Routes>
    ),
    loading: /Chargement de la génération/,
  },
  {
    name: "Fiche agent",
    route: "/arena/agents/101",
    element: (
      <Routes>
        <Route path="/arena/agents/:id" element={<ArenaAgentPage />} />
      </Routes>
    ),
    loading: /Chargement de l'agent/,
  },
  {
    name: "Modèles",
    route: "/arena/modeles",
    element: <ArenaModelsPage />,
    loading: /Chargement des modèles/,
  },
  {
    name: "Données",
    route: "/arena/donnees",
    element: <ArenaDataPage />,
    loading: /Chargement/,
  },
  {
    name: "AI-Engine",
    route: "/arena/ai-engine",
    element: <ArenaAiEnginePage />,
    loading: /Chargement de l'AI-Engine/,
  },
  {
    name: "Réglages",
    route: "/arena/reglages",
    element: <ArenaSettingsPage />,
    loading: /Chargement des réglages/,
  },
];

/** fetch qui ne repond jamais : la page reste en chargement. */
function mockPending() {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise<Response>(() => {})),
  );
}

/** fetch qui repond 500 a toutes les routes. */
function mockServerError() {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        ({
          ok: false,
          status: 500,
          json: async () => ({ detail: "panne du backend" }),
          text: async () => JSON.stringify({ detail: "panne du backend" }),
        }) as unknown as Response,
    ),
  );
}

describe("pages de l'arene : etats communs", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each(PAGES)("$name : affiche le chargement", ({ route, element, loading }) => {
    mockPending();
    renderWithProviders(element, { route });
    const statuses = screen.getAllByRole("status");
    expect(statuses.length).toBeGreaterThan(0);
    expect(statuses.some((s) => loading.test(s.textContent ?? ""))).toBe(true);
    expect(screen.queryByText(/Erreur :/)).not.toBeInTheDocument();
  });

  it.each(PAGES)("$name : affiche l'erreur du serveur", async ({ route, element }) => {
    mockServerError();
    renderWithProviders(element, { route });
    const errors = await screen.findAllByText("Erreur : panne du backend");
    expect(errors.length).toBeGreaterThan(0);
    expect(screen.queryByText(/introuvable/)).not.toBeInTheDocument();
  });

  it("fiche agent : sections vides sans resultat, sans etage ni parent", async () => {
    mockApi({
      "/arena/agents/101": { ...ARENA_AGENT, results: [], stages: [], parents: [] },
    });
    renderWithProviders(PAGES[4].element, { route: "/arena/agents/101" });
    expect(await screen.findByText("Aucun résultat pour cet agent.")).toBeInTheDocument();
    expect(screen.getByText("Aucun changement d'étage.")).toBeInTheDocument();
    expect(screen.getByText("Parents").nextElementSibling).toHaveTextContent(/^aucun$/);
  });

  it("detail d'une generation : composition et motifs vides", async () => {
    mockApi({
      "/arena/generations/7": { ...ARENA_GEN_DETAIL, id: 7, composition: {}, top_reasons: [] },
    });
    renderWithProviders(PAGES[3].element, { route: "/arena/generations/7" });
    expect(await screen.findByText("Composition non renseignée.")).toBeInTheDocument();
    expect(screen.getByText("Aucun motif enregistré.")).toBeInTheDocument();
  });

  it("detail d'une generation : numero invalide sans appel a l'API", () => {
    const fetchMock = mockApi({});
    renderWithProviders(
      <Routes>
        <Route path="/arena/generations/:id" element={<ArenaGenerationDetailPage />} />
      </Routes>,
      { route: "/arena/generations/abc" },
    );
    expect(screen.getByText("Génération introuvable")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("classement : generation sans agent pour ces filtres", async () => {
    mockApi({ "/arena/ranking": { ...ARENA_RANKING, total: 0, items: [] } });
    renderWithProviders(<ArenaRankingPage />, { route: "/arena/classement" });
    expect(await screen.findByText("Aucun agent ne correspond à ces filtres.")).toBeInTheDocument();
    expect(screen.queryByText("Pas encore de classement")).not.toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Classement des agents" })).not.toBeInTheDocument();
  });

  it("vue d'ensemble : temoins absents expliques", async () => {
    mockApi({
      "/arena/overview": {
        stages: { historical: 0, paper: 0, live: 0 },
        last_generation: null,
        witnesses: [],
        data: { status: "vide", pairs: 0 },
        live_locked: true,
      },
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    expect(await screen.findByText(/sont mesurés à chaque génération/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Témoins" })).not.toBeInTheDocument();
  });

  it("generations : une erreur ne masque pas le titre ni la description", async () => {
    mockServerError();
    renderWithProviders(<ArenaGenerationsPage />, { route: "/arena/generations" });
    await screen.findByText("Erreur : panne du backend");
    const heading = screen.getByRole("heading", { level: 2, name: "Générations" });
    expect(within(heading.parentElement as HTMLElement).getByRole("button")).toHaveAccessibleName(
      "À quoi sert cette page",
    );
  });
});
