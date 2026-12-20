// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen } from "@testing-library/react";
import { BacktestsPage } from "./backtests";
import {
  BACKTEST_FREQTRADE,
  BACKTEST_FUNDING,
  mockApi,
  renderWithProviders,
} from "@/test/mock-api";

describe("BacktestsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le detail funding_arb avec la grille et la ligne meilleure", async () => {
    mockApi({
      "/backtests": [BACKTEST_FUNDING, BACKTEST_FREQTRADE],
      "/backtests/fa-2026-09-10": BACKTEST_FUNDING,
      "/backtests/ft-2026-09-09": BACKTEST_FREQTRADE,
    });
    renderWithProviders(<BacktestsPage />);

    expect(await screen.findByText("Rendement annualisé")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Sensibilité/ }));
    expect(
      screen.getByText("Grille de sensibilité (seuils d'entrée / sortie)"),
    ).toBeInTheDocument();
    const best = screen.getByText("meilleur").closest("tr");
    expect(best).toHaveAttribute("data-best", "true");
    expect(best).toHaveTextContent("12.0 %");
    expect(screen.getByRole("link", { name: /Ouvrir le rapport HTML/ })).toHaveAttribute(
      "href",
      "/api/backtests/fa-2026-09-10/report",
    );
    expect(screen.getByRole("link", { name: /Ouvrir le rapport HTML/ })).toHaveAttribute(
      "target",
      "_blank",
    );

    fireEvent.click(screen.getByRole("button", { name: /TrendFollow/ }));
    expect(await screen.findByText("rejeté")).toBeInTheDocument();
    expect(screen.getByText("1 / 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Walk-forward/ }));
    expect(await screen.findByText("Fenêtres walk-forward")).toBeInTheDocument();
  });

  it("affiche un etat vide", async () => {
    mockApi({ "/backtests": [] });
    renderWithProviders(<BacktestsPage />);
    expect(await screen.findByText(/Aucun backtest enregistré/)).toBeInTheDocument();
    expect(screen.getByText("make backtest")).toBeInTheDocument();
  });
});
