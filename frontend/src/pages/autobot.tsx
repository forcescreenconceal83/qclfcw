// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState } from "react";
import { AlertTriangle, Pause, Play, RefreshCw, Square } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  useAutobotAction,
  useAutobotAiViews,
  useAutobotDecisions,
  useAutobotEquity,
  useAutobotMethod,
  useAutobotOrders,
  useAutobotStatus,
} from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { AutobotStatus } from "@/api/types";
import { EmptyState, ErrorState, KpiTile, PnlValue } from "@/components/format";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { THEME } from "@/lib/theme";
import { cn, fmtDate, fmtPct, fmtUsd } from "@/lib/utils";

const TABS = ["pilotage", "decisions", "performance", "ia", "methode", "reglages"] as const;

const KIND_LABEL: Record<string, string> = {
  hourly: "horaire",
  stops: "stops",
  manual: "manuel",
};

const RULE_LABEL: Record<string, string> = {
  entry: "entrée",
  rebalance: "rééquilibrage",
  take_profit: "prise de profit",
  exit: "sortie",
  stop_loss: "stop loss",
  hard_stop: "stop dur",
  liquidation: "liquidation",
};

const STATUS_LABEL: Record<string, { label: string; variant: "positive" | "warning" | "outline" }> =
  {
    running: { label: "actif", variant: "positive" },
    paused: { label: "en pause", variant: "warning" },
    stopped: { label: "arrêté", variant: "outline" },
  };

function HonestWarning({ live = false }: { live?: boolean }) {
  return (
    <div
      role="note"
      className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
      <p>
        Aucune stratégie de la plateforme n'a démontré d'espérance positive et le backtest du bot
        n'en montre pas non plus. Le résultat attendu est proche du marché, moins les frais. Le
        profil courageux multiplie les ordres (coûts) et accepte des pertes profondes : n'y mettre
        que de l'argent que vous acceptez de perdre.{" "}
        {live
          ? "Mode réel : le bot envoie de vrais ordres sur Revolut X."
          : "Mode ombre : aucun ordre réel n'est envoyé."}
      </p>
    </div>
  );
}

