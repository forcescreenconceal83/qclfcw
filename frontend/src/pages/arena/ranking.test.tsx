// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ArenaRankingPage } from "@/pages/arena/ranking";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import { ARENA_GEN_SUMMARY, ARENA_RANKING } from "@/test/arena-fixtures";

function rankingCalls(fetchMock: ReturnType<typeof mockApi>): URL[] {
  return fetchMock.mock.calls
    .map(([input]) => new URL(String(input), "http://localhost"))
    .filter((u) => u.pathname === "/api/arena/ranking");
}

describe("ArenaRankingPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le tableau avec verdicts en francais, scores et liens vers les fiches", async () => {
    mockApi({
      "/arena/ranking": ARENA_RANKING,
      "/arena/generations": { total: 1, limit: 200, offset: 0, items: [ARENA_GEN_SUMMARY] },
    });
    renderWithProviders(<ArenaRankingPage />, { route: "/arena/classement" });
    const table = await screen.findByRole("table", { name: "Classement des agents" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[1]).toHaveTextContent("RSI rebond BTC");
    expect(rows[1]).toHaveTextContent("BTC/USDT");
    expect(rows[1]).toHaveTextContent("promu");
    expect(rows[1]).toHaveTextContent("0,812");
    expect(rows[1]).toHaveTextContent("9.10 %");
    expect(rows[1]).toHaveTextContent("Étage 2 : Fake Engine");
    expect(within(rows[1]).getByRole("link", { name: "RSI rebond BTC" })).toHaveAttribute(
      "href",
      "/arena/agents/101",
    );
    expect(rows[2]).toHaveTextContent("tué");
    expect(rows[2]).toHaveTextContent("écarté par la passe rapide");
    expect(screen.getByText(/Génération 3 : 2 agents/)).toBeInTheDocument();
  });

  it("transmet les filtres etage, verdict et generation a l'API", async () => {
    const fetchMock = mockApi({
      "/arena/ranking": ARENA_RANKING,
      "/arena/generations": { total: 1, limit: 200, offset: 0, items: [ARENA_GEN_SUMMARY] },
    });
    renderWithProviders(<ArenaRankingPage />, { route: "/arena/classement" });
    await screen.findByRole("table", { name: "Classement des agents" });
    await screen.findByRole("option", { name: /Génération 3 \(02\/11\/2026\)/ });

    fireEvent.change(screen.getByLabelText("Verdict"), { target: { value: "promote" } });
    fireEvent.change(screen.getByLabelText("Étage"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Génération"), { target: { value: "3" } });

    await waitFor(() => {
      const last = rankingCalls(fetchMock).at(-1);
      expect(last?.searchParams.get("verdict")).toBe("promote");
      expect(last?.searchParams.get("stage")).toBe("2");
      expect(last?.searchParams.get("generation")).toBe("3");
      expect(last?.searchParams.get("offset")).toBe("0");
    });
  });

  it("pagine par 50", async () => {
    const fetchMock = mockApi({
      "/arena/ranking": { ...ARENA_RANKING, total: 120 },
      "/arena/generations": { total: 0, limit: 200, offset: 0, items: [] },
    });
    renderWithProviders(<ArenaRankingPage />, { route: "/arena/classement" });
    expect(await screen.findByText("Page 1 sur 3")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
    expect(await screen.findByText("Page 2 sur 3")).toBeInTheDocument();
    await waitFor(() =>
      expect(rankingCalls(fetchMock).at(-1)?.searchParams.get("offset")).toBe("50"),
    );
  });

  it("indique l'absence de generation", async () => {
    mockApi({
      "/arena/ranking": { generation_id: null, total: 0, items: [] },
      "/arena/generations": { total: 0, limit: 200, offset: 0, items: [] },
    });
    renderWithProviders(<ArenaRankingPage />, { route: "/arena/classement" });
    expect(await screen.findByText("Pas encore de classement")).toBeInTheDocument();
    expect(screen.getByText(/numpy ou vectorbt/)).toBeInTheDocument();
  });

  it("affiche l'erreur quand l'API echoue", async () => {
    mockApi({});
    renderWithProviders(<ArenaRankingPage />, { route: "/arena/classement" });
    expect(await screen.findByText(/Erreur : not found/)).toBeInTheDocument();
  });
});
