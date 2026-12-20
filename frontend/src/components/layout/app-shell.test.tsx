// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import App from "@/App";
import { appForPath } from "@/lib/apps";
import {
  HEALTH_OK,
  mockApi,
  PORTFOLIO,
  renderWithProviders,
  REVOLUTX_OVERVIEW,
} from "@/test/mock-api";

describe("AppShell", () => {
  beforeEach(() => window.localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it("affiche la banniere kill switch quand il est actif", async () => {
    mockApi({
      "/health": HEALTH_OK,
      "/portfolio": {
        ...PORTFOLIO,
        kill_switch_active: true,
        kill_switch_reason: "drawdown journalier depasse",
      },
      "/pnl/daily": [],
    });
    renderWithProviders(<App />, { route: "/dashboard" });
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent("KILL SWITCH ACTIF : drawdown journalier depasse");
  });

  it("n'affiche pas la banniere quand le kill switch est inactif", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<App />, { route: "/dashboard" });
    expect(await screen.findByText("Equity totale")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("affiche la navigation et la page introuvable", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO });
    renderWithProviders(<App />, { route: "/inconnue" });
    expect(await screen.findByText("Cette page n'existe pas.")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    expect(within(nav).getByRole("link", { name: /Revolut X/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Guide/ })).toBeInTheDocument();
    expect(await screen.findByText("paper")).toBeInTheDocument();
  });

  it("ouvre Revolut X sur la page d'accueil", async () => {
    mockApi({
      "/health": HEALTH_OK,
      "/portfolio": PORTFOLIO,
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
    });
    renderWithProviders(<App />);
    expect(await screen.findByRole("heading", { name: /Revolut X/ })).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    expect(within(nav).getAllByRole("link")[0]).toHaveTextContent("Revolut X");
  });

  it("affiche le nom Maz CryptoBot", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<App />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Maz CryptoBot" }),
    ).toBeInTheDocument();
  });

  it("affiche le switch des quatre applications, Revolut X actif par defaut", async () => {
    mockApi({
      "/health": HEALTH_OK,
      "/portfolio": PORTFOLIO,
      "/revolutx/overview": REVOLUTX_OVERVIEW,
    });
    renderWithProviders(<App />);
    const switcher = await screen.findByRole("navigation", { name: "Application" });
    const links = within(switcher).getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual([
      "Revolut X",
      "AutoCryptoBot",
      "Fake Engine",
      "AI Arena",
    ]);
    expect(links[0]).toHaveAttribute("aria-current", "page");
  });

  it("montre les pages du Fake Engine et cache celles des autres applications", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<App />, { route: "/dashboard" });
    const switcher = await screen.findByRole("navigation", { name: "Application" });
    expect(within(switcher).getByRole("link", { name: "Fake Engine" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    expect(within(nav).getByRole("link", { name: /Backtests/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /News/ })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: /AutoCryptoBot/ })).not.toBeInTheDocument();
  });

  it("bascule d'application et garde l'application sur une page commune", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<App />, { route: "/dashboard" });
    const switcher = await screen.findByRole("navigation", { name: "Application" });
    fireEvent.click(within(switcher).getByRole("link", { name: "AutoCryptoBot" }));
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    expect(within(nav).queryByRole("link", { name: /Backtests/ })).not.toBeInTheDocument();
    fireEvent.click(within(nav).getByRole("link", { name: /Guide/ }));
    expect(within(switcher).getByRole("link", { name: "AutoCryptoBot" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("rattache les chemins /arena a l'application AI Arena", () => {
    expect(appForPath("/arena")).toBe("arena");
    expect(appForPath("/arena/classement")).toBe("arena");
    expect(appForPath("/arena/agents/42")).toBe("arena");
    expect(appForPath("/dashboard")).toBe("fake-engine");
    expect(appForPath("/news")).toBeNull();
  });

  it("montre seulement les pages de l'arene et les pages communes sur /arena", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/arena/overview": {} });
    renderWithProviders(<App />, { route: "/arena" });
    const switcher = await screen.findByRole("navigation", { name: "Application" });
    expect(within(switcher).getByRole("link", { name: "AI Arena" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((l) => l.textContent),
    ).toEqual([
      "Vue d'ensemble",
      "Classement",
      "Générations",
      "Modèles",
      "AI-Engine",
      "Données",
      "Réglages",
      "News",
      "Guide",
    ]);
    // Seule la page courante est active, l'accueil /arena n'englobe pas les autres.
    expect(within(nav).getByRole("link", { name: /Vue d'ensemble/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: /Classement/ })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("garde un seul lien actif sur une sous-page de l'arene", async () => {
    mockApi({
      "/health": HEALTH_OK,
      "/portfolio": PORTFOLIO,
      "/arena/ranking": { generation_id: null, total: 0, items: [] },
      "/arena/generations": { total: 0, limit: 200, offset: 0, items: [] },
    });
    renderWithProviders(<App />, { route: "/arena/classement" });
    expect(await screen.findByText("Pas encore de classement")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    const active = within(nav)
      .getAllByRole("link")
      .filter((l) => l.getAttribute("aria-current") === "page");
    expect(active.map((l) => l.textContent)).toEqual(["Classement"]);
  });

  it("n'affiche aucune page de l'arene dans les autres applications", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<App />, { route: "/dashboard" });
    await screen.findByRole("navigation", { name: "Application" });
    const nav = screen.getByRole("navigation", { name: "Navigation principale" });
    for (const label of [/Vue d'ensemble/, /Classement/, /Générations/, /AI-Engine/]) {
      expect(within(nav).queryByRole("link", { name: label })).not.toBeInTheDocument();
    }
    expect(within(nav).getByRole("link", { name: /News/ })).toBeInTheDocument();
  });
});
