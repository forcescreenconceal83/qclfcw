// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { AutobotPage } from "./autobot";
import { mockApi, renderWithProviders } from "@/test/mock-api";

const LIMITS = { pause_equity_fraction: 0.5, daily_loss_fraction: 0.25, max_orders_per_day: 80 };
const GATE = {
  implemented: false,
  conditions: [{ label: "Mode reel implemente (etape 7.4)", ok: false }],
};
const METHOD = {
  params: { ai_weight: 0.4 },
  params_version: 1,
  limits: LIMITS,
  backtest: {
    run_id: "20260914-224322-autobot",
    created_at: "2026-09-14T22:43:22Z",
    metrics: {
      start: "2024-12-24",
      end: "2026-09-12",
      verdict: "aucun avantage mesure",
      variants: {
        journalier: {
          total_return: -0.448,
          sharpe: -0.3,
          max_drawdown: -0.586,
          orders: 680,
          fees_usd: 1.9,
        },
      },
      benchmarks: { btc: { total_return: -0.217, sharpe: -0.11, max_drawdown: -0.53 } },
      walk_forward: {
        oos: { total_return: -0.127, sharpe: 0.1, max_drawdown: -0.6 },
        oos_btc: { total_return: -0.234, sharpe: -0.31, max_drawdown: -0.53 },
        criterion_passed: false,
        windows: [],
      },
    },
  },
};

const RUN = {
  id: 1,
  created_at: "2026-09-14T12:00:00Z",
  mode: "shadow",
  status: "running",
  budget_eur: 200,
  budget_usd: 216,
  eur_usd: 1.08,
  params_version: 1,
  pause_reason: null,
  no_buy_day: null,
  stopped_at: null,
  last_cycle_at: "2026-09-14T13:02:00Z",
  breakers: [],
  shadow_days: 1.2,
};

describe("AutobotPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("propose de demarrer en mode ombre avec un budget plafonne", async () => {
    const fetchMock = mockApi({
      "/autobot/status": {
        run: null,
        books: [],
        positions: [],
        limits: LIMITS,
        max_budget_eur: 200,
        live_gate: GATE,
      },
      "/autobot/method": METHOD,
      "POST /autobot/runs": RUN,
    });
    renderWithProviders(<AutobotPage />, { route: "/autobot" });
    const input = await screen.findByLabelText("Budget en euros");
    fireEvent.change(input, { target: { value: "250" } });
    expect(screen.getByRole("button", { name: /Démarrer/ })).toBeDisabled();
    fireEvent.change(input, { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: /Démarrer/ }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find((c) => (c[1] as RequestInit)?.method === "POST");
      expect(JSON.parse(String((call![1] as RequestInit).body))).toEqual({ budget_eur: 150 });
    });
    expect(await screen.findByText("aucun avantage mesure")).toBeInTheDocument();
  });

  it("affiche l'etat du run, l'apport de l'IA et la methode", async () => {
    mockApi({
      "/autobot/status": {
        run: RUN,
        books: [
          {
            book: "ia",
            cash_usd: 20,
            equity_usd: 220,
            pnl_usd: 4,
            pnl_pct: 0.02,
            fees_usd: 0.1,
            day_start_equity_usd: 216,
          },
          {
            book: "sans_ia",
            cash_usd: 30,
            equity_usd: 218,
            pnl_usd: 2,
            pnl_pct: 0.01,
            fees_usd: 0.1,
            day_start_equity_usd: 216,
          },
        ],
        positions: [
          {
            book: "ia",
            asset: "ETH",
            qty: 0.05,
            avg_cost_usd: 3000,
            tp_done: 0,
            opened_at: "2026-09-14T12:02:00Z",
          },
        ],
        limits: LIMITS,
        max_budget_eur: 200,
        live_gate: GATE,
      },
      "/autobot/orders": [],
      "/autobot/method": METHOD,
    });
    renderWithProviders(<AutobotPage />, { route: "/autobot" });
    expect(await screen.findByText("OMBRE")).toBeInTheDocument();
    const pocket = screen.getByRole("region", { name: "Poche" });
    const tile = within(pocket).getByText("Apport de l'IA").parentElement as HTMLElement;
    expect(within(tile).getByText(/^2,00/)).toHaveClass("text-positive");
    expect(screen.getByText("ETH")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Réglages" }));
    expect(await screen.findByText("Mode reel implemente (etape 7.4)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Méthode" }));
    expect(await screen.findByText("Ce que le bot utilise")).toBeInTheDocument();
  });
});
