// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { PositionDetailPage } from "./position-detail";
import { mockApi, POSITION_DETAIL, renderWithProviders } from "@/test/mock-api";
import { realizedAnnualized } from "@/lib/pnl";

function renderDetail(id: number) {
  return renderWithProviders(
    <Routes>
      <Route path="/positions/:id" element={<PositionDetailPage />} />
    </Routes>,
    { route: `/positions/${id}` },
  );
}

describe("PositionDetailPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("rend les inputs quand explanation_text est nul", async () => {
    mockApi({ "/positions/8": POSITION_DETAIL });
    renderDetail(8);
    expect(await screen.findByText("Pourquoi ouverte")).toBeInTheDocument();
    expect(screen.getByText("funding_arb_entry")).toBeInTheDocument();
    expect(screen.getByText("funding_high")).toBeInTheDocument();
    expect(screen.getByText("net_annualized")).toBeInTheDocument();
    expect(screen.getAllByText("25.00 %").length).toBeGreaterThan(0);
    expect(screen.getByText("Paramètres de stratégie")).toBeInTheDocument();
    expect(screen.getByText("Le funding est passe sous le seuil de sortie.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Chronologie/ }));
    expect(screen.getByText("Ouverture SOL/USDT")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Ordres/ }));
    expect(screen.getByText("spot")).toBeInTheDocument();
  });

  it("affiche le texte LLM quand il existe", async () => {
    mockApi({
      "/positions/8": { ...POSITION_DETAIL, explanation_text: "Funding eleve et stable." },
    });
    renderDetail(8);
    expect(await screen.findByText("Funding eleve et stable.")).toBeInTheDocument();
    expect(screen.queryByText("funding_arb_entry")).not.toBeInTheDocument();
  });
});

describe("realizedAnnualized", () => {
  it("annualise le rendement sur la duree de detention", () => {
    // 1 % sur 4 jours -> 1 % * 365 / 4
    const r = realizedAnnualized(20, 2000, "2026-09-01T00:00:00Z", "2026-09-05T00:00:00Z");
    expect(r).toBeCloseTo(0.01 * (365 / 4), 6);
  });
  it("retourne null si non calculable", () => {
    expect(realizedAnnualized(1, 0, "2026-09-01T00:00:00Z", "2026-09-05T00:00:00Z")).toBeNull();
    expect(realizedAnnualized(1, 100, "2026-09-05T00:00:00Z", "2026-09-05T00:00:00Z")).toBeNull();
  });
});
