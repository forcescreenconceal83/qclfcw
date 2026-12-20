// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useMemo } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { PnlDailyOut } from "@/api/types";
import { BTC_KEY, pivotEquity } from "@/lib/equity";
import { EmptyState } from "@/components/format";
import { fmtUsd } from "@/lib/utils";
import { SERIES_COLORS, THEME } from "@/lib/theme";

const BTC_COLOR = THEME.mutedForeground;
function fmtAxisUsd(v: number) {
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency: "USD",
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(v);
}

function fmtTooltip(value: number | string | ReadonlyArray<number | string>) {
  return typeof value === "number" ? fmtUsd(value) : String(value);
}

export function EquityChart({ rows }: { rows: PnlDailyOut[] }) {
  const { data, engines } = useMemo(() => pivotEquity(rows), [rows]);
  if (data.length === 0) return <EmptyState>Aucune donnée de PnL pour l'instant.</EmptyState>;
  const hasBtc = data.some((d) => typeof d[BTC_KEY] === "number");

  return (
    <div className="h-72 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
          <CartesianGrid stroke={THEME.border} strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="date"
            stroke={THEME.mutedForeground}
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            minTickGap={24}
          />
          <YAxis
            stroke={THEME.mutedForeground}
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            tickFormatter={fmtAxisUsd}
            width={64}
            domain={["auto", "auto"]}
          />
          <Tooltip
            formatter={fmtTooltip}
            contentStyle={{
              background: THEME.card,
              border: `1px solid ${THEME.border}`,
              borderRadius: 6,
              fontSize: 12,
            }}
            labelStyle={{ color: THEME.mutedForeground }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {engines.map((name, i) => (
            <Line
              key={name}
              type="monotone"
              dataKey={name}
              name={name}
              stroke={SERIES_COLORS[i % SERIES_COLORS.length]}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4 }}
              connectNulls
              isAnimationActive={false}
            />
          ))}
          {hasBtc && (
            <Line
              type="monotone"
              dataKey={BTC_KEY}
              name="BTC hold"
              stroke={BTC_COLOR}
              strokeWidth={2}
              strokeDasharray="6 4"
              dot={false}
              activeDot={{ r: 4 }}
              connectNulls
              isAnimationActive={false}
            />
          )}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
