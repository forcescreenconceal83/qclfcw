// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import {
  backtestMessage,
  componentLabel,
  fmtScore,
  recommendationTitle,
  clampPct,
  scaledAmount,
  sliceRange,
} from "./revolutx";

describe("revolutx helpers", () => {
  it("formule une recommandation simple", () => {
    expect(recommendationTitle({ action: "sell", amount_usd: 120, asset: "SOL" })).toMatch(
      /^Vendre 120,00.*de SOL$/,
    );
    expect(recommendationTitle({ action: "buy", amount_usd: 250.5, asset: "BTC" })).toMatch(
      /^Acheter 250,50.*de BTC$/,
    );
  });

  it("libelle les signaux et le score", () => {
    expect(componentLabel(1).text).toBe("haussier");
    expect(componentLabel(-1).variant).toBe("negative");
    expect(componentLabel(0).text).toBe("neutre");
    expect(fmtScore(0.6667)).toBe("+0,67");
    expect(fmtScore(null)).toBe("-");
  });

  it("donne un verdict honnete", () => {
    const msg = backtestMessage({
      run_id: "r",
      verdict: "defensive",
      start: "2024-12-23",
      end: "2026-09-12",
      total_return: -0.19,
      annualized_return: -0.11,
      sharpe: 0,
      max_drawdown: -0.46,
      benchmarks: {
        basket: { total_return: -0.6, annualized_return: -0.4, sharpe: -0.4, max_drawdown: -0.74 },
      },
    });
    expect(msg.tone).toBe("warning");
    expect(msg.body).toContain("-19.0 %");
    expect(msg.body).toContain("pas d'espérance positive");
    expect(backtestMessage(null).title).toBe("Règles non backtestées");
  });

  it("tronque la periode sans recalculer le cumul", () => {
    const rows = Array.from({ length: 100 }, (_, i) => ({
      date: `d${i}`,
      profit_usd: 1,
      cumulative_usd: i + 1,
      realized_usd: 0,
      fees_usd: 0,
      book_value_usd: 0,
    }));
    const last30 = sliceRange(rows, "30");
    expect(last30).toHaveLength(30);
    expect(last30[0].cumulative_usd).toBe(71);
    expect(sliceRange(rows, "all")).toHaveLength(100);
  });

  it("calcule la part d'une recommandation au centime", () => {
    expect(scaledAmount(1000, 50)).toBe(500);
    expect(scaledAmount(1018.99, 45)).toBe(458.55);
    expect(clampPct(0)).toBe(1);
    expect(clampPct(140)).toBe(100);
    expect(clampPct(Number.NaN)).toBe(100);
  });
});
