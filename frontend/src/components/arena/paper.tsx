// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Composants de l'etage 2 de l'arene (Fake Engine de l'arene, lot 10.10).
import { CheckCircle2, Lock, XCircle } from "lucide-react";
import type { ArenaPaperAgentOut, ArenaPaperCriterionOut } from "@/api/arena";
import { Badge } from "@/components/ui/badge";
import { fmtDays, progressShare } from "@/lib/arena";
import { cn } from "@/lib/utils";

/** Statut "pret pour le reel" : en papier tant que l'interrupteur "Live AI Arena" est eteint,
 * sinon en attente de la promotion du lundi (ADR-041). */
export function ReadyForLiveBadge({ locked = true }: { locked?: boolean }) {
  return (
    <Badge variant="warning" className="gap-1">
      <Lock className="h-3 w-3" aria-hidden="true" />
      {locked ? "prêt pour le réel, interrupteur éteint" : "prêt pour le réel, promotion le lundi"}
    </Badge>
  );
}

/** Bandeau explicatif du statut "pret pour le reel". */
export function ReadyForLiveNotice({
  className,
  locked = true,
}: {
  className?: string;
  locked?: boolean;
}) {
  return (
    <p
      role="note"
      className={cn(
        "flex items-start gap-2 rounded-md border border-dashed border-warning/60 bg-warning/10 p-3 text-sm",
        className,
      )}
    >
      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
      <span>
        {locked
          ? "Critères de l'étage 3 remplis. L'interrupteur Live AI Arena (Configuration) est éteint : l'agent continue en papier et aucun ordre réel n'est envoyé."
          : "Critères de l'étage 3 remplis. L'interrupteur Live AI Arena est actif : le meilleur agent prêt monte à l'étage 3 à la revue du lundi, s'il reste une place (3 au plus, une promotion par semaine)."}
      </span>
    </p>
  );
}

/** Barre de progression vers un objectif (jours sur 5, trades sur 100). */
export function ProgressMeter({
  label,
  value,
  target,
  text,
}: {
  label: string;
  value: number;
  target: number;
  text: string;
}) {
  const share = progressShare(value, target);
  const done = share >= 1;
  return (
    <div className="min-w-24 flex-1 space-y-1">
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className={cn("tabular-nums", done && "text-positive")}>{text}</span>
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={target}
        aria-valuenow={Math.min(value, target)}
        aria-valuetext={text}
        className="h-1.5 w-full overflow-hidden rounded-full bg-muted"
      >
        <div
          className={cn("h-full", done ? "bg-positive" : "bg-primary")}
          style={{ width: `${share * 100}%` }}
        />
      </div>
    </div>
  );
}

/** Progression d'un agent vers l'eligibilite : jours, trades, degradation. */
export function EligibilityProgress({
  agent,
  minDays,
  minTrades,
}: {
  agent: ArenaPaperAgentOut;
  minDays: number;
  minTrades: number;
}) {
  const deg = agent.degradation;
  const needTrades = agent.required_trades ?? minTrades;
  return (
    <div className="flex flex-wrap items-end gap-3">
      <ProgressMeter
        label="Jours"
        value={agent.days}
        target={minDays}
        text={`${fmtDays(agent.days)} / ${fmtDays(minDays)}`}
      />
      <ProgressMeter
        label="Trades"
        value={agent.n_trades}
        target={needTrades}
        text={`${agent.n_trades} / ${needTrades}`}
      />
      <div className="text-xs">
        <span className="text-muted-foreground">Dégradation </span>
        <span className={deg.passed ? "text-positive" : "text-muted-foreground"} title={deg.detail}>
          {deg.passed ? "réussie" : "non tenue"}
          {deg.ratio !== null && deg.ratio !== undefined
            ? ` (${Math.round(deg.ratio * 100)} %)`
            : ""}
        </span>
      </div>
    </div>
  );
}

/** Liste des criteres de passage a l'etage 3, chacun rempli ou non, avec son detail. */
export function CriteriaList({ criteria }: { criteria: ArenaPaperCriterionOut[] }) {
  return (
    <ul aria-label="Critères de l'étage 3" className="space-y-1.5 text-sm">
      {criteria.map((c) => (
        <li key={c.code} className="flex items-start gap-2">
          {c.ok ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-positive" aria-hidden="true" />
          ) : (
            <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          )}
          <span>
            <span className="font-medium">{c.label}</span>
            <span className="sr-only">{c.ok ? " : rempli" : " : non rempli"}</span>
            <span className="block text-xs text-muted-foreground">{c.detail}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
