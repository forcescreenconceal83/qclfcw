// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { ArenaAgentPage } from "@/pages/arena/agent-detail";
import { ArenaOverviewPage } from "@/pages/arena/overview";
import { CUTOFF_KIND_LABEL, progressShare } from "@/lib/arena";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import { ARENA_AGENT } from "@/test/arena-fixtures";
import { ARENA_PAPER, ARENA_PAPER_DETAIL, ARENA_PAPER_EMPTY } from "@/test/arena-paper-fixtures";

const OVERVIEW = {
  stages: { historical: 900, paper: 2, live: 0 },
  last_generation: null,
  witnesses: [],
  data: { status: "vide", pairs: 0 },
  live_locked: true,
};

function renderAgent(id: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/arena/agents/:id" element={<ArenaAgentPage />} />
    </Routes>,
    { route: `/arena/agents/${id}` },
  );
}

describe("etage 2 de l'arene", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("vue d'ensemble : effectif, progression vers l'eligibilite et pret pour le reel bloque", async () => {
    mockApi({ "/arena/overview": OVERVIEW, "/arena/paper": ARENA_PAPER });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    const section = await screen.findByRole("region", { name: "Étage 2 : Fake Engine de l'arène" });
    expect(await within(section).findByText(/2 agents en papier/)).toBeInTheDocument();
    expect(within(section).getByText("1 prêt pour le réel")).toBeInTheDocument();
    expect(within(section).getByRole("note")).toHaveTextContent(
      /interrupteur Live AI Arena \(Configuration\) est éteint/,
    );
    expect(within(section).getByText(/Décision chaque lundi/)).toHaveTextContent(
      "09/11/2026 03:00 UTC",
    );

    const list = within(section).getByRole("list", { name: "Agents de l'étage 2" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(
      within(items[0]).getByRole("link", { name: /Agent 101 : RSI rebond BTC/ }),
    ).toHaveAttribute("href", "/arena/agents/101");
    expect(items[0]).toHaveTextContent("prêt pour le réel, interrupteur éteint");
    const days = within(items[1]).getByRole("progressbar", { name: "Jours" });
    expect(days).toHaveAttribute("aria-valuetext", "2,5 / 5,0");
    expect(within(items[1]).getByRole("progressbar", { name: "Trades" })).toHaveAttribute(
      "aria-valuetext",
      "37 / 100",
    );
    expect(items[1]).toHaveTextContent("Dégradation non tenue");
    expect(items[0]).toHaveTextContent("Dégradation réussie (140 %)");
  });

  it("vue d'ensemble : etage 2 vide explique", async () => {
    mockApi({ "/arena/overview": OVERVIEW, "/arena/paper": ARENA_PAPER_EMPTY });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    expect(await screen.findByText(/Aucun agent à l'étage 2 pour l'instant/)).toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("fiche agent : section papier avec courbe, criteres, ordres et statut bloque", async () => {
    mockApi({
      "/arena/agents/101": { ...ARENA_AGENT, status: "ready_for_live" },
      "/arena/paper/101": ARENA_PAPER_DETAIL,
    });
    renderAgent("101");
    const section = await screen.findByRole("region", { name: "Étage 2 (papier)" });
    expect(within(section).getAllByText("prêt pour le réel, interrupteur éteint").length).toBe(1);
    expect(within(section).getByRole("note")).toHaveTextContent("aucun ordre réel n'est envoyé");
    expect(screen.getByLabelText("Statut de l'agent")).toHaveTextContent("interrupteur éteint");
    expect(
      within(section).getByRole("img", { name: "Courbe d'équité papier" }),
    ).toBeInTheDocument();

    const criteria = within(section).getByRole("list", { name: "Critères de l'étage 3" });
    expect(within(criteria).getAllByRole("listitem")).toHaveLength(6);
    expect(criteria).toHaveTextContent("Test de dégradation : rempli");
    expect(criteria).toHaveTextContent("140 % gardé (minimum 50 %)");

    const orders = within(section).getByRole("table", { name: "Ordres papier récents" });
    const rows = within(orders).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[1]).toHaveTextContent("prise de profit");
    expect(rows[1]).toHaveTextContent("limite post-only");
    expect(rows[2]).toHaveTextContent("annulé");
    expect(rows[2]).toHaveTextContent("expiré sans être traversé");
    const fills = within(section).getByRole("table", { name: "Exécutions papier récentes" });
    expect(fills).toHaveTextContent("maker 0 %");
  });

  it("fiche agent : pas de section papier pour un agent jamais monte a l'etage 2", async () => {
    mockApi({ "/arena/agents/101": { ...ARENA_AGENT, stage: 1 } });
    renderAgent("101");
    expect(await screen.findByRole("heading", { name: "RSI rebond BTC" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Étage 2 (papier)" })).not.toBeInTheDocument();
  });

  it("fiche agent : etage 2 sans livre encore ouvert", async () => {
    mockApi({ "/arena/agents/101": { ...ARENA_AGENT, stage: 2 } });
    renderAgent("101");
    expect(await screen.findByText(/Livre papier pas encore ouvert/)).toBeInTheDocument();
  });

  it("libelles : walk-forward et progression bornee", () => {
    expect(CUTOFF_KIND_LABEL.walk_forward).toBe(
      "entraîné en walk-forward : fin du dernier entraînement",
    );
    expect(progressShare(150, 100)).toBe(1);
    expect(progressShare(25, 100)).toBe(0.25);
    expect(progressShare(null, 100)).toBe(0);
  });
});
