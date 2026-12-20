// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState } from "react";
import { Term } from "@/components/term";
import { PageHeader } from "@/components/page-header";
import { Link } from "react-router-dom";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import {
  useEngines,
  useKillSwitch,
  useKillSwitchMutation,
  useLlmCalls,
  useOrders,
  useRiskEvents,
} from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { LlmCallOut, OrderOut, RiskEventOut } from "@/api/types";
import { EmptyState, ErrorState } from "@/components/format";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { fmtNum } from "@/lib/format";
import { cn, fmtDate, fmtUsd } from "@/lib/utils";

const TABS = [
  { id: "evenements", label: "Événements risk" },
  { id: "ordres", label: "Ordres" },
  { id: "agents", label: "Appels agents" },
] as const;
const TAB_IDS = TABS.map((t) => t.id);

const SEVERITY_VARIANT: Record<string, BadgeProps["variant"]> = {
  info: "secondary",
  warning: "warning",
  critical: "negative",
};

const LIMIT = 200;

export function SeverityBadge({ severity }: { severity: string }) {
  return <Badge variant={SEVERITY_VARIANT[severity] ?? "outline"}>{severity}</Badge>;
}

function fmtDetailValue(v: unknown): string {
  if (v === null || v === undefined) return "-";
  if (typeof v === "number") return fmtNum(v, 4);
  if (typeof v === "boolean") return v ? "oui" : "non";
  if (typeof v === "string") return v;
  return JSON.stringify(v);
}

