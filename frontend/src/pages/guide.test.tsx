// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { GuidePage } from "./guide";
import { mockApi, renderWithProviders } from "@/test/mock-api";

function GuideRoutes() {
  return (
    <Routes>
      <Route path="/guide" element={<GuidePage />} />
      <Route path="/guide/:slug" element={<GuidePage />} />
    </Routes>
  );
}

describe("GuidePage", () => {
  it("affiche la vue d'ensemble et navigue vers un chapitre", () => {
    mockApi({});
    renderWithProviders(<GuideRoutes />, { route: "/guide" });
    expect(screen.getByRole("heading", { level: 3, name: "Vue d'ensemble" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "Comptes, cles et wallets" }));
    expect(
      screen.getByRole("heading", { level: 3, name: "Comptes, cles et wallets" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Bybit/).length).toBeGreaterThan(0);
  });
  it("le chapitre glossaire liste les termes", () => {
    mockApi({});
    renderWithProviders(<GuideRoutes />, { route: "/guide/glossaire" });
    expect(screen.getByRole("heading", { level: 3, name: "Glossaire" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Kill switch/ }));
    expect(screen.getByText(/declenche automatiquement/)).toBeInTheDocument();
  });
  it("le chapitre AI Arena explique le juge, les resultats et l'etage 3 bloque", () => {
    mockApi({});
    renderWithProviders(<GuideRoutes />, { route: "/guide" });
    fireEvent.click(screen.getByRole("link", { name: "AI Arena : l'arène d'agents" }));
    expect(
      screen.getByRole("heading", { level: 3, name: "AI Arena : l'arène d'agents" }),
    ).toBeInTheDocument();
    for (const name of [
      "1. Le principe",
      "2. Les modèles pré-entraînés",
      "3. Le génome",
      "4. Le juge",
      "5. L'AI-Engine",
      "6. Le rôle de chaque page",
      "9. Les résultats à ce jour (2026-11-02)",
      "10. Ce qui reste bloqué",
    ]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    expect(
      screen.getAllByText(/aucun agent ne bat durablement BTC conservé/).length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText(/Aucun modèle n'a d'apport démontré/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Ce que l'AI-Engine ne fait jamais/)).toBeInTheDocument();
    expect(screen.getAllByText(/signature d'ADR-031/).length).toBeGreaterThan(0);
  });
});
