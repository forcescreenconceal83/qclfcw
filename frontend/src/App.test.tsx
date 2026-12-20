// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { render, screen } from "@testing-library/react";
import { BackendStatus } from "./components/backend-status";

describe("BackendStatus", () => {
  it("affiche hors ligne en cas d'erreur", () => {
    render(<BackendStatus error loading={false} />);
    expect(screen.getByText(/hors ligne/)).toBeInTheDocument();
  });
  it("affiche le mode paper", () => {
    render(
      <BackendStatus
        error={false}
        loading={false}
        health={{
          status: "ok",
          mode: "paper",
          live_trading_env: false,
          exchange: "bybit",
          db: "ok",
        }}
      />,
    );
    expect(screen.getByText("paper")).toBeInTheDocument();
  });
});
