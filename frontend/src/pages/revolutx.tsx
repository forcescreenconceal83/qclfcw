// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowDownRight, ArrowUpRight, RefreshCw, Wallet } from "lucide-react";
import {
  useRevolutXExecutions,
  useRevolutXExplain,
  useRevolutXOverview,
  useRevolutXRefresh,
  useRevolutXTrades,
} from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type {
  RevolutXMarketRow,
  RevolutXPayload,
  RevolutXRecommendation,
  RevolutXTradeOut,
  RevolutXWalletRow,
} from "@/api/types";
import { EmptyState, ErrorState, KpiTile, PctValue, PnlValue } from "@/components/format";
import { ExecuteDialog } from "@/components/execute-dialog";
import { OpportunitiesSection, SourcesList } from "@/components/opportunities";
import { PageHeader } from "@/components/page-header";
import { ProfitChart } from "@/components/profit-chart";
import { Term } from "@/components/term";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtNum } from "@/lib/format";
import {
  COHERENCE,
  ENGINE_LABEL,
  isOpportunityRule,
  RULE_LABEL,
  STANCE_LABEL,
  STANCE_VARIANT,
  backtestMessage,
  componentLabel,
  fmtQty,
  fmtScore,
  recommendationTitle,
} from "@/lib/revolutx";
import { cn, fmtDate, fmtPct, fmtUsd } from "@/lib/utils";
import { useOpenWallet } from "@/lib/wallet-dialog";
import { useTabParam } from "@/lib/tabs";
import { Tabs } from "@/components/ui/tabs";

function StanceBadge({
  stance,
  score,
}: {
  stance: RevolutXWalletRow["stance"];
  score: number | null;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <Badge variant={STANCE_VARIANT[stance]}>{STANCE_LABEL[stance]}</Badge>
      <span className="text-xs tabular-nums text-muted-foreground">{fmtScore(score)}</span>
    </span>
  );
}

