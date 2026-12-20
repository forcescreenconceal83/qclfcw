// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { screen, within } from "@testing-library/react";
import { ArenaModelsPage } from "@/pages/arena/models";
import { mockApi, renderWithProviders } from "@/test/mock-api";
import {
  ARENA_MODELS,
  ARENA_MODEL_CHRONOS,
  ARENA_MODEL_KRONOS,
  ARENA_MODEL_UNKNOWN,
} from "@/test/arena-fixtures";

async function card(name: string) {
  return screen.findByRole("article", { name });
}

describe("ArenaModelsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche une carte par modele avec le bandeau d'introduction", async () => {
    mockApi({ "/arena/models": ARENA_MODELS });
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    expect(await screen.findAllByRole("article")).toHaveLength(4);
    expect(screen.getByText(/pas entraînés par nous/)).toBeInTheDocument();
    expect(screen.getByText(/doit prouver son apport/)).toBeInTheDocument();
    expect(screen.getByText(/Règle anti-triche/)).toBeInTheDocument();
    expect(screen.queryByText("Aucun poids de modèle disponible")).not.toBeInTheDocument();
  });

  it("detaille un modele actif avec sa preuve d'apport", async () => {
    mockApi({ "/arena/models": ARENA_MODELS });
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    const kronos = await card("Kronos-mini");
    const k = within(kronos);
    expect(k.getByText("actif")).toHaveClass("text-positive");
    expect(k.getByText("Kronos")).toBeInTheDocument();
    expect(k.getByText("prévision")).toBeInTheDocument();
    const link = k.getByRole("link", { name: /NeoQuasar\/Kronos-mini/ });
    expect(link).toHaveAttribute("href", ARENA_MODEL_KRONOS.url);
    expect(link).toHaveAttribute("target", "_blank");
    expect(k.getByText("MIT")).toBeInTheDocument();
    expect(k.getByText("a1b2c3d")).toBeInTheDocument();

    expect(k.getByText("01/07/2025 13:30 UTC")).toBeInTheDocument();
    expect(k.getByText("borne supérieure (date de publication des poids)")).toBeInTheDocument();
    expect(
      k.getByText(/Prévisions utilisées seulement après le 01\/07\/2025 13:30 UTC/),
    ).toBeInTheDocument();
    expect(k.getByText("Source de la date")).toBeInTheDocument();
    expect(k.getByText(/Commit des poids model\.safetensors/)).toBeInTheDocument();

    expect(k.getByText("prêts")).toBeInTheDocument();
    expect(kronos).toHaveTextContent(/103\s599/);
    expect(k.getByText("3 paires")).toBeInTheDocument();
    expect(kronos).toHaveTextContent("du 07/11/2025 au 02/11/2026");

    expect(k.getByText("+0,12")).toHaveClass("text-positive");
    expect(k.getByText("+1,25 %")).toHaveClass("text-positive");
    expect(k.getByText("6")).toBeInTheDocument();
    expect(k.getByText("-0,05")).toHaveClass("text-negative");
    expect(k.queryByText(/pas encore mesurée/)).not.toBeInTheDocument();
  });

  it("indique que l'apport n'est pas mesure sans champ uplift", async () => {
    mockApi({ "/arena/models": [ARENA_MODEL_CHRONOS] });
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    const chronos = within(await card("chronos-bolt-tiny"));
    expect(chronos.getByText("candidat")).toHaveClass("bg-muted");
    expect(chronos.getByText("pas encore mesurée (lot 10.8)")).toBeInTheDocument();
    // date sans fuseau lue en UTC, minuit omis
    expect(chronos.getByText("01/07/2024")).toBeInTheDocument();
    expect(chronos.getByText("documentée")).toBeInTheDocument();
    expect(chronos.getByText("20 paires")).toBeInTheDocument();
  });

  it("limite a l'etage 2 un modele a date inconnue", async () => {
    mockApi({ "/arena/models": [ARENA_MODEL_UNKNOWN] });
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    const unknown = within(await card("mystery-model"));
    expect(unknown.getByText("inconnue, limité à l'étage 2")).toBeInTheDocument();
    expect(unknown.getByText(/jamais évalué sur l'historique/)).toBeInTheDocument();
    expect(unknown.getByText(/Étage 2 : Fake Engine/)).toBeInTheDocument();
    expect(unknown.getByText("absents")).toBeInTheDocument();
    expect(unknown.getByText("aucune")).toBeInTheDocument();
    expect(unknown.getByText("pas encore mesurée (lot 10.8)")).toBeInTheDocument();
    // aucun modele n'a de poids : rappel de la commande
    expect(screen.getByText("Aucun poids de modèle disponible")).toBeInTheDocument();
    expect(screen.getByText(/scripts\/arena_models_pull\.py/)).toBeInTheDocument();
  });

  it("montre un modele retire en rouge avec un apport negatif", async () => {
    mockApi({ "/arena/models": ARENA_MODELS });
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    const retired = await card("cryptobert");
    const r = within(retired);
    expect(r.getByText("retiré")).toHaveClass("text-negative");
    expect(r.getByText("sentiment")).toBeInTheDocument();
    expect(r.getByText("Points de sentiment")).toBeInTheDocument();
    expect(r.getByText("21 actifs")).toBeInTheDocument();
    expect(r.getByText("-0,08")).toHaveClass("text-negative");
    expect(r.getByText("-0,40 %")).toHaveClass("text-negative");
  });

  it("affiche l'etat vide avec la marche a suivre", async () => {
    mockApi({ "/arena/models": [] });
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    expect(await screen.findByText("Aucun modèle disponible")).toBeInTheDocument();
    expect(screen.getByText(/reconstruisez l'image Docker/)).toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("affiche le chargement puis l'erreur", async () => {
    mockApi({});
    renderWithProviders(<ArenaModelsPage />, { route: "/arena/modeles" });
    expect(screen.getByRole("status")).toHaveTextContent("Chargement des modèles");
    expect(await screen.findByText(/Erreur : not found/)).toBeInTheDocument();
  });
});
