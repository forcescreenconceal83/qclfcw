// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import { ArenaAiEnginePage } from "@/pages/arena/ai-engine";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import type { ArenaAiEngineOut, ArenaAiHypothesesPageOut } from "@/api/arena-engine";

const EMPTY: ArenaAiEngineOut = {
  llm: {
    available: false,
    provider: "anthropic",
    model: "claude-sonnet-5",
    budget_daily_usd: 5,
    spent_today_all_agents_usd: 0,
  },
  running: false,
  max_hypotheses: 5,
  last_review: null,
  status_counts: {},
  queue_pending: 0,
  hypotheses: [],
  lessons: [],
  cost: { total_usd: 0, today_usd: 0, calls: 0, calls_today: 0 },
  contribution: { generations: [], totals: {} },
};

const NO_HYPOTHESES: ArenaAiHypothesesPageOut = { total: 0, limit: 20, offset: 0, items: [] };

const stats = (n: number, fine: number, survival: number, score: number) => ({
  n,
  fine,
  promote: 1,
  mutate: 1,
  kill: n - 2,
  promote_rate: 1 / n,
  mutate_rate: 1 / n,
  survival_rate: 2 / n,
  fine_survival_rate: survival,
  mean_score: score,
});

const FULL: ArenaAiEngineOut = {
  ...EMPTY,
  llm: { ...EMPTY.llm, available: true },
  last_review: {
    id: 9,
    ts: "2026-11-03T02:40:00Z",
    generation_id: 4,
    run_date: "2026-11-03",
    source: "llm",
    degraded_reason: null,
    model: "claude-sonnet-5",
    explanation: "Les meilleurs agents gagnent avec peu de trades filtrés par la volatilité.",
    llm_call_id: 12,
    cost_usd: 0.0712,
    anomalies: [
      {
        kind: "family_dominance",
        subject: "s012-rsi",
        text: "La famille porte 70 % des survivants.",
      },
    ],
    report: {},
  },
  status_counts: { open: 2, confirmed: 1, refuted: 3 },
  queue_pending: 4,
  lessons: [
    {
      hypothesis_id: 3,
      status: "refuted",
      statement: "Le RSI seul suffit.",
      lesson: "Réfutée : 3 génomes tués ; motifs principaux : gain net nul ou négatif (3).",
      closed_at: "2026-11-03T02:40:00Z",
    },
  ],
  cost: { total_usd: 0.4123, today_usd: 0.0712, calls: 6, calls_today: 1 },
  contribution: {
    generations: [
      {
        generation_id: 4,
        run_date: "2026-11-03",
        groups: { ai_engine: stats(3, 3, 0.333, 0.41), mutation: stats(300, 150, 0.04, 0.22) },
      },
    ],
    totals: { ai_engine: stats(3, 3, 0.333, 0.41), mutation: stats(300, 150, 0.04, 0.22) },
  },
};

const HYPOTHESES: ArenaAiHypothesesPageOut = {
  total: 2,
  limit: 20,
  offset: 0,
  items: [
    {
      id: 7,
      created_at: "2026-11-03T02:40:00Z",
      statement: "Un filtre de volatilité réduit le drawdown sous 10 %.",
      rationale: "Réfutée si : drawdown au-delà de 15 %",
      status: "confirmed",
      generation_id: 3,
      lesson: "Confirmée en génération 4 : le génome proposé #42 est promu.",
      lesson_source: "auto",
      closed_at: "2026-11-03T02:40:00Z",
      llm_call_id: 11,
      descendants: 2,
      best: null,
      genomes: [
        {
          index: 0,
          genome_hash: "abc",
          state: "in_arena",
          summary_fr: "Achète BTC quand RSI 14 < 30.",
          reasons: [],
          genome_id: 42,
          genome_status: "alive",
          verdict: "promote",
          score: 0.61,
          generation_id: 4,
        },
        {
          index: 1,
          genome_hash: null,
          state: "rejected",
          summary_fr: "",
          reasons: ["stop_loss : doit etre <= 0.25"],
          genome_id: null,
          genome_status: null,
          verdict: null,
          score: null,
          generation_id: null,
        },
      ],
    },
    {
      id: 8,
      created_at: "2026-11-03T02:40:00Z",
      statement: "Le croisement EMA court fonctionne sur SOL.",
      rationale: "",
      status: "open",
      generation_id: 4,
      lesson: null,
      lesson_source: null,
      closed_at: null,
      llm_call_id: 12,
      descendants: 0,
      best: null,
      genomes: [
        {
          index: 0,
          genome_hash: "def",
          state: "queued",
          summary_fr: "Achète SOL quand écart EMA 5/20 > 0,1 %.",
          reasons: [],
          genome_id: null,
          genome_status: null,
          verdict: null,
          score: null,
          generation_id: null,
        },
      ],
    },
  ],
};

