// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { screen, waitFor } from "@testing-library/react";
import { DashboardPage } from "./dashboard";
import { mockApi, PNL_DAILY, PORTFOLIO, renderWithProviders } from "@/test/mock-api";

describe("DashboardPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche les KPI du portefeuille", async () => {
    mockApi({ "/portfolio": PORTFOLIO, "/pnl/daily": PNL_DAILY });
    renderWithProviders(<DashboardPage />);
    expect(await screen.findByText("Equity totale")).toBeInTheDocument();
    // fmtUsd fr-FR : 10 250,00 $US (espaces insecables)
    expect(screen.getByText(/10.250,00/)).toBeInTheDocument();
    expect(screen.getByText("PnL total")).toBeInTheDocument();
    const pnlTotal = screen.getByText(/^\+?250,00/);
    expect(pnlTotal).toHaveClass("text-positive");
    const pnlWeek = screen.getByText(/-30,00/);
    expect(pnlWeek).toHaveClass("text-negative");
    expect(screen.getByText("42.0 %")).toBeInTheDocument();
  });

  it("liste les moteurs avec leurs actions", async () => {
    const fetchMock = mockApi({
      "/portfolio": PORTFOLIO,
      "/pnl/daily": PNL_DAILY,
      "POST /engines/satellite/start": { status: "start_requested" },
    });
    renderWithProviders(<DashboardPage />, { route: "/dashboard?onglet=moteurs" });
    expect(await screen.findByText("core_paper")).toBeInTheDocument();
    expect(screen.getByText("running")).toBeInTheDocument();
    const startSatellite = screen.getByRole("button", { name: "Démarrer satellite" });
    expect(startSatellite).toBeEnabled();
    startSatellite.click();
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/engines/satellite/start",
        expect.objectContaining({ method: "POST" }),
      ),
    );
  });

  it("affiche un message quand il n'y a pas de PnL", async () => {
    mockApi({ "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<DashboardPage />);
    expect(await screen.findByText("Aucune donnée de PnL pour l'instant.")).toBeInTheDocument();
  });
});
