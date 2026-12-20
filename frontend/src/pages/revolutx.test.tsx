// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { RevolutXPage } from "./revolutx";
import { mockApi, renderWithProviders, REVOLUTX_OVERVIEW, REVOLUTX_TRADES } from "@/test/mock-api";

describe("RevolutXPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("invite a configurer la cle quand le compte n'est pas relie", async () => {
    mockApi({
      "/revolutx/overview": {
        configured: false,
        snapshot_id: null,
        generated_at: null,
        payload: null,
        sync_running: false,
      },
      "/revolutx/trades": [],
      "/revolutx/equity": [],
    });
    renderWithProviders(<RevolutXPage />);
    expect(await screen.findByText("Compte Revolut X non configuré.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Configuration" })).toHaveAttribute(
      "href",
      "/configuration",
    );
  });

  it("affiche statistiques, recommandations simples, verdict et historique", async () => {
    mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": REVOLUTX_TRADES,
      "/revolutx/equity": [],
    });
    renderWithProviders(<RevolutXPage />);
    // Synthese (onglet par defaut) : statistiques et profit
    expect(await screen.findByText("50 % (1 / 1)")).toBeInTheDocument();
    expect(screen.getByText("Argent réel transféré")).toBeInTheDocument();
    expect(screen.getByText("Valeur spot actuelle")).toBeInTheDocument();
    expect(screen.getAllByText(/1.400,00.*€/).length).toBeGreaterThan(0);
    expect(screen.getByText("Profit de trading")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Voir le tableau jour par jour" }),
    ).toBeInTheDocument();
    // Recommandations
    fireEvent.click(screen.getByRole("tab", { name: /Recommandations/ }));
    expect(await screen.findByText(/^Vendre 120,00.*de SOL$/)).toBeInTheDocument();
    expect(screen.getByText(/^Acheter 250,00.*de BTC$/)).toBeInTheDocument();
    expect(screen.getByText("Sortie de tendance")).toBeInTheDocument();
    expect(screen.getByText("Garde-fou, pas une source de rendement")).toBeInTheDocument();
    // Ordres
    fireEvent.click(screen.getByRole("tab", { name: "Ordres" }));
    expect((await screen.findAllByText("ADA/USD")).length).toBe(2);
    expect(screen.getAllByText("vente").length).toBeGreaterThan(0);
    // Avoirs
    fireEvent.click(screen.getByRole("tab", { name: "Avoirs" }));
    expect(screen.getByRole("button", { name: /Voir le wallet/ })).toBeInTheDocument();
  });

  it("ouvre l'onglet donne dans l'URL", async () => {
    mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=marche" });
    expect(await screen.findByRole("tab", { name: "Marché" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("relance le calcul avec le bouton Actualiser", async () => {
    const fetchMock = mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/equity": [],
      "POST /revolutx/refresh": REVOLUTX_OVERVIEW,
    });
    renderWithProviders(<RevolutXPage />);
    const button = await screen.findByRole("button", { name: /Actualiser/ });
    button.click();
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/revolutx/refresh",
        expect.objectContaining({ method: "POST" }),
      ),
    );
  });

  it("previsualise l'ordre reel et n'envoie qu'apres confirmation", async () => {
    const plan = {
      allowed: true,
      blockers: [],
      action: "sell",
      asset: "SOL",
      symbol: "SOL/USD",
      side: "sell",
      order_type: "market",
      fraction: 1,
      base_size: "1.2000",
      quote_size: null,
      price: null,
      est_price_usd: 100,
      est_amount_usd: 120,
      est_fee_usd: 0.11,
      client_order_id: "c1",
      already_sent: false,
    };
    const fetchMock = mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
      "POST /revolutx/execute/preview": plan,
      "POST /revolutx/execute": { plan, venue_order_id: "v1", state: "filled" },
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=recommandations" });
    const button = await screen.findByRole("button", { name: /Exécuter : Vendre 120,00/ });
    fireEvent.click(button);
    expect(await screen.findByText("1.2000 SOL")).toBeInTheDocument();
    expect(screen.getByText("✓ Tous les contrôles passent.")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((c) => c[0] === "/api/revolutx/execute")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: /Confirmer l'ordre réel/ }));
    expect(await screen.findByText(/Ordre envoyé \(filled\)/)).toBeInTheDocument();
    const call = fetchMock.mock.calls.find((c) => c[0] === "/api/revolutx/execute");
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      snapshot_id: 3,
      action: "sell",
      asset: "SOL",
      confirm_amount_usd: 120,
    });
  });

  it("affiche les blocages et desactive la confirmation", async () => {
    mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
      "POST /revolutx/execute/preview": {
        allowed: false,
        blockers: ["Execution Revolut X desactivee dans Configuration"],
        action: "buy",
        asset: "BTC",
        symbol: "BTC/USD",
        side: "buy",
        order_type: "market",
        fraction: 1,
        base_size: null,
        quote_size: "250.00",
        price: null,
        est_price_usd: 62500,
        est_amount_usd: 250,
        est_fee_usd: 0.23,
        client_order_id: "c2",
        already_sent: false,
      },
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=recommandations" });
    fireEvent.click(await screen.findByRole("button", { name: /Exécuter : Acheter 250,00/ }));
    expect(
      await screen.findByText(/Execution Revolut X desactivee dans Configuration/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Confirmer l'ordre réel/ })).toBeDisabled();
  });

  it("affiche l'analyse LLM a la demande", async () => {
    mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
      "POST /revolutx/explain": {
        summary: "Vente cohérente avec la tendance baissière.",
        risks: ["rebond rapide"],
        news_considered: ["SOL network outage"],
        coherence: "coherent",
        why: "signaux et news alignés",
        model: "gpt-4o-mini",
        n_news: 3,
        cached: false,
      },
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=recommandations" });
    expect(await screen.findByText("Fear & Greed 62 (avidite)")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /Expliquer : Vendre 120,00/ }));
    expect(
      await screen.findByText("Vente cohérente avec la tendance baissière."),
    ).toBeInTheDocument();
    expect(screen.getByText("news cohérentes")).toBeInTheDocument();
    expect(screen.getByText(/sans effet sur l'ordre/)).toBeInTheDocument();
  });

  it("execute un pourcentage de la recommandation", async () => {
    const plan = (fraction: number) => ({
      allowed: true,
      blockers: [],
      action: "sell",
      asset: "SOL",
      symbol: "SOL/USD",
      side: "sell",
      order_type: "market",
      fraction,
      base_size: fraction === 0.5 ? "0.6000" : "1.2000",
      quote_size: null,
      price: null,
      est_price_usd: 100,
      est_amount_usd: 120 * fraction,
      est_fee_usd: 0.05,
      client_order_id: "c1",
      already_sent: false,
    });
    const fetchMock = mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
    });
    // la previsualisation renvoie le plan correspondant a la fraction demandee
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      let data: unknown = [];
      if (url.includes("/revolutx/overview")) data = REVOLUTX_OVERVIEW;
      if (url.endsWith("/revolutx/execute/preview")) data = plan(body.fraction);
      if (url.endsWith("/revolutx/execute"))
        data = { plan: plan(body.fraction), venue_order_id: "v1", state: "filled" };
      return {
        ok: true,
        status: 200,
        json: async () => data,
        text: async () => JSON.stringify(data),
      } as unknown as Response;
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=recommandations" });
    fireEvent.click(await screen.findByRole("button", { name: /Exécuter : Vendre 120,00/ }));
    fireEvent.click(await screen.findByRole("button", { name: "50 %" }));
    expect(await screen.findByText("0.6000 SOL", {}, { timeout: 2000 })).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: /Exécuter : Vendre 60,00/ })).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: /Confirmer l'ordre réel \(60,00/ });
    await waitFor(() => expect(confirm).toBeEnabled());
    fireEvent.click(confirm);
    expect(await screen.findByText(/Ordre envoyé/)).toBeInTheDocument();
    const call = fetchMock.mock.calls.find((c) => String(c[0]).endsWith("/revolutx/execute"));
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      fraction: 0.5,
      confirm_amount_usd: 60,
    });
  });

  it("affiche les opportunites speculatives separees avec avertissement et sources", async () => {
    mockApi({
      "/revolutx/overview": REVOLUTX_OVERVIEW,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=recommandations" });
    const section = await screen.findByRole("region", { name: "Opportunités spéculatives" });
    expect(within(section).getByText(/Non backtesté/)).toBeInTheDocument();
    expect(within(section).getByText(/^Acheter 40,00.*de ONDO$/)).toBeInTheDocument();
    expect(within(section).getByText("Listing Coinbase annoncé")).toBeInTheDocument();
    expect(within(section).getByText("conseillée")).toBeInTheDocument();
    // l'opportunite n'apparait pas dans la liste principale
    const main = screen.getAllByRole("list")[0];
    expect(within(main).queryByText(/de ONDO$/)).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /Méthode/ }));
    expect(await screen.findByText("Sources de recherche")).toBeInTheDocument();
    expect(screen.getByText("clé absente")).toBeInTheDocument();
  });
  it("propose un achat manuel hors conseil et exige le ticker", async () => {
    const opp = REVOLUTX_OVERVIEW.payload!.opportunities!;
    const ondo = opp.candidates[0];
    const overview = {
      ...REVOLUTX_OVERVIEW,
      payload: {
        ...REVOLUTX_OVERVIEW.payload!,
        opportunities: {
          ...opp,
          candidates: [
            ondo,
            { ...ondo, asset: "FET", name: "Fetch.ai", recommended: false, total_score: 16 },
            {
              ...ondo,
              asset: "HYPE",
              name: "Hyperliquid",
              recommended: false,
              filters_passed: false,
            },
          ],
        },
      },
    };
    const plan = {
      allowed: true,
      blockers: [],
      warnings: ["Hors conseil : potentiel 16 / 100 sous le seuil de la regle. Non backteste."],
      source: "manual_opportunity",
      action: "buy",
      asset: "FET",
      symbol: "FET/USD",
      side: "buy",
      order_type: "market",
      fraction: 1,
      base_size: null,
      quote_size: "40.00",
      price: null,
      est_price_usd: 0.5,
      est_amount_usd: 40,
      est_fee_usd: 0.04,
      client_order_id: "m1",
      already_sent: false,
    };
    const fetchMock = mockApi({
      "/revolutx/overview": overview,
      "/revolutx/trades": [],
      "/revolutx/executions": [],
      "POST /revolutx/execute/preview": plan,
      "POST /revolutx/execute": { plan, venue_order_id: "v9", state: "filled" },
    });
    renderWithProviders(<RevolutXPage />, { route: "/revolut-x?onglet=recommandations" });
    const section = await screen.findByRole("region", { name: "Opportunités spéculatives" });
    expect(within(section).queryByRole("button", { name: "Acheter HYPE" })).toBeNull();
    expect(within(section).getByText(/Rejetée par un filtre dur/)).toBeInTheDocument();
    const buy = within(section).getByRole("button", { name: "Acheter FET" });
    expect(buy).toHaveTextContent("Acheter quand même");
    fireEvent.click(buy);
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/Hors conseil/)).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: /Confirmer l'ordre réel/ });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Ticker à recopier"), {
      target: { value: "fet" },
    });
    await waitFor(() => expect(confirm).toBeEnabled());
    fireEvent.click(confirm);
    expect(await within(dialog).findByText(/Ordre envoyé \(filled\)/)).toBeInTheDocument();
    const call = fetchMock.mock.calls.find((c) => c[0] === "/api/revolutx/execute");
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      source: "manual_opportunity",
      asset: "FET",
      confirm_asset: "fet",
    });
  });
});
