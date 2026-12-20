// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState } from "react";
import { Term } from "@/components/term";
import { PageHeader } from "@/components/page-header";
import { useNavigate } from "react-router-dom";
import { useEngines, usePositions } from "@/api/hooks";
import type { PositionOut } from "@/api/types";
import { EmptyState, ErrorState, PnlValue, PositionStatusBadge } from "@/components/format";
import { fmtNum } from "@/lib/format";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtDate, fmtUsd } from "@/lib/utils";

const SELECT_CLASS =
  "h-8 rounded-md border border-border bg-card px-2 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-primary";

function PositionRow({ p }: { p: PositionOut }) {
  const navigate = useNavigate();
  const go = () => navigate(`/positions/${p.id}`);
  return (
    <TR
      role="link"
      tabIndex={0}
      className="cursor-pointer"
      onClick={go}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          go();
        }
      }}
    >
      <TD className="font-medium">{p.pair}</TD>
      <TD>{p.engine}</TD>
      <TD className="text-muted-foreground">{p.strategy}</TD>
      <TD>
        <PositionStatusBadge status={p.status} />
      </TD>
      <TD className="whitespace-nowrap">{fmtDate(p.opened_at)}</TD>
      <TD className="whitespace-nowrap">{fmtDate(p.closed_at)}</TD>
      <TD className="text-right tabular-nums">{fmtNum(p.qty, 6)}</TD>
      <TD className="text-right tabular-nums">{fmtNum(p.entry_price)}</TD>
      <TD className="text-right tabular-nums">{fmtNum(p.exit_price)}</TD>
      <TD className="text-right">
        <PnlValue value={p.funding} />
      </TD>
      <TD className="text-right tabular-nums">{fmtUsd(p.fees)}</TD>
      <TD className="text-right">
        <PnlValue value={p.pnl_net} className="font-medium" />
      </TD>
      <TD className="text-muted-foreground">{p.exit_reason ?? "-"}</TD>
    </TR>
  );
}

const STATUS_TABS = ["all", "open", "closed"] as const;

export function PositionsPage() {
  const [engine, setEngine] = useState<string>("");
  const [status, setStatus] = useTabParam(STATUS_TABS, "all");
  const engines = useEngines();
  const positions = usePositions({
    engine: engine || undefined,
    status: status === "all" ? undefined : status,
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageHeader pageId="positions" />
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <label className="flex items-center gap-1.5">
            <span className="text-muted-foreground">Moteur</span>
            <select
              className={SELECT_CLASS}
              value={engine}
              onChange={(e) => setEngine(e.target.value)}
            >
              <option value="">Tous</option>
              {(engines.data ?? []).map((e) => (
                <option key={e.name} value={e.name}>
                  {e.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <Tabs
        label="Statut des positions"
        value={status}
        onChange={setStatus}
        items={[
          { id: "all", label: "Toutes" },
          { id: "open", label: "Ouvertes" },
          { id: "closed", label: "Fermées" },
        ]}
      >
        <Card>
          <CardContent className="px-0 pt-0">
            {positions.isPending && (
              <p className="p-4 text-sm text-muted-foreground">Chargement des positions...</p>
            )}
            {positions.isError && <ErrorState error={positions.error} />}
            {positions.data && positions.data.length === 0 && (
              <EmptyState>Aucune position pour ces filtres.</EmptyState>
            )}
            {positions.data && positions.data.length > 0 && (
              <Table>
                <THead>
                  <TR>
                    <TH>Paire</TH>
                    <TH>Moteur</TH>
                    <TH>Stratégie</TH>
                    <TH>Statut</TH>
                    <TH>Ouverture</TH>
                    <TH>Fermeture</TH>
                    <TH className="text-right">Qty</TH>
                    <TH className="text-right">Entrée</TH>
                    <TH className="text-right">Sortie</TH>
                    <TH className="text-right">
                      <Term id="funding">Funding</Term>
                    </TH>
                    <TH className="text-right">
                      <Term id="fees">Frais</Term>
                    </TH>
                    <TH className="text-right">
                      <Term id="pnl">PnL net</Term>
                    </TH>
                    <TH>Raison de sortie</TH>
                  </TR>
                </THead>
                <TBody>
                  {positions.data.map((p) => (
                    <PositionRow key={p.id} p={p} />
                  ))}
                </TBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </Tabs>
    </div>
  );
}