/** fetch simule avec un statut HTTP choisi pour la relance. */
function mockWithRun(run: { status: number; body: unknown }) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw =
      typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const path = new URL(raw, "http://localhost").pathname.replace(/^\/api/, "");
    const reply = (status: number, body: unknown) =>
      ({
        ok: status < 300,
        status,
        json: async () => body,
        text: async () => (typeof body === "string" ? body : JSON.stringify(body)),
      }) as unknown as Response;
    if (init?.method === "POST" && path === "/arena/ai-engine/run") {
      return reply(run.status, run.body);
    }
    if (path === "/arena/ai-engine") return reply(200, FULL);
    if (path === "/arena/ai-engine/hypotheses") return reply(200, HYPOTHESES);
    return reply(404, "not found");
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("ArenaAiEnginePage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le chargement puis l'etat vide et le mode degrade sans cle LLM", async () => {
    mockApi({ "/arena/ai-engine": EMPTY, "/arena/ai-engine/hypotheses": NO_HYPOTHESES });
    renderWithProviders(<ArenaAiEnginePage />, { route: "/arena/ai-engine" });
    expect(screen.getByText("Chargement de l'AI-Engine...")).toBeInTheDocument();
    const banner = await screen.findByRole("note", { name: "Mode dégradé" });
    expect(banner).toHaveTextContent("Clé LLM absente");
    expect(banner).toHaveTextContent("mutation déterministe");
    expect(screen.getByText("Pas encore d'explication")).toBeInTheDocument();
    expect(await screen.findByText(/Aucune hypothèse pour l'instant/)).toBeInTheDocument();
    expect(screen.getByText("Aucune génération terminée à mesurer.")).toBeInTheDocument();
  });

  it("affiche l'explication, les anomalies, les hypotheses, le cout et l'apport", async () => {
    mockApi({ "/arena/ai-engine": FULL, "/arena/ai-engine/hypotheses": HYPOTHESES });
    renderWithProviders(<ArenaAiEnginePage />, { route: "/arena/ai-engine" });
    expect(await screen.findByText(/peu de trades filtrés/)).toBeInTheDocument();
    expect(screen.queryByRole("note", { name: "Mode dégradé" })).not.toBeInTheDocument();
    expect(screen.getByText("LLM (claude-sonnet-5)")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Génération 4 du 03/11/2026" })).toHaveAttribute(
      "href",
      "/arena/generations/4",
    );

    const anomalies = screen.getByRole("list", { name: "Anomalies" });
    expect(within(anomalies).getByText("Famille dominante")).toBeInTheDocument();
    expect(anomalies).toHaveTextContent("s012-rsi");

    const table = await screen.findByRole("table", { name: "Hypothèses de l'AI-Engine" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]).getByText("confirmée")).toBeInTheDocument();
    expect(within(rows[1]).getByRole("link", { name: "Agent #42" })).toHaveAttribute(
      "href",
      "/arena/agents/42",
    );
    expect(within(rows[1]).getByText("promu")).toBeInTheDocument();
    expect(within(rows[1]).getByText("refusé")).toBeInTheDocument();
    expect(within(rows[1]).getByText(/stop_loss/)).toBeInTheDocument();
    expect(within(rows[1]).getByText(/génome proposé #42 est promu/)).toBeInTheDocument();
    expect(within(rows[2]).getByText("en attente")).toBeInTheDocument();
    expect(within(rows[2]).getByText("en file")).toBeInTheDocument();

    expect(screen.getByText("Coût LLM cumulé").parentElement).toHaveTextContent("0,412");
    expect(screen.getByText("Génomes en file").parentElement).toHaveTextContent("4");
    expect(screen.getByRole("list", { name: "Leçons retenues" })).toHaveTextContent(
      "Le RSI seul suffit.",
    );

    const totals = screen.getByRole("table", { name: "Apport cumulé par origine" });
    const ai = within(totals).getByText("AI-Engine").closest("tr");
    expect(ai).toHaveTextContent("33.3 %");
    const mut = within(totals).getByText("Mutation déterministe").closest("tr");
    expect(mut).toHaveTextContent("4.0 %");
    expect(screen.getByRole("table", { name: "Apport par génération" })).toBeInTheDocument();
  });

  it("filtre les hypotheses par statut", async () => {
    const fetchMock = mockApi({
      "/arena/ai-engine": FULL,
      "/arena/ai-engine/hypotheses": HYPOTHESES,
    });
    renderWithProviders(<ArenaAiEnginePage />, { route: "/arena/ai-engine" });
    const select = await screen.findByRole("combobox", { name: "Statut des hypothèses" });
    fireEvent.change(select, { target: { value: "refuted" } });
    await vi.waitFor(() => {
      const urls = fetchMock.mock.calls.map((c) => String(c[0]));
      expect(urls.some((u) => u.includes("status=refuted"))).toBe(true);
    });
  });

  it("affiche une erreur de chargement", async () => {
    mockApi({});
    renderWithProviders(<ArenaAiEnginePage />, { route: "/arena/ai-engine" });
    expect(await screen.findByText(/Erreur :/)).toBeInTheDocument();
  });

  it("relance l'AI-Engine et explique un refus 409", async () => {
    mockWithRun({ status: 409, body: { detail: "l'AI-Engine tourne deja" } });
    renderWithProviders(<ArenaAiEnginePage />, { route: "/arena/ai-engine" });
    fireEvent.click(await screen.findByRole("button", { name: /Relancer l'AI-Engine/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("L'AI-Engine tourne déjà");
  });

  it("explique un refus pendant le run nocturne et un lancement reussi", async () => {
    mockWithRun({ status: 409, body: { detail: "un run nocturne de l'arene est en cours" } });
    const { unmount } = renderWithProviders(<ArenaAiEnginePage />, {
      route: "/arena/ai-engine",
    });
    fireEvent.click(await screen.findByRole("button", { name: /Relancer l'AI-Engine/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("run nocturne");
    unmount();
    vi.unstubAllGlobals();

    mockWithRun({ status: 202, body: { started: true, generation_id: 4 } });
    renderWithProviders(<ArenaAiEnginePage />, { route: "/arena/ai-engine" });
    fireEvent.click(await screen.findByRole("button", { name: /Relancer l'AI-Engine/ }));
    expect(await screen.findByText(/Analyse de la génération 4 lancée/)).toBeInTheDocument();
  });
});
