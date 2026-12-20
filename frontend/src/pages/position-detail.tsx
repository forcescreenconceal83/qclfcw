// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { usePosition } from "@/api/hooks";
import type { OrderOut, PositionDetailOut } from "@/api/types";
import {
  EmptyState,
  ErrorState,
  PctValue,
  PnlValue,
  PositionStatusBadge,
} from "@/components/format";
import { fmtNum } from "@/lib/format";
import { InputsView } from "@/components/inputs-view";
import { Timeline } from "@/components/timeline";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtDays, holdingDays, realizedAnnualized } from "@/lib/pnl";
import { fmtDate, fmtPct, fmtUsd } from "@/lib/utils";

function OrdersTable({ orders }: { orders: OrderOut[] }) {
  if (orders.length === 0) return <EmptyState>Aucun ordre.</EmptyState>;
  return (
    <Table>
      <THead>
        <TR>
          <TH>Date</TH>
          <TH>Sens</TH>
          <TH>Type</TH>
          <TH>Jambe</TH>
          <TH className="text-right">Qty</TH>
          <TH className="text-right">Prix</TH>
          <TH className="text-right">Exécuté</TH>
          <TH className="text-right">Frais</TH>
          <TH>Statut</TH>
        </TR>
      </THead>
      <TBody>
        {orders.map((o) => (
          <TR key={o.id}>
            <TD className="whitespace-nowrap">{fmtDate(o.ts)}</TD>
            <TD className={o.side === "buy" ? "text-positive" : "text-negative"}>{o.side}</TD>
            <TD>{o.order_type}</TD>
            <TD className="text-muted-foreground">{String(o.details?.leg ?? "-")}</TD>
            <TD className="text-right tabular-nums">{fmtNum(o.qty, 6)}</TD>
            <TD className="text-right tabular-nums">{fmtNum(o.price)}</TD>
            <TD className="text-right tabular-nums">{fmtNum(o.fill_price)}</TD>
            <TD className="text-right tabular-nums">{fmtUsd(o.fees)}</TD>
            <TD>
              <Badge variant="outline">{o.status}</Badge>
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function ExpectedVsRealized({ p }: { p: PositionDetailOut }) {
  const raw = p.inputs.metrics?.net_annualized;
  const expected = typeof raw === "number" ? raw : null;
  const realized = realizedAnnualized(p.pnl_net, p.notional_usd, p.opened_at, p.closed_at);
  const days = holdingDays(p.opened_at, p.closed_at);
  const delta = expected !== null && realized !== null ? realized - expected : null;
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
      <dt className="text-muted-foreground">Attendu (net annualisé)</dt>
      <dd className="text-right tabular-nums">{fmtPct(expected)}</dd>
      <dt className="text-muted-foreground">Réalisé (net annualisé)</dt>
      <dd className="text-right">
        <PctValue value={realized} />
      </dd>
      <dt className="text-muted-foreground">Écart</dt>
      <dd className="text-right">
        <PctValue value={delta} />
      </dd>
      <dt className="text-muted-foreground">Durée de détention</dt>
      <dd className="text-right tabular-nums">{fmtDays(days)}</dd>
      <dt className="text-muted-foreground">PnL net / notionnel</dt>
      <dd className="text-right tabular-nums">
        <PnlValue value={p.pnl_net} /> / {fmtUsd(p.notional_usd)}
      </dd>
    </dl>
  );
}

const DETAIL_TABS = ["pourquoi", "ordres", "chronologie"] as const;

export function PositionDetailPage() {
  const [tab, setTab] = useTabParam(DETAIL_TABS, "pourquoi");
  const { id } = useParams();
  const numId = id === undefined ? undefined : Number(id);
  const q = usePosition(numId);

  if (numId === undefined || !Number.isFinite(numId)) {
    return <ErrorState error="identifiant de position invalide" />;
  }
  if (q.isPending) return <p className="text-sm text-muted-foreground">Chargement...</p>;
  if (q.isError) return <ErrorState error={q.error} />;
  const p = q.data;
  const isClosed = p.status === "closed" || p.closed_at !== null;

  return (
    <div className="space-y-4">
      <div>
        <Link
          to="/positions"
          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3 w-3" aria-hidden="true" /> Retour aux positions
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-semibold">
            {p.pair} <span className="text-muted-foreground">#{p.id}</span>
          </h2>
          <PositionStatusBadge status={p.status} />
          <Badge variant="outline">{p.engine}</Badge>
          <Badge variant="outline">{p.strategy}</Badge>
          <Badge variant="secondary">{p.side}</Badge>
        </div>
        <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
          <dt className="text-muted-foreground">Ouverture</dt>
          <dd>{fmtDate(p.opened_at)}</dd>
          <dt className="text-muted-foreground">Fermeture</dt>
          <dd>{fmtDate(p.closed_at)}</dd>
          <dt className="text-muted-foreground">Notionnel</dt>
          <dd className="tabular-nums">{fmtUsd(p.notional_usd)}</dd>
          <dt className="text-muted-foreground">PnL net</dt>
          <dd>
            <PnlValue value={p.pnl_net} className="font-medium" />
          </dd>
          <dt className="text-muted-foreground">Entrée / sortie</dt>
          <dd className="tabular-nums">
            {fmtNum(p.entry_price)} / {fmtNum(p.exit_price)}
          </dd>
          <dt className="text-muted-foreground">Qty</dt>
          <dd className="tabular-nums">{fmtNum(p.qty, 6)}</dd>
          <dt className="text-muted-foreground">Frais / funding</dt>
          <dd className="tabular-nums">
            {fmtUsd(p.fees)} / <PnlValue value={p.funding} />
          </dd>
          <dt className="text-muted-foreground">Dist. liquidation</dt>
          <dd className="tabular-nums">{fmtPct(p.liq_distance, 1)}</dd>
        </dl>
      </div>

      <Tabs
        label="Sections de la position"
        value={tab}
        onChange={setTab}
        items={[
          { id: "pourquoi", label: "Pourquoi" },
          { id: "ordres", label: "Ordres", count: p.orders.length },
          { id: "chronologie", label: "Chronologie", count: p.timeline.length },
        ]}
      >
        {tab === "pourquoi" && (
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Pourquoi ouverte</CardTitle>
              </CardHeader>
              <CardContent>
                {p.explanation_text ? (
                  <p className="text-sm whitespace-pre-wrap">{p.explanation_text}</p>
                ) : (
                  <InputsView inputs={p.inputs} />
                )}
              </CardContent>
            </Card>
            <div className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle>Pourquoi fermée</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2 text-sm">
                  {!isClosed && <p className="text-muted-foreground">Position encore ouverte.</p>}
                  {isClosed && (
                    <p>
                      <span className="text-muted-foreground">Raison : </span>
                      <span className="font-mono">{p.exit_reason ?? "-"}</span>
                    </p>
                  )}
                  {p.exit_explanation_text && (
                    <p className="whitespace-pre-wrap">{p.exit_explanation_text}</p>
                  )}
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>Attendu vs réalisé</CardTitle>
                </CardHeader>
                <CardContent>
                  <ExpectedVsRealized p={p} />
                </CardContent>
              </Card>
            </div>
          </div>
        )}
        {tab === "ordres" && (
          <Card>
            <CardHeader>
              <CardTitle>Ordres</CardTitle>
            </CardHeader>
            <CardContent className="px-0">
              <OrdersTable orders={p.orders} />
            </CardContent>
          </Card>
        )}
        {tab === "chronologie" && (
          <Card>
            <CardHeader>
              <CardTitle>Chronologie</CardTitle>
            </CardHeader>
            <CardContent>
              <Timeline events={p.timeline} />
            </CardContent>
          </Card>
        )}
      </Tabs>
    </div>
  );
}
