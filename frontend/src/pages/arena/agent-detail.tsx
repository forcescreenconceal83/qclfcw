// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link, useParams } from "react-router-dom";
import {
  useArenaAgent,
  useArenaPaperAgent,
  type ArenaAgentOut,
  type ArenaPaperDetailOut,
} from "@/api/arena";
import { ApiError } from "@/api/client";
import { AgentEquityChart } from "@/components/arena/agent-equity-chart";
import { ArenaEmpty, ArenaLoading, ArenaPage } from "@/components/arena/arena-page";
import { OriginBadge, StageBadge, VerdictBadge } from "@/components/arena/badges";
import {
  CriteriaList,
  EligibilityProgress,
  ReadyForLiveBadge,
  ReadyForLiveNotice,
} from "@/components/arena/paper";
import { ErrorState, KpiTile, PctValue, PnlValue } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtNum } from "@/lib/format";
import {
  AGENT_STATUS_LABEL,
  BOOK_CLOSED_REASON_LABEL,
  PAPER_ORDER_REASON_LABEL,
  PAPER_ORDER_STATUS_LABEL,
  READY_FOR_LIVE,
  SIM_PASS_LABEL,
  VAULT_STATE_LABEL,
  fmtDays,
  fmtRunDate,
  fmtScore,
  stageLabel,
} from "@/lib/arena";
import { fmtDate, fmtPct, fmtUsd } from "@/lib/utils";

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function Metrics({ agent }: { agent: ArenaAgentOut }) {
  const last = agent.results[0];
  const fine = agent.results.find((r) => r.sim_pass === "fine");
  const m = agent.metrics ?? {};
  const nWindows = num(m.n_windows);
  const winning = num(m.winning_windows);
  const vaultState = fine?.vault.state;
  return (
    <section aria-label="Métriques clés" className="grid grid-cols-2 gap-2 md:grid-cols-4">
      <KpiTile label="Score" value={fmtScore(fine?.score ?? last?.score)} />
      <KpiTile
        label="Rendement net"
        value={<PctValue value={fine?.net_return ?? last?.net_return} />}
        sub="frais inclus, fenêtres de test"
      />
      <KpiTile
        label="Drawdown max"
        value={<PctValue value={fine?.max_drawdown ?? last?.max_drawdown} />}
      />
      <KpiTile label="Trades" value={fine?.n_trades ?? last?.n_trades ?? "-"} />
      <KpiTile label="Sharpe annualisé" value={fmtNum(num(m.sharpe), 2)} />
      <KpiTile
        label="Sharpe déflaté"
        value={fmtPct(num(m.dsr), 0)}
        sub="probabilité que le Sharpe ne soit pas dû au hasard"
      />
      <KpiTile
        label="Fenêtres gagnantes"
        value={winning !== null && nWindows !== null ? `${winning} / ${nWindows}` : "-"}
      />
      <KpiTile
        label="Coffre-fort"
        value={vaultState ? (VAULT_STATE_LABEL[vaultState] ?? vaultState) : "-"}
        sub={
          num(fine?.vault.net_return) !== null
            ? `${fmtPct(num(fine?.vault.net_return))} net`
            : undefined
        }
      />
      <KpiTile
        label="Robustesse"
        value={fmtNum(num(m.robustness), 2)}
        sub="Sharpe médian des voisins / Sharpe de l'agent"
      />
      <KpiTile label="PBO" value={fmtPct(num(m.pbo), 0)} sub="surapprentissage" />
      <KpiTile label="BTC conservé" value={<PctValue value={num(m.btc_hold_return)} />} />
      <KpiTile
        label="Régimes positifs"
        value={
          num(m.regimes_positive) !== null && num(m.regimes_active) !== null
            ? `${num(m.regimes_positive)} / ${num(m.regimes_active)}`
            : "-"
        }
      />
    </section>
  );
}

