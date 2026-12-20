// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { SettingsPage } from "./settings";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import type { ModeOut, SettingsOut } from "@/api/types";

const SETTINGS: SettingsOut = {
  groups: [
    { id: "llm", label: "Fournisseur LLM", description: "Modele des agents.", test_target: "llm" },
    { id: "exchange", label: "Exchange", description: "Cles.", test_target: "exchange" },
  ],
  fields: [
    {
      key: "llm_provider",
      label: "Fournisseur",
      group: "llm",
      kind: "select",
      options: ["anthropic", "openai"],
      value: "anthropic",
      set: true,
      source: "default",
      description: "",
      restart_required: false,
    },
    {
      key: "anthropic_api_key",
      label: "Cle API Anthropic",
      group: "llm",
      kind: "secret",
      value: "••••ab12",
      set: true,
      source: "panel",
      description: "",
      restart_required: false,
    },
    {
      key: "llm_daily_budget_usd",
      label: "Budget",
      group: "llm",
      kind: "number",
      value: 5,
      set: true,
      source: "default",
      description: "",
      restart_required: false,
    },
    {
      key: "exchange",
      label: "Exchange",
      group: "exchange",
      kind: "select",
      options: ["bybit", "okx"],
      value: "bybit",
      set: true,
      source: "default",
      description: "",
      restart_required: true,
    },
    {
      key: "exchange_api_key",
      label: "Cle API",
      group: "exchange",
      kind: "secret",
      value: null,
      set: false,
      source: "default",
      description: "",
      restart_required: false,
    },
  ],
};

const MODE_PAPER: ModeOut = {
  mode: "paper",
  live_trading_flag: false,
  confirm_phrase: "JE PASSE EN LIVE",
  requirements: [{ label: "Cle API exchange renseignee", ok: false }],
};

