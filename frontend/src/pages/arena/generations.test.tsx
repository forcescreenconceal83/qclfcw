// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { ArenaGenerationsPage } from "@/pages/arena/generations";
import { ArenaGenerationDetailPage } from "@/pages/arena/generation-detail";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import { ARENA_GEN_DETAIL, ARENA_GEN_SUMMARY } from "@/test/arena-fixtures";

function renderDetail(id: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/arena/generations/:id" element={<ArenaGenerationDetailPage />} />
    </Routes>,
    { route: `/arena/generations/${id}` },
  );
}

describe("ArenaGenerationsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("liste les generations avec la repartition des verdicts", async () => {
    mockApi({
      "/arena/generations": { total: 1, limit: 30, offset: 0, items: [ARENA_GEN_SUMMARY] },
    });
    renderWithProviders(<ArenaGenerationsPage />, { route: "/arena/generations" });
    const table = await screen.findByRole("table", { name: "Générations" });
    const row = within(table).getAllByRole("row")[1];
    expect(within(row).getByRole("link", { name: "Génération 3" })).toHaveAttribute(
      "href",
      "/arena/generations/3",
    );
    expect(row).toHaveTextContent("02/11/2026");
    expect(row).toHaveTextContent("terminée");
    expect(row).toHaveTextContent("1000");
    expect(row).toHaveTextContent("(5 à l'étage 2)");
    expect(row).toHaveTextContent("50 min 05");
    expect(
      within(row).getByRole("img", { name: "Verdicts : 12 promus, 48 en mutation, 940 tués" }),
    ).toBeInTheDocument();
  });

  it("indique l'absence de generation", async () => {
    mockApi({ "/arena/generations": { total: 0, limit: 30, offset: 0, items: [] } });
    renderWithProviders(<ArenaGenerationsPage />, { route: "/arena/generations" });
    expect(await screen.findByText("Pas encore de génération")).toBeInTheDocument();
    expect(screen.getByText(/numpy ou vectorbt/)).toBeInTheDocument();
  });

  it("affiche l'erreur quand l'API echoue", async () => {
    mockApi({});
    renderWithProviders(<ArenaGenerationsPage />, { route: "/arena/generations" });
    expect(await screen.findByText(/Erreur : not found/)).toBeInTheDocument();
  });
});

describe("ArenaGenerationDetailPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche composition, motifs, temoins, meilleur agent, PBO et fenetres", async () => {
    mockApi({ "/arena/generations/3": ARENA_GEN_DETAIL });
    renderDetail("3");
    const kpis = await screen.findByRole("region", { name: "Chiffres de la génération" });
    expect(kpis).toHaveTextContent("PBO18 %");
    expect(kpis).toHaveTextContent("dont 800 à la passe rapide");

    expect(screen.getByText("Mutations")).toBeInTheDocument();
    expect(screen.getByText(/survivants de la génération précédente/)).toBeInTheDocument();

    const reasons = screen.getByRole("list", { name: "Motifs d'élimination" });
    expect(within(reasons).getAllByRole("listitem")[0]).toHaveTextContent(
      "écarté par la passe rapide800",
    );

    const witnesses = screen.getByRole("table", { name: "Témoins de la génération" });
    expect(witnesses).toHaveTextContent("Acheter et garder du BTC");
    expect(witnesses).toHaveTextContent("5.20 %");
    expect(witnesses).toHaveTextContent("-1.30 %");

    expect(screen.getByRole("link", { name: "Agent 101" })).toHaveAttribute(
      "href",
      "/arena/agents/101",
    );
    expect(screen.getByRole("link", { name: /Génération précédente \(2\)/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Classement de cette génération" })).toHaveAttribute(
      "href",
      "/arena/classement?generation=3",
    );
    expect(screen.getAllByRole("img", { name: /^Test du/ })).toHaveLength(2);
    expect(screen.getByRole("img", { name: /^Coffre-fort du/ })).toBeInTheDocument();
    expect(screen.getByText(/BTC\/USDT, ETH\/USDT/)).toBeInTheDocument();
  });

  it("indique une generation introuvable", async () => {
    mockApi({});
    renderDetail("99");
    expect(await screen.findByText("Génération introuvable")).toBeInTheDocument();
  });
});
