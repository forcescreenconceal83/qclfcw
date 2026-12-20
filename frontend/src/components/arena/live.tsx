// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Etage 3 de l'arene, argent reel (ADR-041) : run, poches des agents, derniers ordres.
import { Link } from "react-router-dom";
import { useArenaLive, useArenaLiveAction, type ArenaLiveStatusOut } from "@/api/arena";
import { apiErrorMessage } from "@/api/client";
import { ErrorState } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn, fmtDate, fmtUsd } from "@/lib/utils";

const RUN_STATUS_LABEL: Record<string, string> = {
  running: "en marche",
  paused: "en pause",
  stopped: "arrêté",
};

const BOOK_STATUS_LABEL: Record<string, string> = {
  open: "ouvert",
  closing: "en liquidation",
  closed: "clos",
};

const RULE_LABEL: Record<string, string> = {
  entry: "entrée",
  exit: "sortie",
  demotion: "rétrogradation",
  dust: "reste invendable",
};

function RunHeader({ data }: { data: ArenaLiveStatusOut }) {
  const action = useArenaLiveAction();
  const run = data.run!;
  const active = run.status !== "stopped";
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={active ? "negative" : "secondary"}>
          {active ? "RÉEL" : "arrêté"} : run #{run.id}, {RUN_STATUS_LABEL[run.status] ?? run.status}
        </Badge>
        <span className="text-xs text-muted-foreground">
          Budget {run.budget_eur.toFixed(2)} EUR ({fmtUsd(run.budget_usd)}), dernier passage{" "}
          {run.last_cycle_at ? fmtDate(run.last_cycle_at) : "jamais"}
        </span>
        {run.status === "running" && (
          <Button
            size="sm"
            variant="outline"
            disabled={action.isPending}
            onClick={() => action.mutate({ path: "/arena/live/pause" })}
          >
            Pause
          </Button>
        )}
        {run.status === "paused" && (
          <Button
            size="sm"
            variant="outline"
            disabled={action.isPending}
            onClick={() => action.mutate({ path: "/arena/live/resume" })}
          >
            Reprendre
          </Button>
        )}
      </div>
      {run.pause_reason && (
        <p className="text-xs text-negative" role="status">
          {run.pause_reason}
        </p>
      )}
      {run.breakers.length > 0 && (
        <ul className="text-xs text-warning" aria-label="Coupe-circuits actifs">
          {run.breakers.map((b) => (
            <li key={b.kind}>{b.reason}</li>
          ))}
        </ul>
      )}
      {action.isError && <p className="text-xs text-negative">{apiErrorMessage(action.error)}</p>}
    </div>
  );
}

/** Panneau de l'etage 3 : n'apparait qu'une fois l'interrupteur "Live AI Arena" active. */
export function LiveStage() {
  const live = useArenaLive();
  if (live.isPending) return null;
  if (live.isError) return <ErrorState error={live.error} />;
  const data = live.data;
  if (data.run === null) return null;
  return (
    <section aria-label="Étage 3 (réel)" className="space-y-2">
      <h3 className="text-sm font-semibold">Étage 3 (réel)</h3>
      <Card>
        <CardHeader className="space-y-1">
          <CardTitle className="text-sm">
            {data.books.filter((b) => b.status !== "closed").length} agent(s) en réel,{" "}
            {data.ready_agents} prêt(s) pour la promotion du lundi
          </CardTitle>
          <RunHeader data={data} />
        </CardHeader>
        <CardContent className="space-y-4">
          {data.books.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              Aucun agent à l'étage 3 : le meilleur agent prêt pour le réel monte à la revue du
              lundi.
            </p>
          ) : (
            <table className="w-full text-sm" aria-label="Poches de l'étage 3">
              <thead className="text-left text-xs text-muted-foreground">
                <tr>
                  <th className="py-1">Agent</th>
                  <th>Statut</th>
                  <th className="text-right">Allocation</th>
                  <th className="text-right">Equity</th>
                  <th className="text-right">Résultat</th>
                  <th className="text-right">Positions</th>
                </tr>
              </thead>
              <tbody>
                {data.books.map((b) => (
                  <tr key={b.id} className="border-t border-border">
                    <td className="py-1">
                      <Link className="underline" to={`/arena/agents/${b.genome_id}`}>
                        #{b.genome_id}
                      </Link>
                    </td>
                    <td>{BOOK_STATUS_LABEL[b.status] ?? b.status}</td>
                    <td className="text-right tabular-nums">{fmtUsd(b.allocation_usd)}</td>
                    <td className="text-right tabular-nums">{fmtUsd(b.equity_usd)}</td>
                    <td
                      className={cn(
                        "text-right tabular-nums",
                        b.pnl_usd >= 0 ? "text-positive" : "text-negative",
                      )}
                    >
                      {fmtUsd(b.pnl_usd)}
                    </td>
                    <td className="text-right tabular-nums">{b.positions.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {data.orders.length > 0 && (
            <table className="w-full text-xs" aria-label="Derniers ordres réels">
              <thead className="text-left text-muted-foreground">
                <tr>
                  <th className="py-1">Date</th>
                  <th>Agent</th>
                  <th>Ordre</th>
                  <th className="text-right">Montant</th>
                  <th>Motif</th>
                  <th>Statut</th>
                </tr>
              </thead>
              <tbody>
                {data.orders.slice(0, 15).map((o) => (
                  <tr key={o.id} className="border-t border-border" title={o.error ?? undefined}>
                    <td className="py-1">{fmtDate(o.ts)}</td>
                    <td>#{o.genome_id}</td>
                    <td>
                      {o.action === "buy" ? "achat" : "vente"} {o.pair} ({o.order_type})
                    </td>
                    <td className="text-right tabular-nums">{fmtUsd(o.amount_usd)}</td>
                    <td>{RULE_LABEL[o.rule] ?? o.rule}</td>
                    <td>{o.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
