// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import { CandidatesPage } from "./candidates";
import {
  CANDIDATE_PENDING,
  CANDIDATE_SOURCED,
  CANDIDATE_STATS,
  mockApi,
  renderWithProviders,
} from "@/test/mock-api";

describe("CandidatesPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("affiche le pipeline, les pastilles de filtres et le bouton d'approbation", async () => {
    mockApi({
      "/candidates/stats": CANDIDATE_STATS,
      "/candidates": [CANDIDATE_PENDING, CANDIDATE_SOURCED],
    });
    renderWithProviders(<CandidatesPage />);

    const pipeline = await screen.findByRole("region", { name: "Pipeline satellite" });
    expect(within(pipeline).getByText("Sourcés")).toBeInTheDocument();
    expect(await within(pipeline).findByText("5")).toBeInTheDocument();
    expect(within(pipeline).getByText("En attente d'approbation")).toBeInTheDocument();

    const zap = (await screen.findByText("ZAP")).closest("tr") as HTMLElement;
    expect(within(zap).getAllByRole("img")).toHaveLength(6);
    expect(
      within(zap).getByLabelText(/Liquidité : 250 000 USD \(seuil 100 000 USD\)/),
    ).toHaveAttribute("data-state", "pass");
    expect(within(zap).getByText("74")).toBeInTheDocument();
    expect(within(zap).getByRole("button", { name: "Approuver" })).toBeInTheDocument();
    expect(within(zap).getByRole("button", { name: "Rejeter" })).toBeInTheDocument();

    const moon = screen.getByText("MOON").closest("tr") as HTMLElement;
    expect(within(moon).queryByRole("button", { name: "Approuver" })).not.toBeInTheDocument();
    expect(within(moon).getAllByLabelText("non évalué")).toHaveLength(6);

    fireEvent.click(zap);
    expect(await screen.findByText("Analyse LLM")).toBeInTheDocument();
    expect(screen.getByText("Concentration des detenteurs")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Voir le marché/ })).toHaveAttribute(
      "href",
      "https://dexscreener.com/base/0xpair",
    );
  });

  it("filtre par onglet et par tuile du pipeline", async () => {
    const fetchMock = mockApi({
      "/candidates/stats": CANDIDATE_STATS,
      "/candidates": [CANDIDATE_PENDING],
    });
    renderWithProviders(<CandidatesPage />, { route: "/candidats" });
    fireEvent.click(await screen.findByRole("tab", { name: /À approuver/ }));
    await vi.waitFor(() =>
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("status=pending_approval")),
      ).toBe(true),
    );
    const pipeline = screen.getByRole("region", { name: "Pipeline satellite" });
    fireEvent.click(within(pipeline).getByRole("button", { name: /Scorés/ }));
    expect(await screen.findByRole("tab", { name: "Scorés" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("approuve apres confirmation", async () => {
    const fetchMock = mockApi({
      "/candidates/stats": CANDIDATE_STATS,
      "/candidates": [CANDIDATE_PENDING],
      "POST /candidates/11/approve": { ...CANDIDATE_PENDING, status: "approved" },
    });
    vi.stubGlobal(
      "confirm",
      vi.fn(() => true),
    );
    renderWithProviders(<CandidatesPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Approuver" }));
    await vi.waitFor(() => {
      const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
      expect(post).toBeDefined();
      expect(String(post?.[0])).toContain("/candidates/11/approve");
      expect(JSON.parse(String(post?.[1]?.body))).toEqual({ by: "ui" });
    });
  });
});
