// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { ChevronRight, History, FlaskRound, Lock, Wallet, type LucideIcon } from "lucide-react";
import type { ArenaStagesOut } from "@/api/arena";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

interface StageDef {
  key: keyof ArenaStagesOut;
  step: number;
  label: string;
  hint: string;
  icon: LucideIcon;
}

const STAGES: StageDef[] = [
  {
    key: "historical",
    step: 1,
    label: "Historique",
    hint: "Agents testés chaque nuit sur les bougies minute passées.",
    icon: History,
  },
  {
    key: "paper",
    step: 2,
    label: "Fake Engine de l'arène",
    hint: "Agents promus, en paper sur les prix en direct, 5 jours et 100 trades au moins.",
    icon: FlaskRound,
  },
  {
    key: "live",
    step: 3,
    label: "Réel",
    hint: "3 agents au plus sur 200 EUR, rétrogradation immédiate.",
    icon: Wallet,
  },
];

function fmtCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return "-";
  return new Intl.NumberFormat("fr-FR").format(n);
}

/** Les trois etages de l'arene en pipeline, avec leurs effectifs. */
export function StagePipeline({
  stages,
  liveLocked = true,
}: {
  stages: ArenaStagesOut | null | undefined;
  liveLocked?: boolean;
}) {
  return (
    <ol aria-label="Étages de l'arène" className="flex flex-col gap-2 md:flex-row md:items-stretch">
      {STAGES.map((stage, i) => {
        const Icon = stage.icon;
        const locked = stage.key === "live" && liveLocked;
        const count = stages?.[stage.key];
        return (
          <li key={stage.key} className="flex flex-col items-center gap-2 md:flex-1 md:flex-row">
            <div
              role="group"
              aria-label={`Étage ${stage.step} : ${stage.label}`}
              className={cn(
                "w-full flex-1 rounded-lg border border-border bg-card p-4 shadow-sm",
                locked && "border-dashed bg-muted/40",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  Étage {stage.step}
                </span>
                {locked && (
                  <Badge variant="warning" className="gap-1">
                    <Lock className="h-3 w-3" aria-hidden="true" />
                    interrupteur éteint
                  </Badge>
                )}
              </div>
              <p className="mt-2 text-sm font-semibold">{stage.label}</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums">
                {fmtCount(count)}
                <span className="ml-1 text-xs font-normal text-muted-foreground">
                  {count === 1 ? "agent" : "agents"}
                </span>
              </p>
              <p className="mt-1 text-xs text-muted-foreground">{stage.hint}</p>
            </div>
            {i < STAGES.length - 1 && (
              <ChevronRight
                className="h-5 w-5 shrink-0 rotate-90 text-muted-foreground md:rotate-0"
                aria-hidden="true"
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}
