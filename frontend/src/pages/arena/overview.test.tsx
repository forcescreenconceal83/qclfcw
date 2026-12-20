// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import { ArenaOverviewPage } from "@/pages/arena/overview";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import { ARENA_GEN_DETAIL } from "@/test/arena-fixtures";

const OVERVIEW_EMPTY = {
  stages: { historical: 0, paper: 0, live: 0 },
  last_generation: null,
  witnesses: [],
  data: { status: "vide", pairs: 0 },
  live_locked: true,
};

/** fetch simule avec un statut HTTP choisi pour le POST de lancement. */
function mockWithRun(run: { status: number; body: unknown }, overview: object = OVERVIEW_EMPTY) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw =
      typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const path = new URL(raw, "http://localhost").pathname.replace(/^\/api/, "");
    if (init?.method === "POST" && path === "/arena/generations/run") {
      return {
        ok: run.status < 300,
        status: run.status,
        json: async () => run.body,
        text: async () => JSON.stringify(run.body),
      } as unknown as Response;
    }
    const found = path === "/arena/overview";
    return {
      ok: found,
      status: found ? 200 : 404,
      json: async () => overview,
      text: async () => (found ? JSON.stringify(overview) : "not found"),
    } as unknown as Response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("ArenaOverviewPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche les trois etages, l'etage reel bloque et l'etat vide", async () => {
    mockApi({
      "/arena/overview": { ...OVERVIEW_EMPTY, stages: { historical: 1000, paper: 3, live: 0 } },
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    const stages = await screen.findByRole("list", { name: "Étages de l'arène" });
    const historical = within(stages).getByRole("group", { name: /Étage 1 : Historique/ });
    expect(historical).toHaveTextContent("1 000");
    const paper = within(stages).getByRole("group", { name: /Étage 2 : Fake Engine de l'arène/ });
    expect(paper).toHaveTextContent("3");
    const live = within(stages).getByRole("group", { name: /Étage 3 : Réel/ });
    expect(live).toHaveTextContent("interrupteur éteint");
    expect(screen.getByText("Pas encore de génération")).toBeInTheDocument();
    expect(screen.getByText(/numpy ou vectorbt/)).toBeInTheDocument();
  });

  it("affiche la carte de la derniere generation et les temoins", async () => {
    mockApi({
      "/arena/overview": {
        stages: { historical: 950, paper: 5, live: 0 },
        last_generation: {
          id: 3,
          status: "done",
          started_at: "2026-11-02T02:15:00Z",
          finished_at: "2026-11-02T03:05:00Z",
          population: 1000,
          survivors: 60,
        },
        witnesses: [
          { key: "cash", label: "Ne rien faire", return_net: 0 },
          { key: "btc_hold", label: "BTC conservé", return_net: 0.031 },
        ],
      },
      "/arena/generations/3": ARENA_GEN_DETAIL,
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    const section = await screen.findByRole("region", { name: "Dernière génération" });
    expect(within(section).getByText("Génération 3")).toBeInTheDocument();
    expect(within(section).getByText("terminée")).toBeInTheDocument();
    // 140 tues a la passe fine + 800 a la passe rapide
    expect(await within(section).findByText("940")).toBeInTheDocument();
    expect(within(section).getByText("12")).toBeInTheDocument();
    expect(within(section).getByText("48")).toBeInTheDocument();
    expect(within(section).getByText("50 min 05")).toBeInTheDocument();
    expect(within(section).getByText("0,812")).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: "Voir le détail" })).toHaveAttribute(
      "href",
      "/arena/generations/3",
    );
    const witnesses = screen.getByRole("list", { name: "Témoins" });
    expect(witnesses).toHaveTextContent("Ne rien faire");
    expect(witnesses).toHaveTextContent("BTC conservé");
    expect(witnesses).toHaveTextContent("3.10 %");
  });

  it("tient sur une reponse partielle", async () => {
    mockApi({ "/arena/overview": {} });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    const stages = await screen.findByRole("list", { name: "Étages de l'arène" });
    expect(within(stages).getByRole("group", { name: /Étage 3 : Réel/ })).toHaveTextContent(
      "interrupteur éteint",
    );
    expect(screen.getByText("Pas encore de génération")).toBeInTheDocument();
  });

  it("affiche l'erreur quand l'API echoue", async () => {
    mockApi({});
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    expect(await screen.findByText(/Erreur : not found/)).toBeInTheDocument();
  });

  it("lance la generation du jour (202)", async () => {
    const fetchMock = mockWithRun({ status: 202, body: { started: true, run_date: "2026-11-02" } });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    fireEvent.click(await screen.findByRole("button", { name: /Lancer la génération du jour/ }));
    expect(await screen.findByText(/02\/11\/2026 : génération lancée/)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(String(post?.[0])).toContain("/arena/generations/run");
  });

  it("explique un refus 409 (tours du jour deja faits)", async () => {
    mockWithRun({
      status: 409,
      body: { detail: "les 1 tours du jour sont deja faits (reglage rounds_per_day)" },
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    fireEvent.click(await screen.findByRole("button", { name: /Lancer la génération du jour/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Tous les tours du jour sont faits");
  });

  it("propose un tour supplementaire puis se bloque au plafond (ADR-033)", async () => {
    const fetchMock = mockWithRun(
      { status: 202, body: { started: true, run_date: "2026-11-03", round_no: 2 } },
      { ...OVERVIEW_EMPTY, rounds_today: 1, rounds_per_day: 3 },
    );
    const { unmount } = renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    fireEvent.click(
      await screen.findByRole("button", { name: /Lancer un tour supplémentaire \(2\/3\)/ }),
    );
    expect(await screen.findByText(/03\/11\/2026, tour 2 : génération lancée/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true);
    unmount();

    mockWithRun(
      { status: 202, body: {} },
      { ...OVERVIEW_EMPTY, rounds_today: 3, rounds_per_day: 3 },
    );
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    expect(
      await screen.findByRole("button", { name: /Tours du jour faits \(3\/3\)/ }),
    ).toBeDisabled();
    expect(screen.getByText(/augmentez « Tours par jour »/)).toBeInTheDocument();
  });

  it("explique un refus 409 (run deja en cours) et un 503 sans numpy", async () => {
    mockWithRun({ status: 409, body: { detail: "un run de l'arene est deja en cours" } });
    const { unmount } = renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    fireEvent.click(await screen.findByRole("button", { name: /Lancer la génération du jour/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("déjà en cours");
    unmount();

    mockWithRun({
      status: 503,
      body: { detail: "numpy absent : reconstruire l'image du backend" },
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    fireEvent.click(await screen.findByRole("button", { name: /Lancer la génération du jour/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("n'a pas numpy");
  });
  it("affiche l'etage 3 seulement quand l'interrupteur a cree un run reel", async () => {
    mockApi({
      "/arena/overview": { ...OVERVIEW_EMPTY, stages: { historical: 10, paper: 2, live: 1 } },
      "/arena/live": {
        run: {
          id: 1,
          created_at: "2026-11-09T03:00:00Z",
          status: "paused",
          budget_eur: 150,
          budget_usd: 162,
          eur_usd: 1.08,
          pause_reason: "3 ordres refuses d'affilee",
          stopped_at: null,
          last_cycle_at: "2026-11-09T03:06:00Z",
          consecutive_refusals: 3,
          breakers: [],
        },
        books: [
          {
            id: 4,
            genome_id: 5196,
            label: "",
            status: "open",
            close_reason: null,
            opened_at: "2026-11-09T03:00:00Z",
            closed_at: null,
            allocation_usd: 54,
            cash_usd: 30,
            equity_usd: 52.5,
            fees_usd: 0.02,
            pnl_usd: -1.5,
            positions: [],
          },
        ],
        orders: [],
        ready_agents: 1,
        limits: {},
        max_budget_eur: 200,
        gate: { conditions: [] },
      },
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    const section = await screen.findByRole("region", { name: "Étage 3 (réel)" });
    expect(section).toHaveTextContent("run #1, en pause");
    expect(section).toHaveTextContent("3 ordres refuses d'affilee");
    expect(within(section).getByRole("button", { name: "Reprendre" })).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: "#5196" })).toBeInTheDocument();
  });

  it("n'affiche pas l'etage 3 sans run reel", async () => {
    mockApi({
      "/arena/overview": OVERVIEW_EMPTY,
      "/arena/live": {
        run: null,
        books: [],
        orders: [],
        ready_agents: 0,
        limits: {},
        max_budget_eur: 200,
        gate: { conditions: [] },
      },
    });
    renderWithProviders(<ArenaOverviewPage />, { route: "/arena" });
    await screen.findByRole("list", { name: "Étages de l'arène" });
    expect(screen.queryByRole("region", { name: "Étage 3 (réel)" })).toBeNull();
  });
});
