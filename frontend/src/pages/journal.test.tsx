// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import { JournalPage } from "./journal";
import {
  ENGINES,
  KILLSWITCH_OFF,
  LLM_CALL,
  mockApi,
  ORDER,
  renderWithProviders,
  RISK_EVENT,
} from "@/test/mock-api";

describe("JournalPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("affiche le kill switch, un evenement risk et bascule d'onglet", async () => {
    mockApi({
      "/risk/killswitch": KILLSWITCH_OFF,
      "/risk/events": [RISK_EVENT],
      "/journal/orders": [ORDER],
      "/journal/llm-calls": [LLM_CALL],
      "/engines": ENGINES,
    });
    renderWithProviders(<JournalPage />);

    expect(await screen.findByText("Inactif")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Activer le kill switch" })).toBeInTheDocument();

    const row = (await screen.findByText("daily_drawdown")).closest("tr") as HTMLElement;
    expect(within(row).getByText("warning")).toHaveClass("text-warning");
    expect(screen.getByText("drawdown:")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Ordres" }));
    expect(await screen.findByText("ETH/USDT")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "#7" })).toHaveAttribute("href", "/positions/7");

    fireEvent.click(screen.getByRole("tab", { name: "Appels agents" }));
    expect(await screen.findByText("veille")).toBeInTheDocument();
    expect(screen.getByText(/Coût total des appels listés/)).toHaveTextContent("0,0123");
  });

  it("active le kill switch avec une raison demandee via prompt", async () => {
    const fetchMock = mockApi({
      "/risk/killswitch": KILLSWITCH_OFF,
      "POST /risk/killswitch": { ...KILLSWITCH_OFF, active: true, reason: "test" },
      "/risk/events": [],
      "/engines": ENGINES,
    });
    vi.stubGlobal(
      "prompt",
      vi.fn(() => "test"),
    );
    renderWithProviders(<JournalPage />);
    expect(await screen.findByText("Inactif")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Activer le kill switch" }));
    await vi.waitFor(() => {
      const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
      expect(post).toBeDefined();
      expect(JSON.parse(String(post?.[1]?.body))).toEqual({
        active: true,
        reason: "test",
        by: "ui",
      });
    });
  });
});