/** Rendu compact d'un objet details : "cle: valeur" separes par des points. */
export function DetailsText({ details }: { details: Record<string, unknown> }) {
  const entries = Object.entries(details ?? {});
  if (entries.length === 0) return <span className="text-muted-foreground">-</span>;
  return (
    <span className="font-mono text-xs break-all">
      {entries.map(([k, v], i) => (
        <span key={k}>
          {i > 0 && <span className="text-muted-foreground"> · </span>}
          <span className="text-muted-foreground">{k}: </span>
          {fmtDetailValue(v)}
        </span>
      ))}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Kill switch

function KillSwitchCard() {
  const ks = useKillSwitch();
  const mutation = useKillSwitchMutation();
  const active = ks.data?.active ?? false;

  const activate = () => {
    const input = window.prompt("Raison de l'activation du kill switch", "manuel");
    if (input === null) return;
    mutation.mutate({ active: true, reason: input.trim() || "manuel", by: "ui" });
  };
  const release = () => {
    if (!window.confirm("Désactiver le kill switch ? Les moteurs pourront reprendre.")) return;
    mutation.mutate({ active: false, by: "ui" });
  };

  return (
    <Card className={cn(active && "border-negative/60")}>
      <CardHeader>
        <CardTitle>Kill switch</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 text-sm">
          {active ? (
            <ShieldAlert className="h-6 w-6 shrink-0 text-negative" aria-hidden="true" />
          ) : (
            <ShieldCheck className="h-6 w-6 shrink-0 text-positive" aria-hidden="true" />
          )}
          <div>
            {ks.isPending && <p className="text-muted-foreground">Chargement...</p>}
            {ks.isError && <p className="text-negative">Erreur : {apiErrorMessage(ks.error)}</p>}
            {ks.data && (
              <>
                <p className="font-medium">
                  {active ? (
                    <span className="text-negative">Actif</span>
                  ) : (
                    <span className="text-positive">Inactif</span>
                  )}
                </p>
                {active && (
                  <p className="text-xs text-muted-foreground">
                    Raison : {ks.data.reason ?? "-"} · par {ks.data.activated_by ?? "-"} le{" "}
                    {fmtDate(ks.data.activated_at)}
                  </p>
                )}
                {!active && (
                  <p className="text-xs text-muted-foreground">
                    Aucune coupure en cours. L'activation ferme toutes les positions et bloque les
                    nouvelles entrées.
                  </p>
                )}
              </>
            )}
          </div>
        </div>
        <div className="flex flex-col items-end gap-1">
          {active ? (
            <Button variant="outline" size="sm" onClick={release} disabled={mutation.isPending}>
              Désactiver
            </Button>
          ) : (
            <Button
              variant="destructive"
              size="sm"
              onClick={activate}
              disabled={mutation.isPending || ks.isPending}
            >
              Activer le kill switch
            </Button>
          )}
          {mutation.isError && (
            <p className="text-xs text-negative">{apiErrorMessage(mutation.error)}</p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Onglets

function EventsTab() {
  const [severity, setSeverity] = useState("");
  const q = useRiskEvents({ severity: severity || undefined, limit: LIMIT });
  return (
    <>
      <div className="flex items-center gap-2 px-4 pb-3 text-sm">
        <label className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Sévérité</span>
          <Select
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            aria-label="Filtre de sévérité"
          >
            <option value="">Toutes</option>
            <option value="info">info</option>
            <option value="warning">warning</option>
            <option value="critical">critical</option>
          </Select>
        </label>
      </div>
      {q.isPending && <p className="p-4 text-sm text-muted-foreground">Chargement...</p>}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && q.data.length === 0 && <EmptyState>Aucun événement risk.</EmptyState>}
      {q.data && q.data.length > 0 && <EventsTable events={q.data} />}
    </>
  );
}

function EventsTable({ events }: { events: RiskEventOut[] }) {
  return (
    <Table>
      <THead>
        <TR>
          <TH>Date</TH>
          <TH>Type</TH>
          <TH>Sévérité</TH>
          <TH>Moteur</TH>
          <TH>Action</TH>
          <TH>Détails</TH>
        </TR>
      </THead>
      <TBody>
        {events.map((e) => (
          <TR key={e.id}>
            <TD className="whitespace-nowrap">{fmtDate(e.ts)}</TD>
            <TD className="font-mono text-xs">{e.type}</TD>
            <TD>
              <SeverityBadge severity={e.severity} />
            </TD>
            <TD className="text-muted-foreground">{e.engine ?? "-"}</TD>
            <TD className="font-mono text-xs">{e.action}</TD>
            <TD>
              <DetailsText details={e.details} />
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function OrdersTab() {
  const [engine, setEngine] = useState("");
  const engines = useEngines();
  const q = useOrders({ engine: engine || undefined, limit: LIMIT });
  return (
    <>
      <div className="flex items-center gap-2 px-4 pb-3 text-sm">
        <label className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Moteur</span>
          <Select
            value={engine}
            onChange={(e) => setEngine(e.target.value)}
            aria-label="Filtre de moteur"
          >
            <option value="">Tous</option>
            {(engines.data ?? []).map((e) => (
              <option key={e.name} value={e.name}>
                {e.name}
              </option>
            ))}
          </Select>
        </label>
      </div>
      {q.isPending && <p className="p-4 text-sm text-muted-foreground">Chargement...</p>}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && q.data.length === 0 && <EmptyState>Aucun ordre.</EmptyState>}
      {q.data && q.data.length > 0 && <OrdersTable orders={q.data} />}
    </>
  );
}

function OrdersTable({ orders }: { orders: OrderOut[] }) {
  return (
    <Table>
      <THead>
        <TR>
          <TH>Date</TH>
          <TH>Moteur</TH>
          <TH>Paire</TH>
          <TH>Sens</TH>
          <TH>Type</TH>
          <TH className="text-right">Qty</TH>
          <TH className="text-right">Prix</TH>
          <TH className="text-right">
            <Term id="slippage">Exécuté</Term>
          </TH>
          <TH className="text-right">
            <Term id="fees">Frais</Term>
          </TH>
          <TH>Statut</TH>
          <TH>Position</TH>
        </TR>
      </THead>
      <TBody>
        {orders.map((o) => (
          <TR key={o.id}>
            <TD className="whitespace-nowrap">{fmtDate(o.ts)}</TD>
            <TD className="text-muted-foreground">{o.engine}</TD>
            <TD className="font-medium">{o.pair}</TD>
            <TD className={o.side === "buy" ? "text-positive" : "text-negative"}>{o.side}</TD>
            <TD>{o.order_type}</TD>
            <TD className="text-right tabular-nums">{fmtNum(o.qty, 6)}</TD>
            <TD className="text-right tabular-nums">{fmtNum(o.price)}</TD>
            <TD className="text-right tabular-nums">{fmtNum(o.fill_price)}</TD>
            <TD className="text-right tabular-nums">{fmtUsd(o.fees)}</TD>
            <TD>
              <Badge variant="outline">{o.status}</Badge>
            </TD>
            <TD>
              {o.position_id !== null ? (
                <Link to={`/positions/${o.position_id}`} className="text-primary hover:underline">
                  #{o.position_id}
                </Link>
              ) : (
                <span className="text-muted-foreground">-</span>
              )}
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function LlmTab() {
  const [agent, setAgent] = useState("");
  const q = useLlmCalls({ agent: agent || undefined, limit: LIMIT });
  const total = (q.data ?? []).reduce((acc, c) => acc + (c.cost_usd ?? 0), 0);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 pb-3 text-sm">
        <label className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Agent</span>
          <input
            type="search"
            value={agent}
            onChange={(e) => setAgent(e.target.value)}
            placeholder="tous"
            aria-label="Filtre d'agent"
            className="h-8 w-40 rounded-md border border-border bg-card px-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </label>
        {q.data && (
          <p className="text-muted-foreground">
            Coût total des appels listés :{" "}
            <span className="font-medium text-foreground tabular-nums">{fmtUsd(total, 4)}</span> (
            {q.data.length} appel{q.data.length > 1 ? "s" : ""})
          </p>
        )}
      </div>
      {q.isPending && <p className="p-4 text-sm text-muted-foreground">Chargement...</p>}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && q.data.length === 0 && <EmptyState>Aucun appel LLM journalisé.</EmptyState>}
      {q.data && q.data.length > 0 && <LlmTable calls={q.data} />}
    </>
  );
}

function LlmTable({ calls }: { calls: LlmCallOut[] }) {
  return (
    <Table>
      <THead>
        <TR>
          <TH>Date</TH>
          <TH>Agent</TH>
          <TH>Modèle</TH>
          <TH className="text-right">Tokens in / out</TH>
          <TH className="text-right">
            <Term id="agent">Coût</Term>
          </TH>
          <TH>Statut</TH>
          <TH>Réponse</TH>
        </TR>
      </THead>
      <TBody>
        {calls.map((c) => (
          <TR key={c.id}>
            <TD className="whitespace-nowrap">{fmtDate(c.ts)}</TD>
            <TD className="font-medium">{c.agent}</TD>
            <TD className="font-mono text-xs text-muted-foreground">{c.model}</TD>
            <TD className="text-right tabular-nums">
              {fmtNum(c.input_tokens, 0)} / {fmtNum(c.output_tokens, 0)}
            </TD>
            <TD className="text-right tabular-nums">{fmtUsd(c.cost_usd, 4)}</TD>
            <TD>
              {c.ok ? (
                <Badge variant="positive">ok</Badge>
              ) : (
                <Badge variant="negative" title={c.error ?? undefined}>
                  erreur
                </Badge>
              )}
            </TD>
            <TD className="max-w-md">
              <span
                className="line-clamp-2 text-xs text-muted-foreground"
                title={c.response_preview}
              >
                {c.ok ? c.response_preview || "-" : c.error || c.response_preview || "-"}
              </span>
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

export function JournalPage() {
  const [tab, setTab] = useTabParam(TAB_IDS, "evenements");
  return (
    <div className="space-y-4">
      <PageHeader pageId="journal" />
      <KillSwitchCard />
      <Tabs label="Sections du journal" value={tab} onChange={setTab} items={TABS}>
        <Card>
          <CardContent className="px-0 pt-3">
            {tab === "evenements" && <EventsTab />}
            {tab === "ordres" && <OrdersTab />}
            {tab === "agents" && <LlmTab />}
          </CardContent>
        </Card>
      </Tabs>
    </div>
  );
}