function StartCard({ maxBudget }: { maxBudget: number }) {
  const [budget, setBudget] = useState("200");
  const action = useAutobotAction();
  const value = Number(budget.replace(",", "."));
  const valid = value > 0 && value <= maxBudget;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Démarrer en mode ombre</CardTitle>
        <p className="text-xs text-muted-foreground">
          Le bot prend ses décisions sur les prix réels de Revolut X avec un livre virtuel du
          budget, sans envoyer aucun ordre. Au moins 7 jours d'ombre sont exigés avant tout passage
          en réel, qui reste réservé au propriétaire (ADR-028).
        </p>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm">
          Budget (EUR, {maxBudget} au plus)
          <input
            type="number"
            min={1}
            max={maxBudget}
            value={budget}
            onChange={(e) => setBudget(e.target.value)}
            aria-label="Budget en euros"
            className="w-24 rounded-md border border-border bg-background px-2 py-1 text-right tabular-nums"
          />
        </label>
        <Button
          size="sm"
          disabled={!valid || action.isPending}
          onClick={() => action.mutate({ path: "/autobot/runs", body: { budget_eur: value } })}
        >
          <Play className="h-3.5 w-3.5" aria-hidden="true" /> Démarrer (ombre)
        </Button>
        {action.isError && (
          <p role="alert" className="text-xs text-negative">
            {apiErrorMessage(action.error)}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function StatusBar({ status }: { status: AutobotStatus }) {
  const run = status.run!;
  const action = useAutobotAction();
  const [confirmLiquidate, setConfirmLiquidate] = useState(false);
  const ia = status.books.find((b) => b.book === "ia");
  const sans = status.books.find((b) => b.book === "sans_ia");
  const st = STATUS_LABEL[run.status] ?? STATUS_LABEL.stopped;
  const floor = run.budget_usd * status.limits.pause_equity_fraction;
  const active = run.status !== "stopped";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={run.mode === "shadow" ? "warning" : "negative"}>
          {run.mode === "shadow" ? "OMBRE" : "RÉEL"}
        </Badge>
        <Badge variant={st.variant}>{st.label}</Badge>
        <span className="text-xs text-muted-foreground">
          run #{run.id} · {run.budget_eur.toFixed(2)} EUR ({fmtUsd(run.budget_usd)}) ·{" "}
          {run.shadow_days.toFixed(1)} j · dernier cycle {fmtDate(run.last_cycle_at)}
        </span>
        {active && (
          <div className="ml-auto flex flex-wrap gap-2">
            {run.status === "running" ? (
              <Button
                size="sm"
                variant="outline"
                onClick={() => action.mutate({ path: "/autobot/pause" })}
              >
                <Pause className="h-3.5 w-3.5" aria-hidden="true" /> Pause
              </Button>
            ) : (
              <Button
                size="sm"
                variant="outline"
                onClick={() => action.mutate({ path: "/autobot/resume" })}
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" /> Reprendre
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              disabled={action.isPending}
              onClick={() => action.mutate({ path: "/autobot/cycle" })}
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5", action.isPending && "animate-spin")}
                aria-hidden="true"
              />
              Cycle maintenant
            </Button>
            <Button size="sm" variant="destructive" onClick={() => setConfirmLiquidate(true)}>
              <Square className="h-3.5 w-3.5" aria-hidden="true" /> Tout vendre et arrêter
            </Button>
          </div>
        )}
      </div>
      {run.pause_reason && (
        <p role="alert" className="text-sm text-warning">
          {run.pause_reason}
        </p>
      )}
      {action.isError && (
        <p role="alert" className="text-sm text-negative">
          {apiErrorMessage(action.error)}
        </p>
      )}
      <section aria-label="Poche" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <KpiTile
          label="Equity (avec IA)"
          value={fmtUsd(ia?.equity_usd)}
          sub={<PnlValue value={ia?.pnl_usd ?? null} />}
        />
        <KpiTile
          label="Sans IA (contrefactuel)"
          value={fmtUsd(sans?.equity_usd)}
          sub={<PnlValue value={sans?.pnl_usd ?? null} />}
        />
        <KpiTile
          label="Apport de l'IA"
          value={
            <PnlValue
              value={
                ia && sans ? Math.round((ia.equity_usd - sans.equity_usd) * 100) / 100 + 0 : null
              }
            />
          }
          sub="avec IA moins sans IA"
        />
        <KpiTile
          label="Coupe-circuit"
          value={fmtUsd(floor)}
          sub={`pause des achats sous ${fmtPct(status.limits.pause_equity_fraction, 0)} du budget · frais ${fmtUsd(ia?.fees_usd)}`}
        />
      </section>
      {run.breakers.length > 0 && (
        <ul className="space-y-1 text-xs text-warning" aria-label="Coupe-circuits actifs">
          {run.breakers.map((b) => (
            <li key={b.kind}>! {b.reason}</li>
          ))}
        </ul>
      )}
      <Dialog
        open={confirmLiquidate}
        onClose={() => setConfirmLiquidate(false)}
        title="Tout vendre et arrêter"
      >
        <div className="space-y-3 text-sm">
          <p>
            Vend toutes les positions de la poche au prix actuel (simulé en mode ombre) et arrête le
            run. Irréversible.
          </p>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="outline" onClick={() => setConfirmLiquidate(false)}>
              Annuler
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={() => {
                action.mutate({ path: "/autobot/stop?liquidate=true" });
                setConfirmLiquidate(false);
              }}
            >
              Confirmer
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}

function PilotageTab({ status }: { status: AutobotStatus }) {
  const positions = status.positions.filter((p) => p.book === "ia");
  const orders = useAutobotOrders("ia");
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Positions (avec IA)</CardTitle>
          <p className="text-xs text-muted-foreground">
            Cycle complet à chaque clôture horaire, stops vérifiés toutes les 5 minutes.
          </p>
        </CardHeader>
        <CardContent className="px-0">
          {positions.length === 0 ? (
            <EmptyState>Aucune position.</EmptyState>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Actif</TH>
                  <TH className="text-right">Quantité</TH>
                  <TH className="text-right">Prix de revient</TH>
                  <TH className="text-right">Prises de profit</TH>
                  <TH>Ouverte</TH>
                </TR>
              </THead>
              <TBody>
                {positions.map((p) => (
                  <TR key={p.asset}>
                    <TD className="font-medium">{p.asset}</TD>
                    <TD className="text-right tabular-nums">{p.qty.toPrecision(6)}</TD>
                    <TD className="text-right tabular-nums">
                      {fmtUsd(p.avg_cost_usd, p.avg_cost_usd < 1 ? 6 : 2)}
                    </TD>
                    <TD className="text-right tabular-nums">{p.tp_done} / 2</TD>
                    <TD>{fmtDate(p.opened_at)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>
            {status.run?.mode === "live" ? "Ordres (réels, livre avec IA)" : "Ordres simulés"}
          </CardTitle>
        </CardHeader>
        <CardContent className="px-0">
          {orders.data && orders.data.length === 0 && <EmptyState>Aucun ordre.</EmptyState>}
          {orders.data && orders.data.length > 0 && (
            <Table>
              <THead>
                <TR>
                  <TH>Date</TH>
                  <TH>Sens</TH>
                  <TH>Actif</TH>
                  <TH className="text-right">Montant</TH>
                  <TH className="text-right">Frais</TH>
                  <TH>Règle</TH>
                  <TH>Statut</TH>
                  <TH className="text-right">PnL réalisé</TH>
                </TR>
              </THead>
              <TBody>
                {orders.data.slice(0, 50).map((o) => (
                  <TR key={o.id} title={o.reasons.join("\n")}>
                    <TD>{fmtDate(o.ts)}</TD>
                    <TD>{o.action === "buy" ? "achat" : "vente"}</TD>
                    <TD className="font-medium">{o.asset}</TD>
                    <TD className="text-right tabular-nums">{fmtUsd(o.amount_usd)}</TD>
                    <TD className="text-right tabular-nums">{fmtUsd(o.fee_usd)}</TD>
                    <TD>{RULE_LABEL[o.rule] ?? o.rule}</TD>
                    <TD title={o.error ?? undefined}>{o.mode === "live" ? o.status : "simulé"}</TD>
                    <TD className="text-right">
                      <PnlValue value={o.realized_pnl_usd} />
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function DecisionsTab() {
  const q = useAutobotDecisions();
  if (q.isPending) return <p className="text-sm text-muted-foreground">Chargement...</p>;
  if (q.isError) return <ErrorState error={q.error} />;
  if (q.data.length === 0) return <EmptyState>Aucun cycle pour l'instant.</EmptyState>;
  return (
    <ul className="space-y-2" aria-label="Cycles">
      {q.data.map((d) => {
        const ia = d.payload.books?.ia;
        const sans = d.payload.books?.sans_ia;
        return (
          <li key={d.id} className="rounded-md border border-border bg-background/40 p-3 text-sm">
            <details>
              <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                <span>{fmtDate(d.ts)}</span>
                <Badge variant="outline">{KIND_LABEL[d.kind] ?? d.kind}</Badge>
                {d.skipped ? (
                  <Badge variant="warning">cycle ignoré</Badge>
                ) : (
                  <span className="text-xs text-muted-foreground">{d.n_signals} ordre(s)</span>
                )}
                <span className="ml-auto text-xs tabular-nums text-muted-foreground">
                  avec IA {fmtUsd(d.equity_ia_usd)} · sans IA {fmtUsd(d.equity_sans_ia_usd)}
                </span>
              </summary>
              <div className="mt-2 space-y-2 text-xs">
                {(d.payload.breakers ?? []).map((b) => (
                  <p key={b.kind} className="text-warning">
                    ! {b.reason}
                  </p>
                ))}
                {ia && ia.signals.length > 0 && (
                  <ul className="space-y-0.5">
                    {ia.signals.map((s, i) => (
                      <li key={`${s.asset}-${i}`}>
                        {s.action === "buy" ? "Achat" : "Vente"} {s.asset} {fmtUsd(s.amount_usd)} (
                        {RULE_LABEL[s.rule] ?? s.rule}) : {s.reasons.join(" ; ")}
                      </li>
                    ))}
                  </ul>
                )}
                {sans && (
                  <p className="text-muted-foreground">
                    Sans IA : {sans.signals.length} ordre(s)
                    {sans.signals.length > 0 &&
                      ` (${sans.signals.map((s) => `${s.action === "buy" ? "+" : "-"}${s.asset}`).join(", ")})`}
                  </p>
                )}
                {ia && Object.keys(ia.scores).length > 0 && (
                  <div className="overflow-x-auto">
                    <Table>
                      <THead>
                        <TR>
                          <TH>Actif</TH>
                          <TH className="text-right">Quant</TH>
                          <TH className="text-right">IA</TH>
                          <TH className="text-right">Combiné</TH>
                          <TH className="text-right">Cible</TH>
                          <TH>Éligible</TH>
                        </TR>
                      </THead>
                      <TBody>
                        {Object.entries(ia.scores)
                          .sort((a, b) => (b[1].combined ?? -9) - (a[1].combined ?? -9))
                          .map(([asset, sc]) => (
                            <TR key={asset}>
                              <TD>{asset}</TD>
                              <TD className="text-right tabular-nums">{fmtScore(sc.quant)}</TD>
                              <TD className="text-right tabular-nums">{fmtScore(sc.ai)}</TD>
                              <TD className="text-right tabular-nums">{fmtScore(sc.combined)}</TD>
                              <TD className="text-right tabular-nums">
                                {ia.targets[asset] !== undefined
                                  ? fmtPct(ia.targets[asset], 1)
                                  : "-"}
                              </TD>
                              <TD>{sc.eligible ? "oui" : "non"}</TD>
                            </TR>
                          ))}
                      </TBody>
                    </Table>
                  </div>
                )}
              </div>
            </details>
          </li>
        );
      })}
    </ul>
  );
}

function fmtScore(v: number | null | undefined) {
  return v === null || v === undefined ? "-" : `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
}

function PerformanceTab({ budget }: { budget: number }) {
  const q = useAutobotEquity();
  if (q.isPending) return <p className="text-sm text-muted-foreground">Chargement...</p>;
  if (q.isError) return <ErrorState error={q.error} />;
  if (q.data.length < 2)
    return <EmptyState>Pas encore assez de cycles pour une courbe.</EmptyState>;
  const data = q.data.map((p) => ({ ...p, t: fmtDate(p.ts) }));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Equity de la poche : avec IA contre sans IA</CardTitle>
        <p className="text-xs text-muted-foreground">
          La différence entre les deux courbes est la seule mesure honnête de ce que l'IA apporte ou
          coûte (mêmes règles, IA neutre dans le contrefactuel). Frais et slippage inclus.
        </p>
      </CardHeader>
      <CardContent>
        <div className="h-72 w-full" role="img" aria-label="Courbes d'equity avec et sans IA">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
              <CartesianGrid stroke={THEME.border} strokeDasharray="2 4" vertical={false} />
              <XAxis
                dataKey="t"
                stroke={THEME.mutedForeground}
                tick={{ fontSize: 11 }}
                minTickGap={40}
              />
              <YAxis
                stroke={THEME.mutedForeground}
                tick={{ fontSize: 11 }}
                width={60}
                domain={["auto", "auto"]}
              />
              <ReferenceLine y={budget} stroke={THEME.mutedForeground} strokeDasharray="4 4" />
              <Tooltip
                contentStyle={{ background: THEME.card, border: `1px solid ${THEME.border}` }}
                formatter={(v) => (typeof v === "number" ? fmtUsd(v) : String(v))}
              />
              <Legend />
              <Line
                type="monotone"
                dataKey="ia"
                name="avec IA"
                stroke={THEME.primary}
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="sans_ia"
                name="sans IA"
                stroke={THEME.info}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}

function AiTab() {
  const q = useAutobotAiViews();
  const action = useAutobotAction();
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>
          Convictions de 0 à 100 produites toutes les 4 h par un agent IA (journalisé). Elles
          orientent le bot (40 % du score, poids jusqu'à x1,5) sans jamais fixer un ordre, et
          n'achètent jamais un actif sans signal quantitatif.
        </span>
        <Button
          size="sm"
          variant="outline"
          disabled={action.isPending}
          onClick={() => action.mutate({ path: "/autobot/ai-views/refresh" })}
        >
          Rafraîchir
        </Button>
      </div>
      {action.isError && (
        <p role="alert" className="text-xs text-negative">
          {apiErrorMessage(action.error)}
        </p>
      )}
      {q.data && q.data.length === 0 && <EmptyState>Aucune conviction récente.</EmptyState>}
      <div className="grid gap-3 md:grid-cols-2">
        {(q.data ?? []).map((v) => (
          <Card key={v.asset}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {v.asset}
                <Badge
                  variant={
                    v.conviction >= 60 ? "positive" : v.conviction <= 40 ? "negative" : "secondary"
                  }
                >
                  conviction {Math.round(v.conviction)}
                </Badge>
                <span className="text-xs font-normal text-muted-foreground">
                  {v.horizon} · {fmtDate(v.ts)}
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-1 text-sm">
              <p>{v.thesis}</p>
              {v.facts.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-muted-foreground">
                  {v.facts.map((f) => (
                    <li key={f.text}>
                      {f.text} {f.source && `(${f.source})`}
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

function MethodTab() {
  const q = useAutobotMethod();
  const bt = q.data?.backtest?.metrics;
  const wf = bt?.walk_forward;
  const rows: [string, string, string][] = [
    [
      "Conseiller spot : EMA 20/50, Donchian 55/20, régime EMA 100",
      "Cœur du score quantitatif",
      "Seule politique backtestée sur 2 ans (défensive)",
    ],
    [
      "Tendance horaire EMA 20/50",
      "Rotation dans le sens de la tendance",
      "Rejetée seule en horaire (ADR-012)",
    ],
    [
      "Opportunités spéculatives (ADR-023)",
      "Sous-poche de 20 à 40 %, part quantitative >= 35",
      "Non backtesté",
    ],
    [
      "Conviction IA et sentiment news",
      "40 % du score, poids jusqu'à x1,5, aucun veto",
      "Aucun historique : apport mesuré par le contrefactuel",
    ],
    [
      "Stops, prises de profit, coupe-circuits",
      "Stop dur -40 %, pause à -50 % du budget",
      "Profil courageux décidé par le propriétaire",
    ],
    [
      "Freqtrade, Hummingbot, funding arb",
      "Non utilisés",
      "Rejetés hors échantillon ou sans perpétuels sur Revolut X",
    ],
  ];
  return (
    <div className="space-y-4">
      <HonestWarning />
      <Card>
        <CardHeader>
          <CardTitle>Ce que le bot utilise</CardTitle>
        </CardHeader>
        <CardContent className="px-0">
          <Table>
            <THead>
              <TR>
                <TH>Brique</TH>
                <TH>Usage</TH>
                <TH>Pourquoi ce poids</TH>
              </TR>
            </THead>
            <TBody>
              {rows.map(([a, b, c]) => (
                <TR key={a}>
                  <TD className="font-medium">{a}</TD>
                  <TD>{b}</TD>
                  <TD className="text-muted-foreground">{c}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Backtest walk-forward</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          {!bt ? (
            <EmptyState>Aucun backtest : lancer make backtest-autobot.</EmptyState>
          ) : (
            <>
              <p>
                <Badge variant={wf?.criterion_passed ? "positive" : "negative"}>{bt.verdict}</Badge>{" "}
                <span className="text-xs text-muted-foreground">
                  {bt.start} au {bt.end} · scores IA neutres · verdict informatif, non bloquant
                </span>
              </p>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {Object.entries(bt.variants ?? {}).map(([v, m]) => (
                  <KpiTile
                    key={v}
                    label={`Variante ${v}`}
                    value={
                      <span className={m.total_return >= 0 ? "text-positive" : "text-negative"}>
                        {fmtPct(m.total_return, 1)}
                      </span>
                    }
                    sub={`Sharpe ${m.sharpe.toFixed(2)} · DD ${fmtPct(m.max_drawdown, 0)} · ${m.orders} ordres`}
                  />
                ))}
                {bt.benchmarks?.btc && (
                  <KpiTile
                    label="BTC hold"
                    value={fmtPct(bt.benchmarks.btc.total_return, 1)}
                    sub={`DD ${fmtPct(bt.benchmarks.btc.max_drawdown, 0)}`}
                  />
                )}
                {wf && (
                  <KpiTile
                    label="Hors échantillon"
                    value={fmtPct(wf.oos.total_return, 1)}
                    sub={`BTC ${wf.oos_btc ? fmtPct(wf.oos_btc.total_return, 1) : "-"} · Sharpe ${wf.oos.sharpe.toFixed(2)}`}
                  />
                )}
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function SettingsTab({ status }: { status: AutobotStatus }) {
  const q = useAutobotMethod();
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Passage en réel</CardTitle>
          <p className="text-xs text-muted-foreground">
            Par l'interrupteur Live AutoCryptoBot de Configuration (icône engrenage), avec un budget
            de 200 EUR au plus (ADR-030). L'assistant ne l'active jamais.
          </p>
        </CardHeader>
        <CardContent>
          <ul className="space-y-1 text-sm">
            {status.live_gate.conditions.map((c) => (
              <li key={c.label} className="flex items-center gap-2">
                <span
                  className={
                    c.ok
                      ? "text-positive"
                      : c.ok === false
                        ? "text-negative"
                        : "text-muted-foreground"
                  }
                >
                  {c.ok ? "✓" : c.ok === false ? "✗" : "?"}
                </span>
                {c.label}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Paramètres (version {q.data?.params_version ?? "-"}, lecture seule)</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
            {Object.entries({ ...(q.data?.params ?? {}), ...(q.data?.limits ?? {}) }).map(
              ([k, v]) => (
                <div
                  key={k}
                  className="flex justify-between gap-2 border-b border-border/40 py-0.5"
                >
                  <dt className="text-muted-foreground">{k}</dt>
                  <dd className="tabular-nums">{String(v)}</dd>
                </div>
              ),
            )}
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}

export function AutobotPage() {
  const [tab, setTab] = useTabParam(TABS, "pilotage");
  const status = useAutobotStatus();
  const run = status.data?.run ?? null;
  const active = run !== null && run.status !== "stopped";
  return (
    <div className="space-y-4">
      <PageHeader pageId="autobot" />
      <HonestWarning live={run?.mode === "live" && run.status !== "stopped"} />
      {status.isPending && <p className="text-sm text-muted-foreground">Chargement...</p>}
      {status.isError && <ErrorState error={status.error} />}
      {status.data && !active && <StartCard maxBudget={status.data.max_budget_eur} />}
      {status.data && run && <StatusBar status={status.data} />}
      {status.data && run && (
        <Tabs
          label="Sections d'AutoCryptoBot"
          value={tab}
          onChange={setTab}
          items={[
            { id: "pilotage", label: "Pilotage" },
            { id: "decisions", label: "Décisions" },
            { id: "performance", label: "Performance" },
            { id: "ia", label: "IA" },
            { id: "methode", label: "Méthode" },
            { id: "reglages", label: "Réglages" },
          ]}
        >
          {tab === "pilotage" && <PilotageTab status={status.data} />}
          {tab === "decisions" && <DecisionsTab />}
          {tab === "performance" && <PerformanceTab budget={run.budget_usd} />}
          {tab === "ia" && <AiTab />}
          {tab === "methode" && <MethodTab />}
          {tab === "reglages" && <SettingsTab status={status.data} />}
        </Tabs>
      )}
      {status.data && !run && <MethodTab />}
    </div>
  );
}