function Signals({ components }: { components: RevolutXWalletRow["components"] }) {
  const items: [string, number | undefined][] = [
    ["EMA", components.ema_trend],
    ["Donchian", components.donchian],
    ["Régime", components.regime],
  ];
  return (
    <span className="flex gap-1 whitespace-nowrap">
      {items.map(([label, v]) => {
        const c = componentLabel(v);
        return (
          <Badge key={label} variant={c.variant} title={`${label} : ${c.text}`}>
            {label}
          </Badge>
        );
      })}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Recommandations

function RecommendationItem({
  r,
  snapshotId,
  sentStatus,
}: {
  r: RevolutXRecommendation;
  snapshotId: number | null;
  sentStatus: string | null;
}) {
  const sell = r.action === "sell";
  const Icon = sell ? ArrowDownRight : ArrowUpRight;
  const [executing, setExecuting] = useState(false);
  const explain = useRevolutXExplain();
  return (
    <li className="rounded-lg border border-border bg-background/40 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "flex h-8 w-8 shrink-0 items-center justify-center rounded-full",
              sell ? "bg-negative/15 text-negative" : "bg-positive/15 text-positive",
            )}
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-base font-semibold">{recommendationTitle(r)}</p>
            <p className="text-xs text-muted-foreground">
              environ {fmtQty(r.qty)} {r.asset} à {fmtUsd(r.price_usd, r.price_usd < 1 ? 6 : 2)}
              {r.fraction_of_holding !== null &&
                ` · ${fmtPct(r.fraction_of_holding, 0)} de la position`}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={sell ? "negative" : "positive"}>{RULE_LABEL[r.rule]}</Badge>
          <span className="text-xs text-muted-foreground" title="Frais taker 0,09 % + demi-spread">
            coût estimé {fmtUsd(r.est_fee_usd + r.est_slippage_usd)}
          </span>
          {snapshotId !== null && !explain.data && (
            <Button
              size="sm"
              variant="ghost"
              disabled={explain.isPending}
              onClick={() =>
                explain.mutate({ snapshot_id: snapshotId, action: r.action, asset: r.asset })
              }
              aria-label={`Expliquer : ${recommendationTitle(r)}`}
            >
              {explain.isPending ? "Analyse..." : "Expliquer"}
            </Button>
          )}
          {sentStatus ? (
            <Badge variant={sentStatus === "error" ? "negative" : "outline"}>
              {sentStatus === "error" ? "échec d'envoi" : `envoyé (${sentStatus})`}
            </Badge>
          ) : (
            snapshotId !== null && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => setExecuting(true)}
                aria-label={`Exécuter : ${recommendationTitle(r)}`}
              >
                Exécuter
              </Button>
            )
          )}
        </div>
      </div>
      <p className="mt-2 text-sm">{r.headline}</p>
      <details className="mt-1 text-sm">
        <summary className="cursor-pointer text-xs text-primary">Pourquoi</summary>
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
          {r.reasons.slice(1).map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      </details>
      {explain.isError && (
        <p role="alert" className="mt-2 text-xs text-negative">
          {apiErrorMessage(explain.error)}
        </p>
      )}
      {explain.data && (
        <div
          className="mt-2 rounded-md border border-border bg-muted/30 p-2 text-xs"
          aria-label="Analyse LLM"
        >
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <span className="font-medium">Analyse LLM</span>
            <Badge variant={COHERENCE[explain.data.coherence].variant}>
              {COHERENCE[explain.data.coherence].label}
            </Badge>
            <span className="text-muted-foreground">
              {explain.data.model} · {explain.data.n_news} news · sans effet sur l'ordre
            </span>
          </div>
          <p>{explain.data.summary}</p>
          {explain.data.why && <p className="mt-1 text-muted-foreground">{explain.data.why}</p>}
          {explain.data.risks.length > 0 && (
            <p className="mt-1">
              <span className="text-muted-foreground">Risques : </span>
              {explain.data.risks.join(" ; ")}
            </p>
          )}
          {explain.data.news_considered.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-muted-foreground">
              {explain.data.news_considered.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {snapshotId !== null && executing && (
        <ExecuteDialog
          rec={r}
          snapshotId={snapshotId}
          open={executing}
          onClose={() => setExecuting(false)}
        />
      )}
    </li>
  );
}

function BacktestBanner({ payload }: { payload: RevolutXPayload }) {
  const msg = backtestMessage(payload.backtest);
  return (
    <div
      role="note"
      className={cn(
        "flex gap-2 rounded-md border px-3 py-2 text-xs",
        msg.tone === "positive"
          ? "border-positive/40 bg-positive/10"
          : msg.tone === "warning"
            ? "border-warning/40 bg-warning/10"
            : "border-border bg-muted/40",
      )}
    >
      <AlertTriangle
        className={cn("mt-0.5 h-4 w-4 shrink-0", msg.tone === "warning" && "text-warning")}
        aria-hidden="true"
      />
      <div>
        <p className="font-semibold">{msg.title}</p>
        <p className="text-muted-foreground">{msg.body}</p>
      </div>
    </div>
  );
}

function Recommendations({
  payload,
  snapshotId,
}: {
  payload: RevolutXPayload;
  snapshotId: number | null;
}) {
  const { summary, recommendations } = payload;
  const core = recommendations.filter((r) => !isOpportunityRule(r.rule));
  const speculative = recommendations.filter((r) => isOpportunityRule(r.rule));
  const executions = useRevolutXExecutions();
  const sent = (r: RevolutXRecommendation) =>
    executions.data?.find(
      (e) => e.snapshot_id === snapshotId && e.action === r.action && e.asset === r.asset,
    )?.status ?? null;
  const totals =
    `Ventes ${fmtUsd(summary.sell_total_usd)} · achats ${fmtUsd(summary.buy_total_usd)} · ` +
    `réserve de cash conservée ${fmtUsd(summary.min_cash_usd)} ` +
    `(${fmtPct(payload.params.min_cash_pct, 0)})`;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          Recommandations
          {payload.market_context?.fear_greed != null && (
            <Badge
              variant="outline"
              title="Crypto Fear & Greed Index (alternative.me), information"
            >
              Fear &amp; Greed {payload.market_context.fear_greed} (
              {payload.market_context.fear_greed_label})
            </Badge>
          )}
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Calculées par des règles quantitatives. Le LLM note les news (ne peut que rendre un
          conseil plus prudent) et explique à la demande, sans jamais fixer un montant. Rien n'est
          envoyé automatiquement : le bouton Exécuter prévisualise l'ordre réel, vérifie soldes,
          prix et plafonds, et attend votre confirmation (ordre limite = 0 % de frais, au marché =
          0,09 %).
        </p>
      </CardHeader>
      <CardContent className="space-y-3">
        <BacktestBanner payload={payload} />
        {!summary.entries_allowed && (
          <p role="alert" className="text-sm font-semibold text-negative">
            Kill switch actif : aucun achat n'est recommandé.
          </p>
        )}
        {core.length === 0 ? (
          <EmptyState>Aucune action recommandée : le wallet respecte les règles.</EmptyState>
        ) : (
          <ul className="space-y-2">
            {core.map((r) => (
              <RecommendationItem
                key={`${r.action}-${r.asset}`}
                r={r}
                snapshotId={snapshotId}
                sentStatus={sent(r)}
              />
            ))}
          </ul>
        )}
        <p className="text-xs text-muted-foreground">{totals}</p>
        <OpportunitiesSection
          data={payload.opportunities}
          snapshotId={snapshotId}
          wallet={payload.wallet}
          walletTotalUsd={payload.summary.total_value_usd}
        >
          {speculative.length > 0 && (
            <ul className="space-y-2" aria-label="Opportunités conseillées">
              {speculative.map((r) => (
                <RecommendationItem
                  key={`${r.action}-${r.asset}`}
                  r={r}
                  snapshotId={snapshotId}
                  sentStatus={sent(r)}
                />
              ))}
            </ul>
          )}
        </OpportunitiesSection>
      </CardContent>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Statistiques

function fmtMoney(amount: number, currency: string) {
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
    signDisplay: "exceptZero",
  }).format(amount);
}

/** Argent reel transfere | valeur spot | profit, avec decomposition qui se reconcilie. */
export function MoneyTile({ payload }: { payload: RevolutXPayload }) {
  const k = payload.profit!.kpi;
  const byCurrency = Object.entries(k.money_in_by_currency)
    .filter(([, v]) => Math.abs(v) > 0.005)
    .map(([cur, v]) => fmtMoney(v, cur))
    .join(" · ");
  return (
    <div
      className="col-span-2 rounded-lg border border-border bg-card p-3"
      aria-label="Argent réel, valeur et profit"
    >
      <div className="grid grid-cols-3 gap-3">
        <div>
          <div className="text-xs text-muted-foreground">Argent réel transféré</div>
          <div className="mt-1 text-lg font-semibold tabular-nums">{fmtUsd(k.money_in_usd)}</div>
          <div className="mt-0.5 text-xs text-muted-foreground">
            {byCurrency || "aucun transfert"}
          </div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">Valeur spot actuelle</div>
          <div className="mt-1 text-lg font-semibold tabular-nums">{fmtUsd(k.spot_value_usd)}</div>
          <div className="mt-0.5 text-xs text-muted-foreground">
            cash {fmtUsd(payload.summary.cash_total_usd)}
          </div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">Profit</div>
          <div className="mt-1 text-lg font-semibold">
            <PnlValue value={k.profit_usd} />
          </div>
          <div className="mt-0.5 text-xs text-muted-foreground">valeur - argent réel</div>
        </div>
      </div>
      <p className="mt-2 border-t border-border pt-2 text-xs text-muted-foreground">
        dont trading <PnlValue value={k.trading_profit_usd} /> · staking{" "}
        <PnlValue value={k.staking_value_usd} /> · autres <PnlValue value={k.other_usd} />{" "}
        <span title="Change EUR/USD depuis les transferts, achats faits dans l'app Revolut, crypto reçue">
          (change, app Revolut)
        </span>
      </p>
    </div>
  );
}

function StatsTiles({ payload }: { payload: RevolutXPayload }) {
  const { stats, summary } = payload;
  const winLabel =
    stats.win_rate === null
      ? "-"
      : `${fmtPct(stats.win_rate, 0)} (${stats.wins} / ${stats.losses})`;
  return (
    <section
      aria-label="Statistiques"
      className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"
    >
      {payload.profit ? (
        <MoneyTile payload={payload} />
      ) : (
        <KpiTile
          label="Valeur spot actuelle"
          value={fmtUsd(summary.total_value_usd)}
          sub={`Cash ${fmtUsd(summary.cash_total_usd)} (${fmtPct(summary.cash_weight, 0)})`}
        />
      )}
      <KpiTile
        label={<Term id="pnl">PnL total</Term>}
        value={<PnlValue value={stats.total_pnl_usd} />}
        sub="réalisé + latent, frais inclus"
      />
      <KpiTile
        label="PnL réalisé"
        value={<PnlValue value={stats.realized_pnl_usd} />}
        sub={
          <span>
            30 jours : <PnlValue value={stats.realized_pnl_recent_usd} />
          </span>
        }
      />
      <KpiTile
        label={<Term id="cost_basis">PnL latent</Term>}
        value={<PnlValue value={stats.unrealized_pnl_usd} />}
        sub={
          stats.unknown_cost_value_usd > 0
            ? `${fmtUsd(stats.unknown_cost_value_usd)} sans prix de revient`
            : "sur prix de revient moyen"
        }
      />
      <KpiTile
        label={<Term id="win_rate">Ventes gagnantes</Term>}
        value={winLabel}
        sub={
          stats.profit_factor !== null
            ? `profit factor ${fmtNum(stats.profit_factor, 2)}`
            : `${stats.n_trades} ordres exécutés`
        }
      />
      <KpiTile
        label="Meilleur trade"
        value={<PnlValue value={stats.best_trade?.pnl_usd ?? null} />}
        sub={stats.best_trade ? stats.best_trade.asset : "aucune vente"}
      />
      <KpiTile
        label="Pire trade"
        value={<PnlValue value={stats.worst_trade?.pnl_usd ?? null} />}
        sub={stats.worst_trade ? stats.worst_trade.asset : "aucune vente"}
      />
      <KpiTile
        label={<Term id="fees">Frais payés</Term>}
        value={fmtUsd(stats.fees_usd)}
        sub={`volume ${fmtUsd(stats.volume_usd, 0)}`}
      />
    </section>
  );
}

// ---------------------------------------------------------------------------
// Tables

/** Analyse des avoirs (prix de revient, PnL latent, signaux, avis). Le wallet lui-meme est dans le dialog global. */
function HoldingsAnalysisTable({ payload }: { payload: RevolutXPayload }) {
  if (payload.wallet.length === 0) {
    return <EmptyState>Aucun avoir crypto.</EmptyState>;
  }
  return (
    <Table>
      <THead>
        <TR>
          <TH>Actif</TH>
          <TH className="text-right">Quantité</TH>
          <TH className="text-right">Prix</TH>
          <TH className="text-right">Valeur</TH>
          <TH className="text-right">Poids</TH>
          <TH className="text-right">
            <Term id="cost_basis">Prix de revient</Term>
          </TH>
          <TH className="text-right">PnL latent</TH>
          <TH>Signaux</TH>
          <TH>Avis</TH>
        </TR>
      </THead>
      <TBody>
        {payload.wallet.map((w) => (
          <TR key={w.asset} title={w.reasons.join("\n")}>
            <TD className="font-medium">
              {w.asset}
              <span className="ml-1 text-xs text-muted-foreground">{w.symbol}</span>
            </TD>
            <TD className="text-right tabular-nums">
              {fmtQty(w.qty)}
              {w.staked_qty > 0 && (
                <span className="block text-xs text-muted-foreground">
                  dont {fmtQty(w.staked_qty)} staké
                </span>
              )}
            </TD>
            <TD className="text-right tabular-nums">
              {fmtUsd(w.price_usd, w.price_usd < 1 ? 6 : 2)}
            </TD>
            <TD className="text-right tabular-nums">{fmtUsd(w.value_usd)}</TD>
            <TD className="text-right tabular-nums">{fmtPct(w.weight, 1)}</TD>
            <TD className="text-right tabular-nums">
              {w.avg_cost_usd === null ? (
                <span className="text-muted-foreground">inconnu</span>
              ) : (
                fmtUsd(w.avg_cost_usd, w.avg_cost_usd < 1 ? 6 : 2)
              )}
            </TD>
            <TD className="text-right">
              <PnlValue value={w.unrealized_pnl_usd} />
              {w.unrealized_return !== null && (
                <span className="block text-xs">
                  <PctValue value={w.unrealized_return} digits={1} />
                </span>
              )}
            </TD>
            <TD>
              <Signals components={w.components} />
            </TD>
            <TD>
              <StanceBadge stance={w.stance} score={w.score} />
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function MarketTable({ rows }: { rows: RevolutXMarketRow[] }) {
  if (rows.length === 0) return <EmptyState>Aucun actif évalué.</EmptyState>;
  return (
    <Table>
      <THead>
        <TR>
          <TH>Actif</TH>
          <TH className="text-right">Prix</TH>
          <TH className="text-right">Depuis la clôture</TH>
          <TH>Signaux</TH>
          <TH className="text-right">
            <Term id="funding">Funding 7 j</Term>
          </TH>
          <TH className="text-right">
            <Term id="sentiment">Sentiment news</Term>
          </TH>
          <TH>Avis</TH>
          <TH>Blocages</TH>
        </TR>
      </THead>
      <TBody>
        {rows.map((m) => (
          <TR key={m.asset} title={m.reasons.join("\n")}>
            <TD className="font-medium">
              {m.asset}
              {m.held && (
                <Badge variant="outline" className="ml-1">
                  détenu
                </Badge>
              )}
              {m.satellite_approved && (
                <Badge variant="outline" className="ml-1">
                  satellite
                </Badge>
              )}
              {!m.major && (
                <Badge
                  variant="warning"
                  className="ml-1"
                  title="Hors des 20 majeures backtestées : poids plafonné à 10 %"
                >
                  hors backtest
                </Badge>
              )}
            </TD>
            <TD className="text-right tabular-nums">
              {fmtUsd(m.price_usd, m.price_usd < 1 ? 6 : 2)}
            </TD>
            <TD className="text-right">
              <PctValue value={m.change_1d} digits={1} />
            </TD>
            <TD>
              <Signals components={m.components} />
            </TD>
            <TD className="text-right tabular-nums">{fmtPct(m.funding_annualized, 1)}</TD>
            <TD
              className="text-right tabular-nums"
              title={
                m.news
                  ? `${m.news.n_news} news, confiance ${fmtPct(m.news.confidence, 0)}\n${m.news.rationale}\n${m.news.facts.join("\n")}`
                  : undefined
              }
            >
              {fmtScore(m.sentiment)}
              {m.news && (
                <span className="block text-xs text-muted-foreground">{m.news.n_news} news</span>
              )}
            </TD>
            <TD>
              <StanceBadge stance={m.stance} score={m.score} />
            </TD>
            <TD className="max-w-64 text-xs text-muted-foreground">
              {m.vetoes.join(" ; ") || "-"}
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function TradesTable({ trades }: { trades: RevolutXTradeOut[] }) {
  const [all, setAll] = useState(false);
  if (trades.length === 0) {
    return <EmptyState>Aucun ordre exécuté importé pour l'instant.</EmptyState>;
  }
  const shown = all ? trades : trades.slice(0, 50);
  return (
    <div className="space-y-2">
      <Table>
        <THead>
          <TR>
            <TH>Date</TH>
            <TH>Paire</TH>
            <TH>Sens</TH>
            <TH className="text-right">Quantité</TH>
            <TH className="text-right">Prix</TH>
            <TH className="text-right">Valeur</TH>
            <TH className="text-right">Frais</TH>
            <TH className="text-right">PnL réalisé</TH>
            <TH className="text-right">Rendement</TH>
          </TR>
        </THead>
        <TBody>
          {shown.map((t) => (
            <TR key={t.id}>
              <TD className="whitespace-nowrap">{fmtDate(t.ts)}</TD>
              <TD className="font-medium">{t.symbol}</TD>
              <TD>
                <Badge variant={t.side === "sell" ? "negative" : "positive"}>
                  {t.side === "sell" ? "vente" : "achat"}
                </Badge>
              </TD>
              <TD className="text-right tabular-nums">{fmtQty(t.qty)}</TD>
              <TD className="text-right tabular-nums">
                {fmtNum(t.price, t.price < 1 ? 6 : 2)} {t.quote}
              </TD>
              <TD className="text-right tabular-nums">{fmtUsd(t.value_usd)}</TD>
              <TD className="text-right tabular-nums">
                {t.fee_known ? (
                  fmtUsd(t.fee_usd)
                ) : (
                  <span className="text-muted-foreground">en cours</span>
                )}
              </TD>
              <TD className="text-right">
                {t.side === "sell" && t.realized_pnl_usd === null ? (
                  <span
                    className="text-xs text-muted-foreground"
                    title="Achat hors historique importé"
                  >
                    sans prix de revient
                  </span>
                ) : (
                  <PnlValue value={t.realized_pnl_usd} />
                )}
              </TD>
              <TD className="text-right">
                <PctValue value={t.return_pct} digits={1} />
              </TD>
            </TR>
          ))}
        </TBody>
      </Table>
      {trades.length > 50 && (
        <div className="px-4">
          <Button size="sm" variant="ghost" onClick={() => setAll((v) => !v)}>
            {all ? "Afficher les 50 derniers" : `Afficher les ${trades.length} ordres`}
          </Button>
        </div>
      )}
    </div>
  );
}

function EnginesCard({ payload }: { payload: RevolutXPayload }) {
  const variant = {
    ok: "positive",
    info: "secondary",
    warning: "warning",
    blocked: "negative",
  } as const;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Moteurs et stratégies utilisés</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="space-y-2 text-sm">
          {payload.engines.map((e) => (
            <li key={e.id} className="flex flex-wrap items-center gap-2">
              <Badge variant={variant[e.status]}>{e.status}</Badge>
              <span className="font-medium">{ENGINE_LABEL[e.id] ?? e.id}</span>
              <span className="text-xs text-muted-foreground">{e.detail}</span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-muted-foreground">
          Paramètres version {payload.params_version} (strategy_params, moteur revolutx) : EMA{" "}
          {payload.params.ema_fast}/{payload.params.ema_slow}, Donchian{" "}
          {payload.params.donchian_entry}/{payload.params.donchian_exit}, régime EMA{" "}
          {payload.params.regime_len}, poids max {fmtPct(payload.params.max_weight, 0)}, stop{" "}
          {fmtPct(payload.params.stop_loss, 0)} / stop dur {fmtPct(payload.params.hard_stop, 0)}.
        </p>
      </CardContent>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Page

function ProfitCard({ profit }: { profit: NonNullable<RevolutXPayload["profit"]> }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Profit de trading</CardTitle>
        <p className="text-xs text-muted-foreground">
          Uniquement les ordres Revolut X, valorisés chaque jour à la clôture (prix courant
          aujourd'hui), frais inclus. Les transferts d'argent, les récompenses de staking et les
          opérations faites dans l'app Revolut ne comptent pas.
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        <ProfitChart rows={profit.series} />
        {profit.transfers.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-xs text-primary">
              Transferts d'argent réel ({profit.transfers.length})
            </summary>
            <ul className="mt-2 space-y-1 text-xs">
              {profit.transfers.map((t) => (
                <li key={t.id} className="flex justify-between gap-4 tabular-nums">
                  <span className="text-muted-foreground">{fmtDate(t.ts)}</span>
                  <span className={t.amount >= 0 ? "text-positive" : "text-negative"}>
                    {t.amount >= 0 ? "reçu " : "envoyé "}
                    {fmtMoney(t.amount, t.currency)}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </CardContent>
    </Card>
  );
}

function NotConfigured() {
  return (
    <Card>
      <CardContent className="space-y-2 pt-4 text-sm">
        <p className="font-medium">Compte Revolut X non configuré.</p>
        <p className="text-muted-foreground">
          Renseignez la clé API et la clé privée Ed25519 dans{" "}
          <Link to="/configuration" className="text-primary underline">
            Configuration
          </Link>{" "}
          (groupe Revolut X), puis testez la connexion. La procédure est détaillée dans le{" "}
          <Link to="/guide/revolut-x" className="text-primary underline">
            guide
          </Link>
          .
        </p>
      </CardContent>
    </Card>
  );
}

const REVOLUTX_TABS = [
  "synthese",
  "recommandations",
  "avoirs",
  "marche",
  "ordres",
  "methode",
] as const;

export function RevolutXPage() {
  const openWallet = useOpenWallet();
  const [tab, setTab] = useTabParam(REVOLUTX_TABS, "synthese");
  const overview = useRevolutXOverview();
  const refresh = useRevolutXRefresh();
  const configured = overview.data?.configured ?? false;
  const payload = overview.data?.payload ?? null;
  const trades = useRevolutXTrades();

  const actions = configured && (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <Badge variant="outline">compte réel</Badge>
      {overview.data?.generated_at && <span>Calculé le {fmtDate(overview.data.generated_at)}</span>}
      <Button size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
        <RefreshCw
          className={cn("mr-1 h-3.5 w-3.5", refresh.isPending && "animate-spin")}
          aria-hidden="true"
        />
        {refresh.isPending ? "Calcul..." : "Actualiser"}
      </Button>
    </div>
  );

  return (
    <div className="space-y-4">
      <PageHeader pageId="revolutx" actions={actions} />
      {refresh.isError && (
        <p role="alert" className="text-sm text-negative">
          Erreur : {apiErrorMessage(refresh.error)}
        </p>
      )}
      {overview.isPending && <p className="text-sm text-muted-foreground">Chargement...</p>}
      {overview.isError && <ErrorState error={overview.error} />}
      {overview.data && !configured && <NotConfigured />}
      {configured && !payload && (
        <Card>
          <CardContent className="pt-4">
            <EmptyState>
              Aucun calcul pour l'instant. Cliquez sur Actualiser pour lire le wallet et le marché.
            </EmptyState>
          </CardContent>
        </Card>
      )}
      {payload && (
        <>
          {(overview.data?.sync_running || !payload.sync.backfill_done) && (
            <p role="status" className="text-xs text-muted-foreground">
              Import de l'historique des ordres en cours
              {payload.sync.backfill_from &&
                ` (remonté jusqu'au ${fmtDate(payload.sync.backfill_from)})`}
              : les statistiques se complètent au fil de l'import.
            </p>
          )}
          {payload.sync.last_error && (
            <p role="alert" className="text-xs text-negative">
              Dernière synchronisation en erreur : {payload.sync.last_error}
            </p>
          )}
          <Tabs
            label="Sections Revolut X"
            value={tab}
            onChange={setTab}
            items={[
              { id: "synthese", label: "Synthèse" },
              {
                id: "recommandations",
                label: "Recommandations",
                count: payload.recommendations.length || null,
              },
              { id: "avoirs", label: "Avoirs" },
              { id: "marche", label: "Marché" },
              { id: "ordres", label: "Ordres" },
              { id: "methode", label: "Méthode", count: payload.warnings.length || null },
            ]}
          >
            {tab === "synthese" && (
              <div className="space-y-4">
                <StatsTiles payload={payload} />
                {payload.profit && <ProfitCard profit={payload.profit} />}
              </div>
            )}
            {tab === "recommandations" && (
              <Recommendations payload={payload} snapshotId={overview.data?.snapshot_id ?? null} />
            )}
            {tab === "avoirs" && (
              <Card>
                <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
                  <CardTitle>Avoirs et avis</CardTitle>
                  <Button size="sm" variant="outline" onClick={openWallet}>
                    <Wallet className="h-3.5 w-3.5" aria-hidden="true" />
                    Voir le wallet
                  </Button>
                </CardHeader>
                <CardContent className="px-0">
                  <HoldingsAnalysisTable payload={payload} />
                </CardContent>
              </Card>
            )}
            {tab === "marche" && (
              <Card>
                <CardHeader>
                  <CardTitle>Marché</CardTitle>
                  <p className="text-xs text-muted-foreground">
                    Actifs détenus et plus gros volumes 24 h sur Revolut X, classés par score.
                  </p>
                </CardHeader>
                <CardContent className="px-0">
                  <MarketTable rows={payload.market} />
                </CardContent>
              </Card>
            )}
            {tab === "ordres" && (
              <Card>
                <CardHeader>
                  <CardTitle>Historique des ordres</CardTitle>
                </CardHeader>
                <CardContent className="px-0">
                  {trades.isError && <ErrorState error={trades.error} />}
                  {trades.data && <TradesTable trades={trades.data} />}
                </CardContent>
              </Card>
            )}
            {tab === "methode" && (
              <div className="space-y-4">
                {payload.warnings.length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle>Avertissements</CardTitle>
                    </CardHeader>
                    <CardContent>
                      <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
                        {payload.warnings.map((w) => (
                          <li key={w}>{w}</li>
                        ))}
                      </ul>
                    </CardContent>
                  </Card>
                )}
                <EnginesCard payload={payload} />
                {payload.opportunities && payload.opportunities.sources.length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle>Sources de recherche</CardTitle>
                      <p className="text-xs text-muted-foreground">
                        Par ordre de fiabilité. Seules les annonces d'exchanges, agrégateurs,
                        données, médias et newsletters peuvent fournir un fait ; les réseaux sociaux
                        ne comptent qu'en sentiment.
                      </p>
                    </CardHeader>
                    <CardContent>
                      <SourcesList sources={payload.opportunities.sources} />
                    </CardContent>
                  </Card>
                )}
              </div>
            )}
          </Tabs>
        </>
      )}
    </div>
  );
}