function Results({ agent }: { agent: ArenaAgentOut }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Résultats par génération</CardTitle>
      </CardHeader>
      <CardContent>
        {agent.results.length === 0 ? (
          <p className="text-sm text-muted-foreground">Aucun résultat pour cet agent.</p>
        ) : (
          <Table aria-label="Résultats par génération">
            <THead>
              <TR>
                <TH>Génération</TH>
                <TH>Passe</TH>
                <TH>Verdict</TH>
                <TH className="text-right">Rang</TH>
                <TH className="text-right">Score</TH>
                <TH className="text-right">Rendement net</TH>
                <TH className="text-right">Drawdown</TH>
                <TH className="text-right">Trades</TH>
                <TH>Coffre-fort</TH>
                <TH>Motifs</TH>
              </TR>
            </THead>
            <TBody>
              {agent.results.map((r) => (
                <TR key={`${r.generation_id}-${r.sim_pass}`}>
                  <TD>
                    <Link
                      to={`/arena/generations/${r.generation_id}`}
                      className="text-primary underline"
                    >
                      {r.generation_id}
                    </Link>
                    <span className="ml-1 text-xs text-muted-foreground">
                      {fmtRunDate(r.run_date)}
                    </span>
                  </TD>
                  <TD className="text-xs">{SIM_PASS_LABEL[r.sim_pass] ?? r.sim_pass}</TD>
                  <TD>
                    <VerdictBadge verdict={r.verdict} />
                  </TD>
                  <TD className="text-right tabular-nums">{r.rank ?? "-"}</TD>
                  <TD className="text-right tabular-nums">{fmtScore(r.score)}</TD>
                  <TD className="text-right">
                    <PctValue value={r.net_return} />
                  </TD>
                  <TD className="text-right">
                    <PctValue value={r.max_drawdown} />
                  </TD>
                  <TD className="text-right tabular-nums">{r.n_trades ?? "-"}</TD>
                  <TD className="text-xs">
                    {r.vault.state ? (VAULT_STATE_LABEL[r.vault.state] ?? r.vault.state) : "-"}
                  </TD>
                  <TD>
                    {r.reasons.length === 0 ? (
                      <span className="text-muted-foreground">-</span>
                    ) : (
                      <ul className="max-w-md list-disc space-y-0.5 pl-4 text-xs">
                        {r.reasons.map((reason, i) => (
                          <li key={i}>{reason}</li>
                        ))}
                      </ul>
                    )}
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function StageHistory({ agent }: { agent: ArenaAgentOut }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Historique d'étages</CardTitle>
      </CardHeader>
      <CardContent>
        {agent.stages.length === 0 ? (
          <p className="text-sm text-muted-foreground">Aucun changement d'étage.</p>
        ) : (
          <ol aria-label="Historique d'étages" className="space-y-2 text-sm">
            {agent.stages.map((e, i) => (
              <li key={i} className="border-l-2 border-border pl-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">
                    {e.from_stage === null
                      ? `Entrée : ${stageLabel(e.to_stage)}`
                      : `${stageLabel(e.from_stage)} vers ${stageLabel(e.to_stage)}`}
                  </span>
                  <span className="text-xs text-muted-foreground">{fmtDate(e.ts)}</span>
                  {e.generation_id !== null && (
                    <Link
                      to={`/arena/generations/${e.generation_id}`}
                      className="text-xs text-primary underline"
                    >
                      génération {e.generation_id}
                    </Link>
                  )}
                </div>
                {e.reason && <p className="text-xs text-muted-foreground">{e.reason}</p>}
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}

const PAPER_ROWS = 20;

/** Objectif d'un critere (jours, trades) tel que servi par l'API. */
function targetOf(criteria: { code: string; target: number | null }[], code: string, def: number) {
  return criteria.find((c) => c.code === code)?.target ?? def;
}

function fmtPrice(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  return new Intl.NumberFormat("fr-FR", { maximumSignificantDigits: 6 }).format(v);
}

function PaperOrders({ paper }: { paper: ArenaPaperDetailOut }) {
  const orders = paper.orders.slice(0, PAPER_ROWS);
  if (orders.length === 0) {
    return <p className="text-sm text-muted-foreground">Aucun ordre pour l'instant.</p>;
  }
  return (
    <Table aria-label="Ordres papier récents">
      <THead>
        <TR>
          <TH>Date</TH>
          <TH>Paire</TH>
          <TH>Sens</TH>
          <TH>Type</TH>
          <TH className="text-right">Prix limite</TH>
          <TH className="text-right">Quantité</TH>
          <TH>Statut</TH>
          <TH>Motif</TH>
        </TR>
      </THead>
      <TBody>
        {orders.map((o) => (
          <TR key={o.id}>
            <TD className="text-xs">{fmtDate(o.ts)}</TD>
            <TD>{o.pair}</TD>
            <TD>{o.side === "buy" ? "achat" : "vente"}</TD>
            <TD className="text-xs">
              {o.order_type === "limit" ? (o.post_only ? "limite post-only" : "limite") : "marché"}
            </TD>
            <TD className="text-right tabular-nums">{fmtPrice(o.limit_price)}</TD>
            <TD className="text-right tabular-nums">{fmtPrice(o.qty)}</TD>
            <TD className="text-xs">{PAPER_ORDER_STATUS_LABEL[o.status] ?? o.status}</TD>
            <TD className="text-xs">{PAPER_ORDER_REASON_LABEL[o.reason] ?? o.reason}</TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function PaperFills({ paper }: { paper: ArenaPaperDetailOut }) {
  const fills = paper.fills.slice(0, PAPER_ROWS);
  if (fills.length === 0) {
    return <p className="text-sm text-muted-foreground">Aucune exécution pour l'instant.</p>;
  }
  return (
    <Table aria-label="Exécutions papier récentes">
      <THead>
        <TR>
          <TH>Date</TH>
          <TH>Paire</TH>
          <TH>Sens</TH>
          <TH className="text-right">Prix</TH>
          <TH className="text-right">Quantité</TH>
          <TH>Liquidité</TH>
          <TH className="text-right">Frais et slippage</TH>
          <TH className="text-right">PnL réalisé</TH>
        </TR>
      </THead>
      <TBody>
        {fills.map((f) => (
          <TR key={f.id}>
            <TD className="text-xs">{fmtDate(f.ts)}</TD>
            <TD>{f.pair}</TD>
            <TD>{f.side === "buy" ? "achat" : "vente"}</TD>
            <TD className="text-right tabular-nums">{fmtPrice(f.price)}</TD>
            <TD className="text-right tabular-nums">{fmtPrice(f.qty)}</TD>
            <TD className="text-xs">{f.liquidity === "maker" ? "maker 0 %" : "taker 0,09 %"}</TD>
            <TD className="text-right tabular-nums">{fmtUsd(f.fee_usd + f.slippage_usd, 4)}</TD>
            <TD className="text-right">
              {f.realized_pnl_usd === null ? (
                <span className="text-muted-foreground">-</span>
              ) : (
                <PnlValue value={f.realized_pnl_usd} />
              )}
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function PaperSection({ agent }: { agent: ArenaAgentOut }) {
  const paper = useArenaPaperAgent(agent.id);
  const missing = paper.error instanceof ApiError && paper.error.status === 404;
  if (paper.isPending) return null;
  if (missing) {
    if (agent.stage !== 2) return null;
    return (
      <section aria-label="Étage 2 (papier)" className="space-y-2">
        <h3 className="text-sm font-semibold">Étage 2 (papier)</h3>
        <p className="text-sm text-muted-foreground">
          Livre papier pas encore ouvert : le runner de l'étage 2 passe toutes les 5 minutes.
        </p>
      </section>
    );
  }
  if (paper.isError) {
    return (
      <section aria-label="Étage 2 (papier)" className="space-y-2">
        <h3 className="text-sm font-semibold">Étage 2 (papier)</h3>
        <ErrorState error={paper.error} />
      </section>
    );
  }
  const d = paper.data;
  if (!d) return null;
  const a = d.agent;
  const book = d.book;
  const closed = book.status === "closed";
  const holdings = Object.entries(book.holdings ?? {});
  const closedReason = book.closed_reason
    ? (BOOK_CLOSED_REASON_LABEL[book.closed_reason] ?? book.closed_reason)
    : null;
  return (
    <section aria-label="Étage 2 (papier)" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Étage 2 (papier)</h3>
        {a.ready_for_live && <ReadyForLiveBadge locked={d.stage3_locked} />}
        {closed && (
          <Badge variant="secondary">livre clos{closedReason ? ` : ${closedReason}` : ""}</Badge>
        )}
      </div>
      {a.ready_for_live && <ReadyForLiveNotice locked={d.stage3_locked} />}
      <p className="text-xs text-muted-foreground">
        Livre propre à l'arène, {fmtUsd(book.initial_usd, 0)} virtuels, ouvert le{" "}
        {fmtDate(book.opened_at)}
        {a.last_tick_at ? `, dernière bougie traitée ${fmtDate(a.last_tick_at)}` : ""}. Même moteur
        que le simulateur de l'étage 1 : ordres limite post-only remplis seulement s'ils sont
        traversés, frais et slippage inclus.
      </p>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <KpiTile label="Équité" value={fmtUsd(book.equity_usd)} sub="marquée au marché" />
        <KpiTile label="Rendement net" value={<PctValue value={a.net_return} />} />
        <KpiTile label="Drawdown max" value={<PctValue value={a.max_drawdown} />} />
        <KpiTile label="Trades clôturés" value={a.n_trades} />
        <KpiTile label="Jours en papier" value={fmtDays(a.days)} />
        <KpiTile label="Sharpe annualisé" value={fmtNum(a.sharpe, 2)} />
        <KpiTile label="BTC conservé" value={<PctValue value={a.btc_hold_return} />} />
        <KpiTile
          label="Positions ouvertes"
          value={holdings.length}
          sub={holdings.length > 0 ? holdings.map(([p]) => p).join(", ") : undefined}
        />
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Critères de l'étage 3</CardTitle>
            <p className="text-xs text-muted-foreground">
              {a.eligible
                ? "Tous les critères sont remplis."
                : "Décision le lundi ; tous les critères doivent être remplis."}
            </p>
          </CardHeader>
          <CardContent className="space-y-3">
            {a.stage === 2 && (
              <EligibilityProgress
                agent={a}
                minDays={targetOf(a.criteria, "days", 5)}
                minTrades={targetOf(a.criteria, "trades", 100)}
              />
            )}
            <CriteriaList criteria={a.criteria} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Courbe d'équité papier</CardTitle>
            <p className="text-xs text-muted-foreground">Base 1 au début du livre, frais inclus.</p>
          </CardHeader>
          <CardContent>
            <AgentEquityChart
              points={d.equity}
              label="Courbe d'équité papier"
              emptyText="Pas encore de bougie traitée."
            />
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Ordres récents</CardTitle>
        </CardHeader>
        <CardContent>
          <PaperOrders paper={d} />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Exécutions récentes</CardTitle>
        </CardHeader>
        <CardContent>
          <PaperFills paper={d} />
        </CardContent>
      </Card>
    </section>
  );
}

function Identity({ agent }: { agent: ArenaAgentOut }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Identité</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted-foreground">Famille</dt>
          <dd>{agent.family}</dd>
          <dt className="text-muted-foreground">Paires</dt>
          <dd>{agent.pairs.length > 0 ? agent.pairs.join(", ") : "-"}</dd>
          <dt className="text-muted-foreground">Parents</dt>
          <dd>
            {agent.parents.length === 0 ? (
              "aucun"
            ) : (
              <ul aria-label="Parents" className="flex flex-wrap gap-2">
                {agent.parents.map((p) => (
                  <li key={p}>
                    <Link to={`/arena/agents/${p}`} className="text-primary underline">
                      Agent {p}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </dd>
          <dt className="text-muted-foreground">Modèles écoutés</dt>
          <dd>{agent.models.length > 0 ? agent.models.join(", ") : "aucun"}</dd>
          <dt className="text-muted-foreground">Né</dt>
          <dd>
            {fmtDate(agent.created_at)}
            {agent.birth_generation_id !== null && (
              <>
                {" "}
                (
                <Link
                  to={`/arena/generations/${agent.birth_generation_id}`}
                  className="text-primary underline"
                >
                  génération {agent.birth_generation_id}
                </Link>
                )
              </>
            )}
          </dd>
          <dt className="text-muted-foreground">Empreinte</dt>
          <dd className="font-mono text-xs break-all">{agent.genome_hash}</dd>
        </dl>
      </CardContent>
    </Card>
  );
}

function AgentView({ agent }: { agent: ArenaAgentOut }) {
  const last = agent.results[0];
  return (
    <>
      <div className="flex flex-wrap items-center gap-2" aria-label="Statut de l'agent">
        <VerdictBadge verdict={last?.verdict} />
        <StageBadge stage={agent.stage} />
        <OriginBadge origin={agent.origin} />
        {agent.status === READY_FOR_LIVE ? (
          <ReadyForLiveBadge />
        ) : (
          <Badge variant="outline">{AGENT_STATUS_LABEL[agent.status] ?? agent.status}</Badge>
        )}
        {agent.is_witness && <Badge variant="secondary">témoin</Badge>}
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Ce que fait cet agent</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm leading-relaxed">{agent.summary_fr}</p>
        </CardContent>
      </Card>
      <Metrics agent={agent} />
      <Card>
        <CardHeader>
          <CardTitle>Courbe d'équité</CardTitle>
          {agent.equity_curve && (
            <p className="text-xs text-muted-foreground">
              Fenêtres de test chaînées de la génération {agent.equity_curve.generation_id}, base 1,
              frais inclus.
            </p>
          )}
        </CardHeader>
        <CardContent>
          <AgentEquityChart points={agent.equity_curve?.points ?? []} />
        </CardContent>
      </Card>
      <PaperSection agent={agent} />
      <div className="grid gap-4 md:grid-cols-2">
        <Identity agent={agent} />
        <StageHistory agent={agent} />
      </div>
      <Results agent={agent} />
      <details className="rounded-lg border border-border bg-card p-4 text-sm">
        <summary className="cursor-pointer font-medium text-muted-foreground">
          Génome (JSON)
        </summary>
        <pre className="mt-3 overflow-auto rounded-md bg-muted p-3 font-mono text-xs">
          {JSON.stringify(agent.genome, null, 2)}
        </pre>
      </details>
    </>
  );
}

export function ArenaAgentPage() {
  const { id } = useParams();
  const agent = useArenaAgent(id);
  const notFound = agent.error instanceof ApiError && agent.error.status === 404;
  return (
    <ArenaPage
      pageId="arena-agent"
      title={agent.data?.label ?? `Agent ${id ?? ""}`.trim()}
      description="La fiche d'un agent : génome lisible, métriques, courbe d'équité, résultats par génération et historique d'étages."
    >
      <Link to="/arena/classement" className="text-sm text-primary underline">
        Retour au classement
      </Link>
      {agent.isPending && <ArenaLoading>Chargement de l'agent...</ArenaLoading>}
      {notFound && (
        <ArenaEmpty title="Agent introuvable">Aucun agent ne porte ce numéro.</ArenaEmpty>
      )}
      {agent.isError && !notFound && <ErrorState error={agent.error} />}
      {agent.data && <AgentView agent={agent.data} />}
    </ArenaPage>
  );
}
