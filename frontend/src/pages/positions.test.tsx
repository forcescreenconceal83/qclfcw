// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { PositionsPage } from "./positions";
import {
  ENGINES,
  mockApi,
  POSITION_CLOSED,
  POSITION_OPEN,
  renderWithProviders,
} from "@/test/mock-api";

describe("PositionsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche les lignes de positions avec PnL colore", async () => {
    mockApi({ "/engines": ENGINES, "/positions": [POSITION_OPEN, POSITION_CLOSED] });
    renderWithProviders(<PositionsPage />);
    expect(await screen.findByText("ETH/USDT")).toBeInTheDocument();
    expect(screen.getByText("SOL/USDT")).toBeInTheDocument();
    expect(screen.getByText("funding_low")).toBeInTheDocument();
    expect(screen.getByText(/12,34/)).toHaveClass("text-positive");
    expect(screen.getByText(/-5,50/)).toHaveClass("text-negative");
    expect(screen.getByText("ouverte")).toBeInTheDocument();
    expect(screen.getByText("fermee")).toBeInTheDocument();
  });

  it("navigue vers le detail au clic sur une ligne", async () => {
    mockApi({ "/engines": ENGINES, "/positions": [POSITION_OPEN] });
    renderWithProviders(
      <Routes>
        <Route path="/positions" element={<PositionsPage />} />
        <Route path="/positions/:id" element={<p>detail 7</p>} />
      </Routes>,
      { route: "/positions" },
    );
    (await screen.findByText("ETH/USDT")).click();
    await waitFor(() => expect(screen.getByText("detail 7")).toBeInTheDocument());
  });

  it("filtre par statut avec les onglets", async () => {
    const fetchMock = mockApi({ "/engines": ENGINES, "/positions": [POSITION_OPEN] });
    renderWithProviders(<PositionsPage />, { route: "/positions" });
    expect(await screen.findByText("ETH/USDT")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Ouvertes" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("status=open"))).toBe(true),
    );
  });

  it("affiche un etat vide", async () => {
    mockApi({ "/engines": ENGINES, "/positions": [] });
    renderWithProviders(<PositionsPage />);
    expect(await screen.findByText("Aucune position pour ces filtres.")).toBeInTheDocument();
  });
});
