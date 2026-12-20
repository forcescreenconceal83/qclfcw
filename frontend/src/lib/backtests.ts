// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { BacktestOut, FreqtradeWindow, FundingArbGridRow } from "@/api/types";

/** Lecture typee des metriques JSON libres d'un backtest. Tolerante aux cles absentes. */

export function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function str(v: unknown): string {
  return typeof v === "string" ? v : "";
}

function obj(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}

export interface FundingArbMetrics {
  initial_capital: number | null;
  final_equity: number | null;
  total_return: number | null;
  annualized_return: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  volatility: number | null;
  days: number | null;
  rotations: number | null;
  trades_closed: number | null;
  win_rate: number | null;
  avg_hold_days: number | null;
  total_funding: number | null;
  total_fees: number | null;
  total_basis: number | null;
  btc_hold_return: number | null;
  btc_hold_annualized: number | null;
  btc_hold_sharpe: number | null;
  btc_hold_max_drawdown: number | null;
  grid: FundingArbGridRow[];
}

export function readFundingArb(metrics: Record<string, unknown>): FundingArbMetrics {
  const grid = Array.isArray(metrics.grid)
    ? metrics.grid.map((row): FundingArbGridRow => {
        const r = obj(row);
        return {
          entry: num(r.entry) ?? 0,
          exit: num(r.exit) ?? 0,
          annualized_return: num(r.annualized_return) ?? 0,
          sharpe: num(r.sharpe) ?? 0,
          max_drawdown: num(r.max_drawdown) ?? 0,
          rotations: num(r.rotations) ?? 0,
          total_funding: num(r.total_funding) ?? 0,
          total_fees: num(r.total_fees) ?? 0,
          exposure_pct: num(r.exposure_pct) ?? 0,
          best: r.best === true,
        };
      })
    : [];
  return {
    initial_capital: num(metrics.initial_capital),
    final_equity: num(metrics.final_equity),
    total_return: num(metrics.total_return),
    annualized_return: num(metrics.annualized_return),
    sharpe: num(metrics.sharpe),
    max_drawdown: num(metrics.max_drawdown),
    volatility: num(metrics.volatility),
    days: num(metrics.days),
    rotations: num(metrics.rotations),
    trades_closed: num(metrics.trades_closed),
    win_rate: num(metrics.win_rate),
    avg_hold_days: num(metrics.avg_hold_days),
    total_funding: num(metrics.total_funding),
    total_fees: num(metrics.total_fees),
    total_basis: num(metrics.total_basis),
    btc_hold_return: num(metrics.btc_hold_return),
    btc_hold_annualized: num(metrics.btc_hold_annualized),
    btc_hold_sharpe: num(metrics.btc_hold_sharpe),
    btc_hold_max_drawdown: num(metrics.btc_hold_max_drawdown),
    grid,
  };
}

export interface FreqtradeMetrics {
  strategy: string;
  window_count: number;
  train_months: number | null;
  test_months: number | null;
  epochs: number | null;
  oos_total_return: number | null;
  oos_annualized: number | null;
  oos_sharpe_mean: number | null;
  oos_sharpe_median: number | null;
  oos_max_drawdown: number | null;
  oos_trades: number | null;
  windows_positive: number | null;
  market_hold_return: number | null;
  beats_hold: boolean | null;
  verdict: "candidate" | "rejected" | null;
  windows: FreqtradeWindow[];
}

/**
 * Le contrat expose `windows` a la fois comme nombre et comme liste ; on accepte les deux :
 * si `windows` est une liste, le nombre est sa longueur ; sinon la liste est cherchee
 * dans `windows_detail` ou `window_results`.
 */
export function readFreqtrade(metrics: Record<string, unknown>): FreqtradeMetrics {
  const rawList = Array.isArray(metrics.windows)
    ? metrics.windows
    : Array.isArray(metrics.windows_detail)
      ? metrics.windows_detail
      : Array.isArray(metrics.window_results)
        ? metrics.window_results
        : [];
  const windows = rawList.map((w): FreqtradeWindow => {
    const r = obj(w);
    return {
      train: str(r.train),
      test: str(r.test),
      trades: num(r.trades) ?? 0,
      profit_total: num(r.profit_total) ?? 0,
      sharpe: num(r.sharpe) ?? 0,
      max_drawdown: num(r.max_drawdown) ?? 0,
      winrate: num(r.winrate) ?? 0,
      market_change: num(r.market_change) ?? 0,
      params: obj(r.params),
    };
  });
  const verdict =
    metrics.verdict === "candidate" || metrics.verdict === "rejected" ? metrics.verdict : null;
  return {
    strategy: str(metrics.strategy),
    window_count: num(metrics.windows) ?? windows.length,
    train_months: num(metrics.train_months),
    test_months: num(metrics.test_months),
    epochs: num(metrics.epochs),
    oos_total_return: num(metrics.oos_total_return),
    oos_annualized: num(metrics.oos_annualized),
    oos_sharpe_mean: num(metrics.oos_sharpe_mean),
    oos_sharpe_median: num(metrics.oos_sharpe_median),
    oos_max_drawdown: num(metrics.oos_max_drawdown),
    oos_trades: num(metrics.oos_trades),
    windows_positive: num(metrics.windows_positive),
    market_hold_return: num(metrics.market_hold_return),
    beats_hold: typeof metrics.beats_hold === "boolean" ? metrics.beats_hold : null,
    verdict,
    windows,
  };
}

/** Metrique cle affichee dans la liste des runs. */
export function keyMetric(run: BacktestOut): { label: string; value: number | null } {
  if (run.engine === "freqtrade") {
    return { label: "OOS annualisé", value: num(run.metrics.oos_annualized) };
  }
  return { label: "Annualisé", value: num(run.metrics.annualized_return) };
}
