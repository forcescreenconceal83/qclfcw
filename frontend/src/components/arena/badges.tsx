// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Badge, type BadgeProps } from "@/components/ui/badge";
import {
  GENERATION_STATUS_LABEL,
  MODEL_STATUS_LABEL,
  ORIGIN_LABEL,
  VERDICT_LABEL,
  stageLabel,
  verdictCounts,
} from "@/lib/arena";
import type { ArenaGenerationSummaryOut } from "@/api/arena";

const VERDICT_VARIANT: Record<string, BadgeProps["variant"]> = {
  promote: "positive",
  mutate: "warning",
  kill: "negative",
};

/** Verdict du juge : vert promu, orange en mutation, rouge tue. */
export function VerdictBadge({ verdict }: { verdict: string | null | undefined }) {
  if (!verdict) return <span className="text-muted-foreground">-</span>;
  return (
    <Badge variant={VERDICT_VARIANT[verdict] ?? "outline"}>
      {VERDICT_LABEL[verdict] ?? verdict}
    </Badge>
  );
}

export function StageBadge({ stage }: { stage: number | null | undefined }) {
  return <Badge variant={stage && stage >= 2 ? "default" : "outline"}>{stageLabel(stage)}</Badge>;
}

export function OriginBadge({ origin }: { origin: string }) {
  return <Badge variant="secondary">{ORIGIN_LABEL[origin] ?? origin}</Badge>;
}

const STATUS_VARIANT: Record<string, BadgeProps["variant"]> = {
  running: "warning",
  done: "positive",
  failed: "negative",
};

export function GenerationStatusBadge({ status }: { status: string }) {
  return (
    <Badge variant={STATUS_VARIANT[status] ?? "outline"}>
      {GENERATION_STATUS_LABEL[status] ?? status}
    </Badge>
  );
}

const MODEL_STATUS_VARIANT: Record<string, BadgeProps["variant"]> = {
  active: "positive",
  candidate: "secondary",
  retired: "negative",
};

/** Statut d'un modele du zoo : vert actif, gris candidat, rouge retire. */
export function ModelStatusBadge({ status }: { status: string }) {
  return (
    <Badge variant={MODEL_STATUS_VARIANT[status] ?? "outline"}>
      {MODEL_STATUS_LABEL[status] ?? status}
    </Badge>
  );
}

const BAR_PARTS = [
  { key: "promote", label: "promus", className: "bg-positive" },
  { key: "mutate", label: "en mutation", className: "bg-warning" },
  { key: "kill", label: "tués", className: "bg-negative/70" },
] as const;

/** Barre empilee simple de la repartition des verdicts d'une generation. */
export function VerdictBar({
  gen,
}: {
  gen: Pick<ArenaGenerationSummaryOut, "verdicts" | "fast_only">;
}) {
  const counts = verdictCounts(gen);
  const total = counts.promote + counts.mutate + counts.kill;
  const text = BAR_PARTS.map((p) => `${counts[p.key]} ${p.label}`).join(", ");
  if (total === 0) return <span className="text-xs text-muted-foreground">-</span>;
  return (
    <div className="min-w-32 space-y-1">
      <div
        role="img"
        aria-label={`Verdicts : ${text}`}
        title={text}
        className="flex h-2 w-full overflow-hidden rounded-full bg-muted"
      >
        {BAR_PARTS.map((p) =>
          counts[p.key] > 0 ? (
            <div
              key={p.key}
              className={p.className}
              style={{ width: `${(counts[p.key] / total) * 100}%` }}
            />
          ) : null,
        )}
      </div>
      <div className="flex gap-2 text-[11px] tabular-nums text-muted-foreground">
        <span className="text-positive">{counts.promote}</span>
        <span className="text-warning">{counts.mutate}</span>
        <span className="text-negative">{counts.kill}</span>
      </div>
    </div>
  );
}
