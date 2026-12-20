// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useMemo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ArenaEquityPointOut } from "@/api/arena";
import { EmptyState } from "@/components/format";
import { THEME } from "@/lib/theme";

function fmtDay(t: number): string {
  return new Date(t).toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" });
}

/** Variation depuis la base 1, en pourcentage signe. */
function fmtChange(v: number): string {
  const pct = (v - 1) * 100;
  return `${pct > 0 ? "+" : ""}${pct.toFixed(2)} %`;
}

/** Courbe d'equite d'un agent (base 1) : fenetres de test chainees, ou livre papier. */
export function AgentEquityChart({
  points,
  label = "Courbe d'équité",
  emptyText = "Pas de courbe d'équité pour cet agent.",
}: {
  points: ArenaEquityPointOut[];
  label?: string;
  emptyText?: string;
}) {
  const data = useMemo(
    () =>
      points
        .map((p) => ({ t: Date.parse(p.ts), equity: p.equity }))
        .filter((p) => !Number.isNaN(p.t)),
    [points],
  );
  if (data.length === 0) return <EmptyState>{emptyText}</EmptyState>;
  return (
    <div className="h-64 w-full" aria-label={label} role="img">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
          <CartesianGrid stroke={THEME.border} strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            tickFormatter={fmtDay}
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
            tickFormatter={fmtChange}
            width={64}
            domain={["auto", "auto"]}
          />
          <ReferenceLine y={1} stroke={THEME.mutedForeground} strokeDasharray="4 4" />
          <Tooltip
            formatter={(value) => (typeof value === "number" ? fmtChange(value) : String(value))}
            labelFormatter={(label) =>
              typeof label === "number"
                ? new Date(label).toLocaleString("fr-FR", {
                    dateStyle: "short",
                    timeStyle: "short",
                  })
                : String(label)
            }
            contentStyle={{
              background: THEME.card,
              border: `1px solid ${THEME.border}`,
              borderRadius: 6,
              fontSize: 12,
            }}
            labelStyle={{ color: THEME.mutedForeground }}
          />
          <Line
            type="monotone"
            dataKey="equity"
            name="Équité"
            stroke={THEME.primary}
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
