// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useEffect, useState } from "react";
import { Term } from "@/components/term";
import { PageHeader } from "@/components/page-header";
import { ExternalLink } from "lucide-react";
import { useBacktest, useBacktests } from "@/api/hooks";
import { API_BASE } from "@/api/client";
import type { BacktestOut } from "@/api/types";
import { EmptyState, ErrorState, KpiTile, PctValue, PnlValue } from "@/components/format";
import { WindowsChart } from "@/components/windows-chart";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { keyMetric, readFreqtrade, readFundingArb } from "@/lib/backtests";
import { fmtNum } from "@/lib/format";
import { cn, fmtDate, fmtPct, fmtUsd } from "@/lib/utils";

function EngineBadge({ engine }: { engine: string }) {
  return (
    <Badge variant={engine === "freqtrade" ? "secondary" : "outline"} className="font-mono">
      {engine}
    </Badge>
  );
}

function RunList({
  runs,
  selected,
  onSelect,
}: {
  runs: BacktestOut[];
  selected: string | undefined;
  onSelect: (runId: string) => void;
}) {
  return (
    <ul className="divide-y divide-border" aria-label="Runs de backtest">
      {runs.map((r) => {
        const km = keyMetric(r);
        const active = r.run_id === selected;
        return (
          <li key={r.run_id}>
            <button
              type="button"
              aria-current={active ? "true" : undefined}
              onClick={() => onSelect(r.run_id)}
              className={cn(
                "flex w-full flex-col gap-1 px-4 py-3 text-left text-sm transition-colors hover:bg-muted/50",
                active && "bg-primary/10",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <EngineBadge engine={r.engine} />
                <span className="text-xs text-muted-foreground">{fmtDate(r.created_at)}</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{r.strategy}</span>
                <span className="text-xs text-muted-foreground">
                  {km.label} <PctValue value={km.value} digits={1} className="font-medium" />
                </span>
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function ReportLink({ run }: { run: BacktestOut }) {
  if (!run.report_url) return null;
  return (
    <a
      href={API_BASE + run.report_url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-sm text-primary hover:underline"
    >
      Ouvrir le rapport HTML <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
    </a>
  );
}

function ParamsDetails({
  params,
  open = false,
}: {
  params: Record<string, unknown>;
  open?: boolean;
}) {
  if (Object.keys(params).length === 0) {
    return open ? <EmptyState>Aucun paramètre enregistré pour ce run.</EmptyState> : null;
  }
  return (
    <details className="rounded-md border border-border bg-muted/40 p-2" open={open}>
      <summary className="cursor-pointer text-xs text-muted-foreground">Paramètres du run</summary>
      <pre className="mt-2 overflow-x-auto text-xs">{JSON.stringify(params, null, 2)}</pre>
    </details>
  );
}

const FUNDING_TABS = ["resume", "btc", "sensibilite", "parametres"] as const;
const FREQTRADE_TABS = ["resume", "fenetres", "walk-forward", "parametres"] as const;

function FundingArbDetail({ run }: { run: BacktestOut }) {
  const m = readFundingArb(run.metrics);
  const [tab, setTab] = useTabParam(FUNDING_TABS, "resume");
  return (
    <Tabs
      label="Sections du backtest"
      value={tab}
      onChange={setTab}
      items={[
        { id: "resume", label: "Résumé" },
        { id: "btc", label: "Référence BTC" },
        { id: "sensibilite", label: "Sensibilité", count: m.grid.length || null },
        { id: "parametres", label: "Paramètres" },
      ]}
    >
      {tab === "resume" && (
        <section
          aria-label="Indicateurs"
          className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"
        >
          <KpiTile
            label="Rendement total"
            value={<PctValue value={m.total_return} />}
            sub={`${fmtUsd(m.initial_capital, 0)} vers ${fmtUsd(m.final_equity, 0)}`}
          />
          <KpiTile
            label={<Term id="annualized">Rendement annualisé</Term>}
            value={<PctValue value={m.annualized_return} />}
          />
          <KpiTile label={<Term id="sharpe">Sharpe</Term>} value={fmtNum(m.sharpe, 2)} />
          <KpiTile
            label={<Term id="drawdown">Max drawdown</Term>}
            value={fmtPct(m.max_drawdown, 1)}
            sub={`Volatilité ${fmtPct(m.volatility, 1)}`}
          />
          <KpiTile
            label="Durée"
            value={`${fmtNum(m.days, 0)} j`}
            sub={`${fmtNum(m.rotations, 0)} rotations`}
          />
          <KpiTile
            label="Trades fermés"
            value={fmtNum(m.trades_closed, 0)}
            sub={`Win rate ${fmtPct(m.win_rate, 0)}`}
          />
          <KpiTile label="Détention moyenne" value={`${fmtNum(m.avg_hold_days, 1)} j`} />
          <KpiTile
            label={<Term id="basis">Funding / frais / basis</Term>}
            value={<PnlValue value={m.total_funding} digits={0} />}
            sub={`${fmtUsd(m.total_fees, 0)} de frais · basis ${fmtUsd(m.total_basis, 0)}`}
          />
        </section>
      )}
      {tab === "btc" && (
        <Card>
          <CardHeader>
            <CardTitle>Référence BTC hold</CardTitle>
          </CardHeader>
          <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <KpiTile label="Rendement" value={<PctValue value={m.btc_hold_return} />} />
            <KpiTile label="Annualisé" value={<PctValue value={m.btc_hold_annualized} />} />
            <KpiTile label={<Term id="sharpe">Sharpe</Term>} value={fmtNum(m.btc_hold_sharpe, 2)} />
            <KpiTile
              label={<Term id="drawdown">Max drawdown</Term>}
              value={fmtPct(m.btc_hold_max_drawdown, 1)}
            />
          </CardContent>
        </Card>
      )}
      {tab === "sensibilite" && (
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>Grille de sensibilité (seuils d'entrée / sortie)</CardTitle>
            <ReportLink run={run} />
          </CardHeader>
          <CardContent className="px-0">
            {m.grid.length === 0 && <EmptyState>Aucune grille dans ce run.</EmptyState>}
            {m.grid.length > 0 && (
              <Table>
                <THead>
                  <TR>
                    <TH className="text-right">Entrée</TH>
                    <TH className="text-right">Sortie</TH>
                    <TH className="text-right">Annualisé</TH>
                    <TH className="text-right">Sharpe</TH>
                    <TH className="text-right">Max DD</TH>
                    <TH className="text-right">Rotations</TH>
                    <TH className="text-right">Funding</TH>
                    <TH className="text-right">Frais</TH>
                    <TH className="text-right">Exposition</TH>
                    <TH></TH>
                  </TR>
                </THead>
                <TBody>
                  {m.grid.map((g, i) => (
                    <TR
                      key={i}
                      data-best={g.best || undefined}
                      className={cn(g.best && "bg-primary/10 font-medium hover:bg-primary/15")}
                    >
                      <TD className="text-right tabular-nums">{fmtPct(g.entry, 1)}</TD>
                      <TD className="text-right tabular-nums">{fmtPct(g.exit, 1)}</TD>
                      <TD className="text-right">
                        <PctValue value={g.annualized_return} digits={1} />
                      </TD>
                      <TD className="text-right tabular-nums">{fmtNum(g.sharpe, 2)}</TD>
                      <TD className="text-right tabular-nums">{fmtPct(g.max_drawdown, 1)}</TD>
                      <TD className="text-right tabular-nums">{fmtNum(g.rotations, 0)}</TD>
                      <TD className="text-right tabular-nums">{fmtUsd(g.total_funding, 0)}</TD>
                      <TD className="text-right tabular-nums">{fmtUsd(g.total_fees, 0)}</TD>
                      <TD className="text-right tabular-nums">{fmtPct(g.exposure_pct, 0)}</TD>
                      <TD>{g.best && <Badge variant="positive">meilleur</Badge>}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}
      {tab === "parametres" && <ParamsDetails params={run.params} open />}
    </Tabs>
  );
}

function VerdictBadge({ verdict }: { verdict: "candidate" | "rejected" | null }) {
  if (verdict === "candidate") return <Badge variant="positive">candidat</Badge>;
  if (verdict === "rejected") return <Badge variant="negative">rejeté</Badge>;
  return <Badge variant="outline">sans verdict</Badge>;
}

function FreqtradeDetail({ run }: { run: BacktestOut }) {
  const m = readFreqtrade(run.metrics);
  const [tab, setTab] = useTabParam(FREQTRADE_TABS, "resume");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted-foreground">Verdict walk-forward :</span>
        <VerdictBadge verdict={m.verdict} />
        <span className="text-muted-foreground">
          {m.window_count} fenêtre{m.window_count > 1 ? "s" : ""} · train{" "}
          {fmtNum(m.train_months, 0)} mois / test {fmtNum(m.test_months, 0)} mois ·{" "}
          {fmtNum(m.epochs, 0)} epochs
        </span>
        <span className="ml-auto">
          <ReportLink run={run} />
        </span>
      </div>
      <Tabs
        label="Sections du backtest"
        value={tab}
        onChange={setTab}
        items={[
          { id: "resume", label: "Résumé" },
          { id: "fenetres", label: "Profit par fenêtre" },
          { id: "walk-forward", label: "Walk-forward", count: m.windows.length || null },
          { id: "parametres", label: "Paramètres" },
        ]}
      >
        {tab === "resume" && (
          <section
            aria-label="Indicateurs"
            className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"
          >
            <KpiTile
              label={<Term id="oos">Rendement OOS total</Term>}
              value={<PctValue value={m.oos_total_return} />}
            />
            <KpiTile
              label="Rendement OOS annualisé"
              value={<PctValue value={m.oos_annualized} />}
            />
            <KpiTile
              label={<Term id="sharpe">Sharpe OOS</Term>}
              value={fmtNum(m.oos_sharpe_mean, 2)}
              sub={`médiane ${fmtNum(m.oos_sharpe_median, 2)}`}
            />
            <KpiTile
              label={<Term id="drawdown">Max drawdown OOS</Term>}
              value={fmtPct(m.oos_max_drawdown, 1)}
            />
            <KpiTile label="Trades OOS" value={fmtNum(m.oos_trades, 0)} />
            <KpiTile
              label="Fenêtres positives"
              value={`${fmtNum(m.windows_positive, 0)} / ${m.window_count}`}
            />
            <KpiTile
              label={<Term id="btc_hold">Marché (hold)</Term>}
              value={<PctValue value={m.market_hold_return} />}
            />
            <KpiTile
              label="Bat le hold"
              value={
                m.beats_hold === null ? (
                  "-"
                ) : (
                  <span className={m.beats_hold ? "text-positive" : "text-negative"}>
                    {m.beats_hold ? "oui" : "non"}
                  </span>
                )
              }
            />
          </section>
        )}
        {tab === "fenetres" && (
          <Card>
            <CardHeader>
              <CardTitle>Profit par fenêtre vs marché</CardTitle>
            </CardHeader>
            <CardContent>
              {m.windows.length === 0 ? (
                <EmptyState>Aucune fenêtre détaillée.</EmptyState>
              ) : (
                <WindowsChart windows={m.windows} />
              )}
            </CardContent>
          </Card>
        )}
        {tab === "walk-forward" &&
          (m.windows.length === 0 ? (
            <EmptyState>Aucune fenêtre détaillée.</EmptyState>
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>Fenêtres walk-forward</CardTitle>
              </CardHeader>
              <CardContent className="px-0">
                <Table>
                  <THead>
                    <TR>
                      <TH>#</TH>
                      <TH>Train</TH>
                      <TH>Test</TH>
                      <TH className="text-right">Trades</TH>
                      <TH className="text-right">Profit</TH>
                      <TH className="text-right">Marché</TH>
                      <TH className="text-right">Sharpe</TH>
                      <TH className="text-right">Max DD</TH>
                      <TH className="text-right">Win rate</TH>
                      <TH>Params</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {m.windows.map((w, i) => (
                      <TR key={i}>
                        <TD className="text-muted-foreground">F{i + 1}</TD>
                        <TD className="font-mono text-xs whitespace-nowrap">{w.train}</TD>
                        <TD className="font-mono text-xs whitespace-nowrap">{w.test}</TD>
                        <TD className="text-right tabular-nums">{fmtNum(w.trades, 0)}</TD>
                        <TD className="text-right">
                          <PctValue value={w.profit_total} digits={1} />
                        </TD>
                        <TD className="text-right">
                          <PctValue value={w.market_change} digits={1} />
                        </TD>
                        <TD className="text-right tabular-nums">{fmtNum(w.sharpe, 2)}</TD>
                        <TD className="text-right tabular-nums">{fmtPct(w.max_drawdown, 1)}</TD>
                        <TD className="text-right tabular-nums">{fmtPct(w.winrate, 0)}</TD>
                        <TD className="max-w-xs">
                          <code
                            className="line-clamp-1 text-xs text-muted-foreground"
                            title={JSON.stringify(w.params)}
                          >
                            {Object.keys(w.params).length > 0 ? JSON.stringify(w.params) : "-"}
                          </code>
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              </CardContent>
            </Card>
          ))}
        {tab === "parametres" && <ParamsDetails params={run.params} open />}
      </Tabs>
    </div>
  );
}

function GenericDetail({ run }: { run: BacktestOut }) {
  return (
    <div className="space-y-3">
      <ReportLink run={run} />
      <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-3 text-xs">
        {JSON.stringify(run.metrics, null, 2)}
      </pre>
      <ParamsDetails params={run.params} />
    </div>
  );
}

function RunDetail({ runId, fallback }: { runId: string; fallback: BacktestOut | undefined }) {
  const q = useBacktest(runId);
  const run = q.data ?? fallback;
  if (!run) {
    if (q.isError) return <ErrorState error={q.error} />;
    return <p className="text-sm text-muted-foreground">Chargement du run...</p>;
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold">{run.strategy}</h3>
        <EngineBadge engine={run.engine} />
        <span className="font-mono text-xs text-muted-foreground">{run.run_id}</span>
        <span className="ml-auto text-xs text-muted-foreground">{fmtDate(run.created_at)}</span>
      </div>
      {run.engine === "funding_arb" && <FundingArbDetail run={run} />}
      {run.engine === "freqtrade" && <FreqtradeDetail run={run} />}
      {run.engine !== "funding_arb" && run.engine !== "freqtrade" && <GenericDetail run={run} />}
    </div>
  );
}

export function BacktestsPage() {
  const [engine, setEngine] = useState("");
  const [selected, setSelected] = useState<string | undefined>(undefined);
  const runs = useBacktests(engine || undefined);
  const list = runs.data ?? [];

  // Selection par defaut : premier run de la liste (le plus recent), ou re-selection si filtre.
  const data = runs.data;
  useEffect(() => {
    if (!data || data.length === 0) return;
    if (selected === undefined || !data.some((r) => r.run_id === selected)) {
      setSelected(data[0].run_id);
    }
  }, [data, selected]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageHeader pageId="backtests" />
        <label className="flex items-center gap-1.5 text-sm">
          <span className="text-muted-foreground">Moteur</span>
          <Select
            value={engine}
            onChange={(e) => setEngine(e.target.value)}
            aria-label="Filtre de moteur"
          >
            <option value="">Tous</option>
            <option value="funding_arb">funding_arb</option>
            <option value="freqtrade">freqtrade</option>
            <option value="revolutx_advisor">revolutx_advisor</option>
          </Select>
        </label>
      </div>

      {runs.isPending && (
        <p className="text-sm text-muted-foreground">Chargement des backtests...</p>
      )}
      {runs.isError && <ErrorState error={runs.error} />}
      {runs.data && list.length === 0 && (
        <Card>
          <CardContent className="pt-4">
            <EmptyState>
              Aucun backtest enregistré. Lancer{" "}
              <code className="rounded bg-muted px-1 py-0.5 font-mono">make backtest</code>.
            </EmptyState>
          </CardContent>
        </Card>
      )}
      {list.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <Card className="self-start">
            <CardHeader>
              <CardTitle>
                {list.length} run{list.length > 1 ? "s" : ""}
              </CardTitle>
            </CardHeader>
            <CardContent className="px-0">
              <RunList runs={list} selected={selected} onSelect={setSelected} />
            </CardContent>
          </Card>
          <div className="min-w-0">
            {selected && (
              <RunDetail runId={selected} fallback={list.find((r) => r.run_id === selected)} />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
