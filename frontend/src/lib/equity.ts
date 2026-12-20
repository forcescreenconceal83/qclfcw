// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { PnlDailyOut } from "@/api/types";

export const BTC_KEY = "btc_hold";
export const BTC_ENGINE = "core_paper";

export interface EquityPoint {
  date: string;
  [series: string]: number | string;
}

/** Pivote les lignes /pnl/daily en une ligne par date, une colonne par moteur plus la ref BTC. */
export function pivotEquity(rows: PnlDailyOut[]): { data: EquityPoint[]; engines: string[] } {
  const byDate = new Map<string, EquityPoint>();
  const engines = new Set<string>();
  for (const r of rows) {
    engines.add(r.engine);
    const point = byDate.get(r.date) ?? { date: r.date };
    point[r.engine] = r.equity;
    if (r.engine === BTC_ENGINE) point[BTC_KEY] = r.btc_hold_ref;
    byDate.set(r.date, point);
  }
  const data = [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
  return { data, engines: [...engines].sort() };
}
