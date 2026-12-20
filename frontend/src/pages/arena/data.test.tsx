// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { screen, waitFor, within } from "@testing-library/react";
import { ArenaDataPage } from "@/pages/arena/data";
import { ARENA_MODELS } from "@/test/arena-fixtures";
import { mockApi, renderWithProviders } from "@/test/mock-api";

const COVERAGE = {
  generated_at: "2026-11-02T10:00:00Z",
  status: "en retard",
  expected_pairs: 3,
  stale_after_s: 1800,
  pairs: [
    {
      pair: "BTC/USDT",
      first_ts: "2025-11-01T00:00:00Z",
      last_ts: "2026-11-02T09:58:00Z",
      rows: 524_000,
      expected_rows: 525_600,
      missing_minutes: 1600,
      n_gaps: 3,
      largest_gaps: [{ start: "2026-03-01T00:00:00Z", end: "2026-03-01T20:00:00Z", minutes: 1200 }],
      lag_s: 60,
      fresh: true,
    },
    {
      pair: "ETH/USDT",
      first_ts: "2025-11-01T00:00:00Z",
      last_ts: "2026-11-02T07:00:00Z",
      rows: 525_000,
      expected_rows: 525_600,
      missing_minutes: 600,
      n_gaps: 1,
      largest_gaps: [],
      lag_s: 10_800,
      fresh: false,
    },
    {
      pair: "SOL/USDT",
      first_ts: null,
      last_ts: null,
      rows: 0,
      expected_rows: 0,
      missing_minutes: 0,
      n_gaps: 0,
      largest_gaps: [],
      lag_s: null,
      fresh: false,
    },
  ],
};

describe("ArenaDataPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le resume et le tableau par paire", async () => {
    mockApi({ "/arena/data/coverage": COVERAGE, "/arena/models": ARENA_MODELS });
    renderWithProviders(<ArenaDataPage />, { route: "/arena/donnees" });
    const table = await screen.findByRole("table", { name: "Couverture par paire" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(4);

    const btc = within(table).getByRole("row", { name: /BTC\/USDT/ });
    expect(btc).toHaveTextContent(/524\s000/);
    expect(btc).toHaveTextContent(/1\s600/);
    expect(btc).toHaveTextContent("1 min");
    expect(within(btc).getByText("à jour")).toBeInTheDocument();

    const eth = within(table).getByRole("row", { name: /ETH\/USDT/ });
    expect(eth).toHaveTextContent("3 h 00");
    expect(within(eth).getByText("en retard")).toBeInTheDocument();

    const sol = within(table).getByRole("row", { name: /SOL\/USDT/ });
    expect(within(sol).getByText("vide")).toBeInTheDocument();

    const summary = screen.getByRole("region", { name: "Résumé des données" });
    expect(summary).toHaveTextContent("2 / 3");
    expect(within(summary).getByText("en retard")).toBeInTheDocument();
  });

  it("resume les previsions et le sentiment par modele", async () => {
    mockApi({ "/arena/data/coverage": COVERAGE, "/arena/models": ARENA_MODELS });
    renderWithProviders(<ArenaDataPage />, { route: "/arena/donnees" });
    const section = screen.getByRole("region", { name: "Prévisions et sentiment" });
    const table = await within(section).findByRole("table", { name: "Prévisions par modèle" });
    expect(within(table).getAllByRole("row")).toHaveLength(5);

    const kronos = within(table).getByRole("row", { name: /Kronos-mini/ });
    expect(kronos).toHaveTextContent(/103\s599/);
    expect(kronos).toHaveTextContent("3 paires");
    expect(kronos).toHaveTextContent("07/11/2025 au 02/11/2026");
    const bert = within(table).getByRole("row", { name: /cryptobert/ });
    expect(bert).toHaveTextContent("sentiment");
    expect(bert).toHaveTextContent("21 actifs");

    // 103 599 + 700 213 + 0 previsions ; 8 227 points de sentiment ; 3 modeles sur 4 avec poids
    expect(section).toHaveTextContent(/803\s812/);
    expect(section).toHaveTextContent(/8\s227/);
    expect(section).toHaveTextContent("3 / 4");
    expect(within(section).getByRole("link", { name: /page Modèles/ })).toHaveAttribute(
      "href",
      "/arena/modeles",
    );
  });

  it("explique le resume vide quand aucun modele n'est disponible", async () => {
    mockApi({ "/arena/data/coverage": COVERAGE, "/arena/models": [] });
    renderWithProviders(<ArenaDataPage />, { route: "/arena/donnees" });
    expect(await screen.findByText("Aucun modèle disponible")).toBeInTheDocument();
    expect(screen.getByText(/scripts\/arena_models_pull\.py/)).toBeInTheDocument();
  });

  it("explique le statut indisponible (numpy absent)", async () => {
    mockApi({
      "/arena/data/coverage": {
        generated_at: "2026-11-02T10:00:00Z",
        status: "indisponible",
        expected_pairs: 20,
        stale_after_s: 0,
        pairs: [],
      },
    });
    renderWithProviders(<ArenaDataPage />, { route: "/arena/donnees" });
    expect(await screen.findByText("Données minute indisponibles")).toBeInTheDocument();
    expect(screen.getByText(/n'a pas encore numpy/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("affiche l'etat vide", async () => {
    mockApi({
      "/arena/data/coverage": {
        ...COVERAGE,
        status: "vide",
        pairs: [COVERAGE.pairs[2]],
      },
    });
    renderWithProviders(<ArenaDataPage />, { route: "/arena/donnees" });
    expect(await screen.findByText("Pas encore de bougies minute")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("affiche l'erreur quand l'API echoue", async () => {
    mockApi({});
    renderWithProviders(<ArenaDataPage />, { route: "/arena/donnees" });
    // couverture et zoo en erreur
    await waitFor(() => expect(screen.getAllByText(/Erreur : not found/)).toHaveLength(2));
  });
});
