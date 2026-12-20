// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen } from "@testing-library/react";
import { PostmortemsPage } from "./postmortems";
import { mockApi, POSTMORTEM, renderWithProviders } from "@/test/mock-api";

describe("PostmortemsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("rend le markdown et le tableau d'hypotheses", async () => {
    mockApi({ "/postmortems": [POSTMORTEM], "/postmortems/1": POSTMORTEM });
    renderWithProviders(<PostmortemsPage />);

    expect(
      await screen.findByRole("heading", { name: "Post-mortem semaine 36", level: 3 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Resume", level: 4 })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Points d'attention", level: 5 }),
    ).toBeInTheDocument();
    expect(screen.getByText("+120 USD").tagName).toBe("STRONG");
    expect(screen.getByText("1,2 %").tagName).toBe("CODE");
    expect(screen.getByText("Deux rotations funding_arb")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Hypothèses/ }));

    expect(screen.getByText("entry_threshold")).toBeInTheDocument();
    expect(screen.getByText("oui")).toBeInTheDocument();
    expect(screen.getAllByText("non appliqué").length).toBeGreaterThan(0);
    expect(screen.getByText(/jamais appliquées automatiquement/)).toBeInTheDocument();
  });

  it("affiche l'erreur du backend a la generation", async () => {
    mockApi({ "/postmortems": [] });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "POST") {
          return {
            ok: false,
            status: 400,
            json: async () => ({ detail: "clé API absente" }),
            text: async () => JSON.stringify({ detail: "clé API absente" }),
          } as unknown as Response;
        }
        return {
          ok: true,
          status: 200,
          json: async () => [],
          text: async () => "[]",
        } as unknown as Response;
      }),
    );
    renderWithProviders(<PostmortemsPage />);
    expect(await screen.findByText(/Aucun post-mortem/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Générer le rapport de la semaine" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Erreur : clé API absente");
  });
});
