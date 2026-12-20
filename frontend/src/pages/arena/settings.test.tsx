// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ArenaSettingsPage } from "@/pages/arena/settings";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import {
  ARENA_SETTINGS_EMPTY,
  ARENA_SETTINGS_V3,
  settingsWith,
} from "@/test/arena-settings-fixtures";
import { SETTING_GROUPS } from "@/lib/arena-settings";

function render() {
  renderWithProviders(<ArenaSettingsPage />, { route: "/arena/reglages" });
}

/** Champ par son libelle exact (suivi du badge "modifie" apres une saisie). */
function field(label: string) {
  return screen.getByLabelText((content) => content.replace(/\s*modifié$/, "") === label, {
    selector: "input",
  });
}

function bodyOf(fetchMock: ReturnType<typeof mockApi>, method: string): unknown {
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === method);
  const raw = call?.[1]?.body;
  return typeof raw === "string" ? JSON.parse(raw) : raw;
}

describe("ArenaSettingsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le chargement puis l'erreur", async () => {
    mockApi({});
    render();
    expect(screen.getByRole("status")).toHaveTextContent("Chargement des réglages");
    expect(await screen.findByText(/Erreur : not found/)).toBeInTheDocument();
  });

  it("sans version en base : cinq groupes, valeurs par defaut et encart anti-hasard", async () => {
    mockApi({ "/arena/settings": ARENA_SETTINGS_EMPTY });
    render();
    expect(await screen.findByText("Aucune version enregistrée")).toBeInTheDocument();
    expect(screen.getByText("valeurs par défaut")).toBeInTheDocument();
    for (const title of [
      "Éliminatoires",
      "Poids du score",
      "Verdicts et coffre-fort",
      "Anti-surapprentissage",
      "Run nocturne",
    ]) {
      expect(screen.getByRole("region", { name: title })).toBeInTheDocument();
    }
    expect(SETTING_GROUPS).toHaveLength(5);
    expect(screen.getByText("Garde-fous anti-hasard")).toBeInTheDocument();
    expect(
      screen.getByText(/Le Sharpe déflaté et le coffre-fort sont les garde-fous/),
    ).toBeInTheDocument();
    expect(screen.getByText(/agents\s+chanceux/)).toBeInTheDocument();

    const dd = field("Drawdown maximal");
    expect(dd).toHaveValue("0,15");
    expect(dd).toHaveAccessibleDescription(/Défaut : 0,15 \(15 %\) ; bornes de 0,01 à 0,9/);
    expect(field("Taille de la population")).toHaveValue("5000");
    expect(field("Taille de la population")).toHaveAccessibleDescription(
      /Défaut : 5\s000 agents ; bornes de 50 à 10\s000/,
    );
    expect(field("Promotions par lignée")).toHaveValue("2");
    expect(field("Multiplicateur des régimes")).toHaveValue("0,5");
    expect(field("Exiger plusieurs régimes")).toBeChecked();
    expect(field("Exiger plusieurs régimes")).toHaveAccessibleDescription(/Défaut : oui/);

    expect(screen.getByRole("button", { name: "Enregistrer" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Revenir aux défauts/ })).toBeDisabled();
  });

  it("affiche la version active, sa note et le prochain run", async () => {
    mockApi({ "/arena/settings": ARENA_SETTINGS_V3 });
    render();
    expect(await screen.findByText("Version 3")).toBeInTheDocument();
    expect(
      screen.getByText(/enregistrée le 02\/11\/2026 08:30 UTC : essai population/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Prochain run nocturne : 03\/11\/2026 02:15 UTC/)).toBeInTheDocument();
    expect(screen.queryByText("valeurs par défaut")).not.toBeInTheDocument();
    expect(field("Taille de la population")).toHaveValue("2000");
    expect(screen.getByRole("button", { name: /Revenir aux défauts/ })).toBeEnabled();
  });

  it("valide cote client avec les bornes du backend", async () => {
    mockApi({ "/arena/settings": ARENA_SETTINGS_EMPTY });
    render();
    await screen.findByText("Aucune version enregistrée");

    fireEvent.change(field("Drawdown maximal"), { target: { value: "2" } });
    expect(screen.getByText("Maximum 0,9.")).toBeInTheDocument();
    expect(field("Drawdown maximal")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("1 valeur à corriger");
    expect(screen.getByRole("button", { name: "Enregistrer" })).toBeDisabled();

    fireEvent.change(field("Trades minimum"), { target: { value: "12,5" } });
    expect(screen.getByText("Nombre entier attendu.")).toBeInTheDocument();
    fireEvent.change(field("Trades minimum"), { target: { value: "abc" } });
    expect(screen.getByText("Nombre attendu.")).toBeInTheDocument();
    fireEvent.change(field("Blocs de la probabilité de surapprentissage"), {
      target: { value: "9" },
    });
    expect(screen.getByText("Nombre pair attendu.")).toBeInTheDocument();
    fireEvent.change(field("Score de mutation"), { target: { value: "0,6" } });
    expect(screen.getByText("Doit rester au plus égal au score de promotion.")).toBeInTheDocument();
    fireEvent.change(field("Top de la passe fine"), { target: { value: "6000" } });
    expect(
      screen.getByText("Ne peut pas dépasser la taille de la population."),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("5 valeurs à corriger");

    fireEvent.click(screen.getByRole("button", { name: "Annuler les modifications" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(field("Drawdown maximal")).toHaveValue("0,15");
  });

  it("refuse des poids tous nuls", async () => {
    mockApi({ "/arena/settings": ARENA_SETTINGS_EMPTY });
    render();
    await screen.findByText("Aucune version enregistrée");
    for (const label of [
      "Sharpe déflaté",
      "Sharpe hors échantillon",
      "Sharpe en retirant une fenêtre",
      "Robustesse aux voisins",
      "Tenue par régime",
      "Fenêtres gagnantes",
    ]) {
      fireEvent.change(field(label), { target: { value: "0" } });
    }
    expect(screen.getByText("Au moins un poids du score doit être non nul.")).toBeInTheDocument();
  });

  it("enregistre apres confirmation seulement les champs modifies", async () => {
    const saved = settingsWith(ARENA_SETTINGS_EMPTY, {
      version: 1,
      created_at: "2026-11-02T09:00:00Z",
      note: "moins de DSR",
      is_default: false,
    });
    saved.judge.min_trades = 80;
    saved.judge.weights.dsr = 0.2;
    const fetchMock = mockApi({
      "GET /arena/settings": ARENA_SETTINGS_EMPTY,
      "PUT /arena/settings": saved,
    });
    render();
    await screen.findByText("Aucune version enregistrée");

    fireEvent.change(field("Trades minimum"), { target: { value: "80" } });
    fireEvent.change(field("Sharpe déflaté"), { target: { value: "0,2" } });
    expect(screen.getAllByText("modifié")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    const dialog = screen.getByRole("dialog", { name: /nouvelle version des réglages/ });
    const d = within(dialog);
    expect(d.getByText(/2 réglages modifiés/)).toBeInTheDocument();
    expect(d.getByText(/La version 1 s'appliquera/)).toBeInTheDocument();
    const list = d.getByRole("list", { name: "Modifications" });
    expect(list).toHaveTextContent("Trades minimum50 trades → 80 trades");
    expect(list).toHaveTextContent("Sharpe déflaté0,3 → 0,2");
    // baisser le poids du DSR assouplit un garde-fou ; relever les trades minimum non
    expect(d.getAllByText("assouplit un garde-fou")).toHaveLength(1);
    expect(d.getByText(/risque de\s+promouvoir des agents chanceux augmente/)).toBeInTheDocument();
    fireEvent.change(d.getByLabelText("Note (facultative)"), { target: { value: "moins de DSR" } });
    fireEvent.click(d.getByRole("button", { name: "Confirmer" }));

    expect(await screen.findByText("Version 1 enregistrée.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(bodyOf(fetchMock, "PUT")).toEqual({
      judge: { min_trades: 80, weights: { dsr: 0.2 } },
      note: "moins de DSR",
    });
    expect(await screen.findByText("Version 1")).toBeInTheDocument();
    expect(field("Trades minimum")).toHaveValue("80");
    expect(screen.queryByText("modifié")).not.toBeInTheDocument();
  });

  it("n'ouvre rien si la confirmation est annulee et montre l'erreur du backend", async () => {
    const fetchMock = mockApi({ "GET /arena/settings": ARENA_SETTINGS_EMPTY });
    render();
    await screen.findByText("Aucune version enregistrée");
    fireEvent.change(field("Taille de la population"), { target: { value: "2000" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByText("assouplit un garde-fou")).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirmer" }));
    expect(await within(dialog).findByText("not found")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("revient aux valeurs par defaut apres confirmation", async () => {
    const fetchMock = mockApi({
      "GET /arena/settings": ARENA_SETTINGS_V3,
      "POST /arena/settings/reset": settingsWith(ARENA_SETTINGS_EMPTY, {
        version: 4,
        created_at: "2026-11-02T10:00:00Z",
        note: "valeurs par defaut",
      }),
    });
    render();
    await screen.findByText("Version 3");
    fireEvent.click(screen.getByRole("button", { name: /Revenir aux défauts/ }));
    const dialog = screen.getByRole("dialog", { name: "Revenir aux valeurs par défaut" });
    expect(within(dialog).getByText(/nouvelle version/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Revenir aux défauts" }));
    expect(
      await screen.findByText("Valeurs par défaut rétablies (version 4)."),
    ).toBeInTheDocument();
    await waitFor(() => expect(field("Taille de la population")).toHaveValue("5000"));
    expect(screen.getByText("Version 4")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true);
  });
});
