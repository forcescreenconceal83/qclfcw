// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import App from "@/App";
import {
  HEALTH_OK,
  mockApi,
  PORTFOLIO,
  renderWithProviders,
  REVOLUTX_OVERVIEW,
} from "@/test/mock-api";

const OVERVIEW_EUR = {
  ...REVOLUTX_OVERVIEW,
  payload: {
    ...REVOLUTX_OVERVIEW.payload!,
    cash: [
      { currency: "USD", qty: 1_000, value_usd: 1_000 },
      { currency: "EUR", qty: 37.39, value_usd: 43.19 },
    ],
  },
};

describe("WalletDialog", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("s'ouvre depuis la barre du haut et montre avoirs spot et cash en euros et dollars", async () => {
    mockApi({
      "/health": HEALTH_OK,
      "/portfolio": PORTFOLIO,
      "/pnl/daily": [],
      "/revolutx/overview": OVERVIEW_EUR,
    });
    renderWithProviders(<App />, { route: "/dashboard" });
    fireEvent.click(await screen.findByRole("button", { name: "Wallet Revolut X" }));
    const dialog = await screen.findByRole("dialog", { name: "Wallet Revolut X" });
    const cash = await within(dialog).findByRole("list", { name: "Cash par devise" });
    expect(within(cash).getByText(/37,39.*€/)).toBeInTheDocument();
    expect(within(cash).getAllByText(/1.000,00.*\$/).length).toBeGreaterThan(0);
    expect(within(dialog).getByText(/DOGE/)).toBeInTheDocument();
    expect(within(dialog).getByText("SOL")).toBeInTheDocument();
    expect(within(dialog).queryByText(/PnL|Profit|Argent réel/)).not.toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("invite a configurer le compte quand Revolut X n'est pas relie", async () => {
    mockApi({
      "/health": HEALTH_OK,
      "/portfolio": PORTFOLIO,
      "/pnl/daily": [],
      "/revolutx/overview": { ...REVOLUTX_OVERVIEW, configured: false, payload: null },
    });
    renderWithProviders(<App />, { route: "/dashboard" });
    fireEvent.click(await screen.findByRole("button", { name: "Wallet Revolut X" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/non configuré/)).toBeInTheDocument();
  });

  it("place Configuration dans la barre du haut et non dans la navigation", async () => {
    mockApi({ "/health": HEALTH_OK, "/portfolio": PORTFOLIO, "/pnl/daily": [] });
    renderWithProviders(<App />, { route: "/dashboard" });
    const nav = await screen.findByRole("navigation", { name: "Navigation principale" });
    expect(within(nav).queryByRole("link", { name: /Configuration/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Configuration" })).toHaveAttribute(
      "href",
      "/configuration",
    );
  });
});
