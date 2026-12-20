// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useMemo, useState } from "react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { RevolutXProfitDay } from "@/api/types";
import { sliceRange, type ProfitRange } from "@/lib/revolutx";
import { EmptyState, PnlValue } from "@/components/format";
import { Button } from "@/components/ui/button";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { cn, fmtUsd } from "@/lib/utils";
import { THEME } from "@/lib/theme";

// Surface sombre : grille et axes recessifs, polarite gain / perte, cumul en bleu (distinct du vert de gain).
const GRID = THEME.border;
const AXIS = THEME.mutedForeground;
const ACCENT = THEME.info;
const GAIN = THEME.positive;
const LOSS = THEME.negative;

const RANGES: { id: ProfitRange; label: string }[] = [
  { id: "30", label: "30 jours" },
  { id: "90", label: "90 jours" },
  { id: "all", label: "Tout" },
];

function fmtAxis(v: number) {
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency: "USD",
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(v);
}

function fmtDay(iso: string) {
  const [, m, d] = iso.split("-");
  return `${d}/${m}`;
}

interface TipProps {
  active?: boolean;
  payload?: { payload: RevolutXProfitDay }[];
}

function DayTooltip({ active, payload }: TipProps) {
  const row = payload?.[0]?.payload;
  if (!active || !row) return null;
  return (
    <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-medium text-foreground">{row.date}</p>
      <p className="text-muted-foreground">
        Profit du jour <PnlValue value={row.profit_usd} />
      </p>
      <p className="text-muted-foreground">
        Cumulé <PnlValue value={row.cumulative_usd} />
      </p>
      {row.realized_usd !== 0 && (
        <p className="text-muted-foreground">
          dont réalisé <PnlValue value={row.realized_usd} />
        </p>
      )}
      <p className="text-muted-foreground">Positions {fmtUsd(row.book_value_usd)}</p>
    </div>
  );
}

const axisProps = {
  stroke: AXIS,
  tick: { fontSize: 11, fill: AXIS },
  tickLine: false,
  axisLine: false,
} as const;

export function ProfitChart({ rows }: { rows: RevolutXProfitDay[] }) {
  const [range, setRange] = useState<ProfitRange>("90");
  const [showTable, setShowTable] = useState(false);
  const data = useMemo(() => sliceRange(rows, range), [rows, range]);

  if (rows.length === 0) {
    return <EmptyState>Aucun ordre Revolut X : pas encore de profit de trading.</EmptyState>;
  }
  const last = data[data.length - 1];
  const periodProfit = data.reduce((sum, d) => sum + d.profit_usd, 0);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="group" aria-label="Période" className="flex gap-1">
          {RANGES.map((r) => (
            <Button
              key={r.id}
              size="sm"
              variant={range === r.id ? "default" : "outline"}
              onClick={() => setRange(r.id)}
              aria-pressed={range === r.id}
            >
              {r.label}
            </Button>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">
          Sur la période <PnlValue value={periodProfit} /> · cumul depuis le premier ordre{" "}
          <PnlValue value={last?.cumulative_usd} />
        </p>
      </div>

      <div>
        <p className="mb-1 text-xs font-medium text-muted-foreground">Profit cumulé</p>
        <div className="h-52 w-full" aria-label="Profit cumulé" role="img">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart
              data={data}
              syncId="profit"
              margin={{ top: 8, right: 12, left: 4, bottom: 0 }}
            >
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="date" tickFormatter={fmtDay} minTickGap={32} {...axisProps} />
              <YAxis tickFormatter={fmtAxis} width={64} domain={["auto", "auto"]} {...axisProps} />
              <ReferenceLine y={0} stroke={AXIS} strokeOpacity={0.5} />
              <Tooltip content={<DayTooltip />} cursor={{ stroke: AXIS, strokeWidth: 1 }} />
              <Area
                type="monotone"
                dataKey="cumulative_usd"
                stroke="none"
                fill={ACCENT}
                fillOpacity={0.1}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="cumulative_usd"
                stroke={ACCENT}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, stroke: THEME.card, strokeWidth: 2 }}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div>
        <p className="mb-1 text-xs font-medium text-muted-foreground">
          Profit jour par jour
          <span className="ml-2 inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm" style={{ background: GAIN }} aria-hidden="true" />
            gain
          </span>
          <span className="ml-2 inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm" style={{ background: LOSS }} aria-hidden="true" />
            perte
          </span>
        </p>
        <div className="h-40 w-full" aria-label="Profit jour par jour" role="img">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              syncId="profit"
              margin={{ top: 4, right: 12, left: 4, bottom: 0 }}
            >
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="date" tickFormatter={fmtDay} minTickGap={32} {...axisProps} />
              <YAxis tickFormatter={fmtAxis} width={64} {...axisProps} />
              <ReferenceLine y={0} stroke={AXIS} strokeOpacity={0.5} />
              <Tooltip content={<DayTooltip />} cursor={{ fill: GRID, fillOpacity: 0.5 }} />
              <Bar dataKey="profit_usd" maxBarSize={24} isAnimationActive={false}>
                {data.map((d) => (
                  <Cell key={d.date} fill={d.profit_usd >= 0 ? GAIN : LOSS} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div>
        <Button size="sm" variant="ghost" onClick={() => setShowTable((v) => !v)}>
          {showTable ? "Masquer le tableau" : "Voir le tableau jour par jour"}
        </Button>
        {showTable && (
          <div className={cn("mt-2 max-h-80 overflow-auto")}>
            <Table>
              <THead>
                <TR>
                  <TH>Date</TH>
                  <TH className="text-right">Profit du jour</TH>
                  <TH className="text-right">Cumulé</TH>
                  <TH className="text-right">dont réalisé</TH>
                  <TH className="text-right">Frais</TH>
                  <TH className="text-right">Positions</TH>
                </TR>
              </THead>
              <TBody>
                {[...data].reverse().map((d) => (
                  <TR key={d.date}>
                    <TD className="whitespace-nowrap">{d.date}</TD>
                    <TD className="text-right">
                      <PnlValue value={d.profit_usd} />
                    </TD>
                    <TD className="text-right">
                      <PnlValue value={d.cumulative_usd} />
                    </TD>
                    <TD className="text-right">
                      <PnlValue value={d.realized_usd} />
                    </TD>
                    <TD className="text-right tabular-nums">{fmtUsd(d.fees_usd)}</TD>
                    <TD className="text-right tabular-nums">{fmtUsd(d.book_value_usd)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
        )}
      </div>
    </div>
  );
}