describe("SettingsPage", () => {
  it("affiche les groupes, masque les secrets et enregistre les changements", async () => {
    const fetchMock = mockApi({
      "/settings": SETTINGS,
      "/settings/mode": MODE_PAPER,
      "PUT /settings": SETTINGS,
    });
    renderWithProviders(<SettingsPage />, { route: "/configuration?onglet=llm" });
    expect(await screen.findByText("Fournisseur LLM")).toBeInTheDocument();
    const secret = screen.getByLabelText(/Cle API Anthropic/) as HTMLInputElement;
    expect(secret.type).toBe("password");
    expect(secret.placeholder).toBe("••••ab12");
    expect(screen.getByText("défini")).toBeInTheDocument();
    expect(screen.getByText("redémarrage requis")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Budget"), { target: { value: "2" } });
    const saveButtons = screen.getAllByRole("button", { name: "Enregistrer" });
    fireEvent.click(saveButtons[0]);
    await waitFor(() => {
      const put = fetchMock.mock.calls.find((c) => (c[1] as RequestInit)?.method === "PUT");
      expect(put).toBeTruthy();
      expect(JSON.parse(String((put![1] as RequestInit).body))).toEqual({
        values: { llm_daily_budget_usd: 2 },
      });
    });
  });

  it("le passage en live ouvre le dialogue et envoie la phrase", async () => {
    const fetchMock = mockApi({
      "/settings": SETTINGS,
      "/settings/mode": MODE_PAPER,
      "POST /settings/mode": { ...MODE_PAPER, mode: "live" },
    });
    renderWithProviders(<SettingsPage />);
    expect(await screen.findByRole("switch", { name: "Live système" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Live système" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).not.toHaveTextContent(".live-confirmed");
    expect(dialog).toHaveTextContent("Cle API exchange renseignee");
    const confirm = screen.getByRole("button", { name: "Basculer en LIVE" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Phrase de confirmation"), {
      target: { value: "JE PASSE EN LIVE" },
    });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(
        (c) => (c[1] as RequestInit)?.method === "POST" && String(c[0]).includes("/settings/mode"),
      );
      expect(JSON.parse(String((post![1] as RequestInit).body))).toEqual({
        mode: "live",
        confirm: "JE PASSE EN LIVE",
      });
    });
  });
  it("range les groupes dans des onglets et garde le brouillon en changeant d'onglet", async () => {
    mockApi({ "/settings": SETTINGS, "/settings/mode": MODE_PAPER });
    renderWithProviders(<SettingsPage />, { route: "/configuration?onglet=llm" });
    expect(await screen.findByRole("tab", { name: "LLM" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.change(screen.getByLabelText("Budget"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("tab", { name: "Exchanges" }));
    // seul le groupe Exchange est visible : un seul bouton Enregistrer accessible
    expect(screen.getAllByRole("button", { name: "Enregistrer" })).toHaveLength(1);
    expect(screen.queryByLabelText("Budget")).not.toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "LLM" }));
    expect((screen.getByLabelText("Budget") as HTMLInputElement).value).toBe("3");
  });
  it("coche les categories Discord et enregistre la liste", async () => {
    const withNotify: SettingsOut = {
      groups: [
        {
          id: "notifications",
          label: "Notifications Discord",
          description: "Webhook.",
          test_target: "discord",
        },
      ],
      fields: [
        {
          key: "notify_categories",
          label: "Categories envoyees",
          group: "notifications",
          kind: "multiselect",
          options: ["alertes", "ordres", "resume"],
          value: "alertes,resume",
          set: true,
          source: "default",
          description: "",
          restart_required: false,
        },
      ],
    };
    const fetchMock = mockApi({
      "/settings": withNotify,
      "/settings/mode": MODE_PAPER,
      "PUT /settings": withNotify,
    });
    renderWithProviders(<SettingsPage />, { route: "/configuration?onglet=notifications" });
    const group = await screen.findByRole("group", { name: "Categories envoyees" });
    const ordres = within(group).getByRole("checkbox", { name: "Ordres" });
    expect(ordres).not.toBeChecked();
    fireEvent.click(ordres);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => {
      const put = fetchMock.mock.calls.find((c) => (c[1] as RequestInit)?.method === "PUT");
      expect(JSON.parse(String((put![1] as RequestInit).body))).toEqual({
        values: { notify_categories: "alertes,ordres,resume" },
      });
    });
  });
  it("affiche des interrupteurs live independants", async () => {
    const withRevolut: SettingsOut = {
      ...SETTINGS,
      fields: [
        ...SETTINGS.fields,
        {
          key: "revolutx_execution_enabled",
          label: "Autoriser le bouton Executer",
          group: "revolutx",
          kind: "bool",
          value: false,
          set: false,
          source: "default",
          description: "",
          restart_required: false,
        },
      ],
    };
    const fetchMock = mockApi({
      "/settings": withRevolut,
      "/settings/mode": MODE_PAPER,
      "PUT /settings": withRevolut,
      "/autobot/status": {
        run: null,
        books: [],
        positions: [],
        limits: {},
        max_budget_eur: 200,
        live_gate: {
          implemented: true,
          conditions: [{ label: "Revolut X configure", ok: false }],
        },
      },
    });
    renderWithProviders(<SettingsPage />);
    const system = await screen.findByRole("switch", { name: "Live système" });
    const revolut = await screen.findByRole("switch", { name: "Live Revolut X" });
    const bot = await screen.findByRole("switch", { name: "Live AutoCryptoBot" });
    expect(system).toHaveAttribute("aria-checked", "false");
    await waitFor(() => expect(bot).toBeDisabled()); // Revolut X non configure
    expect(screen.getByText(/Revolut X configure/)).toBeInTheDocument();
    // le champ n'est plus duplique dans l'onglet Revolut X
    expect(screen.queryByLabelText("Autoriser le bouton Executer")).toBeNull();
    fireEvent.click(revolut);
    fireEvent.click(await screen.findByRole("button", { name: "Autoriser" }));
    await waitFor(() => {
      const put = fetchMock.mock.calls.find((c) => (c[1] as RequestInit)?.method === "PUT");
      expect(JSON.parse(String((put![1] as RequestInit).body))).toEqual({
        values: { revolutx_execution_enabled: true },
      });
    });
    // basculer Revolut X ne touche pas au mode systeme
    expect(
      fetchMock.mock.calls.some(
        (c) => (c[1] as RequestInit)?.method === "POST" && String(c[0]).includes("/settings/mode"),
      ),
    ).toBe(false);
  });
  it("ouvre le guide Discord pas a pas depuis l'icone info", async () => {
    const notif: SettingsOut = {
      groups: [
        {
          id: "notifications",
          label: "Notifications Discord",
          description: "Webhook.",
          test_target: "discord",
        },
      ],
      fields: [],
    };
    mockApi({ "/settings": notif, "/settings/mode": MODE_PAPER });
    renderWithProviders(<SettingsPage />, { route: "/configuration?onglet=notifications" });
    fireEvent.click(await screen.findByRole("button", { name: /Guide : Configurer Discord/ }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Copier l'URL du webhook");
    expect(dialog).toHaveTextContent("Mode développeur");
  });
  it("active AutoCryptoBot en reel avec un budget plafonne", async () => {
    const fetchMock = mockApi({
      "/settings": SETTINGS,
      "/settings/mode": MODE_PAPER,
      "/autobot/status": {
        run: null,
        books: [],
        positions: [],
        limits: {},
        max_budget_eur: 200,
        live_gate: { implemented: true, conditions: [{ label: "Revolut X configure", ok: true }] },
      },
      "POST /autobot/live": { id: 2, mode: "live", status: "running" },
    });
    renderWithProviders(<SettingsPage />);
    const bot = await screen.findByRole("switch", { name: "Live AutoCryptoBot" });
    await waitFor(() => expect(bot).toBeEnabled());
    fireEvent.click(bot);
    const input = await screen.findByLabelText("Budget réel en euros");
    fireEvent.change(input, { target: { value: "250" } });
    expect(screen.getByRole("button", { name: /Activer le réel/ })).toBeDisabled();
    fireEvent.change(input, { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: /Activer le réel/ }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find((c) => String(c[0]).includes("/autobot/live"));
      expect(JSON.parse(String((post![1] as RequestInit).body))).toEqual({ budget_eur: 150 });
    });
  });
  it("active l'etage 3 de l'arene seulement apres les trois confirmations", async () => {
    const fetchMock = mockApi({
      "/settings": SETTINGS,
      "/settings/mode": MODE_PAPER,
      "/arena/live": {
        run: null,
        books: [],
        orders: [],
        ready_agents: 0,
        limits: {},
        max_budget_eur: 200,
        gate: {
          conditions: [
            { label: "Revolut X configuré", ok: true },
            { label: "Étage 3 signé dans ADR-031 (par le propriétaire)", ok: null },
          ],
        },
      },
      "POST /arena/live": { id: 1, status: "running" },
    });
    renderWithProviders(<SettingsPage />);
    const sw = await screen.findByRole("switch", { name: "Live AI Arena" });
    expect(sw).toHaveAttribute("aria-checked", "false");
    await waitFor(() => expect(sw).toBeEnabled());
    expect(screen.getByText(/Étage 3 signé dans ADR-031/)).toBeInTheDocument();
    fireEvent.click(sw);
    const dialog = await screen.findByRole("dialog");
    const activate = within(dialog).getByRole("button", { name: /Activer le réel/ });
    expect(activate).toBeDisabled();
    const boxes = within(dialog).getAllByRole("checkbox");
    expect(boxes).toHaveLength(3);
    boxes.slice(0, 2).forEach((b) => fireEvent.click(b));
    expect(activate).toBeDisabled(); // une confirmation manque
    fireEvent.click(boxes[2]);
    fireEvent.change(within(dialog).getByLabelText("Budget réel de l'arène en euros"), {
      target: { value: "250" },
    });
    expect(activate).toBeDisabled(); // au-dela de 200 EUR
    fireEvent.change(within(dialog).getByLabelText("Budget réel de l'arène en euros"), {
      target: { value: "120" },
    });
    fireEvent.click(activate);
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(
        (c) => (c[1] as RequestInit)?.method === "POST" && String(c[0]).includes("/arena/live"),
      );
      expect(JSON.parse(String((post![1] as RequestInit).body))).toEqual({
        budget_eur: 120,
        acknowledged: true,
      });
    });
  });
});
