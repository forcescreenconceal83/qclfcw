// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Play, Square } from "lucide-react";
import { Term } from "@/components/term";
import { useEngineAction } from "@/api/hooks";
import type { EnginePortfolio } from "@/api/types";
import { EngineStatusBadge, EmptyState, ModeBadge, PnlValue } from "@/components/format";
import { Button } from "@/components/ui/button";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtUsd } from "@/lib/utils";

function EngineRow({ e }: { e: EnginePortfolio }) {
  const action = useEngineAction();
  const busy = action.isPending && action.variables?.name === e.name;
  const running = e.status === "running";
  return (
    <TR>
      <TD className="font-medium">{e.name}</TD>
      <TD>
        <EngineStatusBadge status={e.status} />
      </TD>
      <TD>
        <ModeBadge mode={e.mode} />
      </TD>
      <TD className="text-right tabular-nums">{fmtUsd(e.equity_usd)}</TD>
      <TD className="text-right">
        <PnlValue value={e.realized} />
      </TD>
      <TD className="text-right">
        <PnlValue value={e.unrealized} />
      </TD>
      <TD className="text-right tabular-nums">{fmtUsd(e.fees)}</TD>
      <TD className="text-right">
        <PnlValue value={e.funding} />
      </TD>
      <TD className="text-right tabular-nums">{fmtUsd(e.exposure_usd)}</TD>
      <TD className="text-right tabular-nums">{e.open_positions}</TD>
      <TD>
        <div className="flex justify-end gap-1">
          <Button
            size="sm"
            variant="outline"
            disabled={busy || running}
            aria-label={`Démarrer ${e.name}`}
            onClick={() => action.mutate({ name: e.name, action: "start" })}
          >
            <Play className="h-3 w-3" aria-hidden="true" /> Start
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !running}
            aria-label={`Arrêter ${e.name}`}
            onClick={() => action.mutate({ name: e.name, action: "stop" })}
          >
            <Square className="h-3 w-3" aria-hidden="true" /> Stop
          </Button>
        </div>
        {action.isError && <div className="mt-1 text-xs text-negative">Échec de l'action.</div>}
      </TD>
    </TR>
  );
}

export function EnginesTable({ engines }: { engines: EnginePortfolio[] }) {
  if (engines.length === 0) return <EmptyState>Aucun moteur enregistré.</EmptyState>;
  return (
    <Table>
      <THead>
        <TR>
          <TH>Nom</TH>
          <TH>Statut</TH>
          <TH>
            <Term id="paper">Mode</Term>
          </TH>
          <TH className="text-right">
            <Term id="equity">Equity</Term>
          </TH>
          <TH className="text-right">
            <Term id="pnl">Réalisé</Term>
          </TH>
          <TH className="text-right">
            <Term id="pnl">Latent</Term>
          </TH>
          <TH className="text-right">
            <Term id="fees">Frais</Term>
          </TH>
          <TH className="text-right">
            <Term id="funding">Funding</Term>
          </TH>
          <TH className="text-right">
            <Term id="exposure">Exposition</Term>
          </TH>
          <TH className="text-right">Positions</TH>
          <TH className="text-right">Actions</TH>
        </TR>
      </THead>
      <TBody>
        {engines.map((e) => (
          <EngineRow key={e.name} e={e} />
        ))}
      </TBody>
    </Table>
  );
}
