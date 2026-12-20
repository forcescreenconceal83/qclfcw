// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { ArenaAgentPage } from "@/pages/arena/agent-detail";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import { ARENA_AGENT } from "@/test/arena-fixtures";

function renderAgent(id: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/arena/agents/:id" element={<ArenaAgentPage />} />
    </Routes>,
    { route: `/arena/agents/${id}` },
  );
}

describe("ArenaAgentPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche resume, badges, metriques, courbe, historiques, genome et parents", async () => {
    mockApi({ "/arena/agents/101": ARENA_AGENT });
    renderAgent("101");
    expect(await screen.findByRole("heading", { name: "RSI rebond BTC" })).toBeInTheDocument();
    expect(screen.getByText(/Achète BTC quand RSI 14 < 30/)).toBeInTheDocument();

    const badges = screen.getByLabelText("Statut de l'agent");
    expect(badges).toHaveTextContent("promu");
    expect(badges).toHaveTextContent("Étage 2 : Fake Engine");
    expect(badges).toHaveTextContent("mutation");
    expect(badges).toHaveTextContent("vivant");

    const metrics = screen.getByRole("region", { name: "Métriques clés" });
    expect(metrics).toHaveTextContent("Score0,812");
    expect(metrics).toHaveTextContent("9.10 %");
    expect(metrics).toHaveTextContent("Fenêtres gagnantes3 / 4");
    expect(metrics).toHaveTextContent("Coffre-fortréussi");
    expect(metrics).toHaveTextContent("Sharpe déflaté93 %");

    expect(screen.getByRole("img", { name: "Courbe d'équité" })).toBeInTheDocument();

    const results = screen.getByRole("table", { name: "Résultats par génération" });
    const rows = within(results).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[2]).toHaveTextContent("en mutation");
    expect(rows[2]).toHaveTextContent("raté de peu");

    const stages = screen.getByRole("list", { name: "Historique d'étages" });
    expect(stages).toHaveTextContent("Entrée : Étage 1 : historique");
    expect(stages).toHaveTextContent("Étage 1 : historique vers Étage 2 : Fake Engine");
    expect(stages).toHaveTextContent("promu par le juge");

    const parents = screen.getByRole("list", { name: "Parents" });
    expect(within(parents).getByRole("link", { name: "Agent 55" })).toHaveAttribute(
      "href",
      "/arena/agents/55",
    );
    expect(within(parents).getByRole("link", { name: "Agent 77" })).toBeInTheDocument();

    expect(screen.getByText("Génome (JSON)")).toBeInTheDocument();
    expect(screen.getByText(/"brick": "rsi"/)).toBeInTheDocument();
  });

  it("indique un agent introuvable", async () => {
    mockApi({});
    renderAgent("999");
    expect(await screen.findByText("Agent introuvable")).toBeInTheDocument();
  });
});
