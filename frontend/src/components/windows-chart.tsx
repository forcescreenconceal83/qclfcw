// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { FreqtradeWindow } from "@/api/types";
import { THEME } from "@/lib/theme";

const STRATEGY_COLOR = THEME.primary;
const MARKET_COLOR = THEME.mutedForeground;

function fmtAxisPct(v: number) {
  return `${v.toFixed(0)} %`;
}

function fmtTooltip(value: number | string | ReadonlyArray<number | string>) {
  return typeof value === "number" ? `${value.toFixed(2)} %` : String(value);
}

/** Profit OOS par fenetre walk-forward face a la variation du marche sur la meme fenetre. */
export function WindowsChart({ windows }: { windows: FreqtradeWindow[] }) {
  const data = windows.map((w, i) => ({
    name: `F${i + 1}`,
    strategy: w.profit_total * 100,
    market: w.market_change * 100,
  }));
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 0 }} barGap={2}>
          <CartesianGrid stroke={THEME.border} strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="name"
            stroke={THEME.mutedForeground}
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={false}
          />
          <YAxis
            stroke={THEME.mutedForeground}
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            tickFormatter={fmtAxisPct}
            width={56}
          />
          <ReferenceLine y={0} stroke={THEME.mutedForeground} />
          <Tooltip
            formatter={fmtTooltip}
            cursor={{ fill: THEME.muted }}
            contentStyle={{
              background: THEME.card,
              border: `1px solid ${THEME.border}`,
              borderRadius: 6,
              fontSize: 12,
            }}
            labelStyle={{ color: THEME.mutedForeground }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar
            dataKey="strategy"
            name="Stratégie (OOS)"
            fill={STRATEGY_COLOR}
            isAnimationActive={false}
          />
          <Bar
            dataKey="market"
            name="Marché (hold)"
            fill={MARKET_COLOR}
            isAnimationActive={false}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
