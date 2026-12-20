// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { apiErrorMessage } from "@/api/client";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { signClass } from "@/lib/format";
import { cn, fmtPct, fmtUsd } from "@/lib/utils";

/** Montant USD colore selon le signe. */
export function PnlValue({
  value,
  digits = 2,
  className,
}: {
  value: number | null | undefined;
  digits?: number;
  className?: string;
}) {
  return (
    <span className={cn("tabular-nums", signClass(value), className)}>{fmtUsd(value, digits)}</span>
  );
}

/** Pourcentage colore selon le signe. */
export function PctValue({
  value,
  digits = 2,
  className,
}: {
  value: number | null | undefined;
  digits?: number;
  className?: string;
}) {
  return (
    <span className={cn("tabular-nums", signClass(value), className)}>{fmtPct(value, digits)}</span>
  );
}

const ENGINE_STATUS_VARIANT: Record<string, BadgeProps["variant"]> = {
  running: "positive",
  stopped: "secondary",
  error: "negative",
  unknown: "warning",
  starting: "warning",
  stopping: "warning",
};

export function EngineStatusBadge({ status }: { status: string }) {
  return <Badge variant={ENGINE_STATUS_VARIANT[status] ?? "warning"}>{status}</Badge>;
}

const POSITION_STATUS_VARIANT: Record<string, BadgeProps["variant"]> = {
  open: "positive",
  closed: "secondary",
  reducing: "warning",
};

export function PositionStatusBadge({ status }: { status: string }) {
  const label = status === "open" ? "ouverte" : status === "closed" ? "fermee" : status;
  return <Badge variant={POSITION_STATUS_VARIANT[status] ?? "outline"}>{label}</Badge>;
}

export function ModeBadge({ mode }: { mode: string }) {
  return <Badge variant={mode === "live" ? "negative" : "outline"}>{mode}</Badge>;
}

export function KpiTile({
  label,
  value,
  sub,
  className,
}: {
  label: React.ReactNode;
  value: React.ReactNode;
  sub?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("rounded-lg border border-border bg-card p-3", className)}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-lg font-semibold tabular-nums">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-muted-foreground">{sub}</div>}
    </div>
  );
}

export function EmptyState({ children }: { children: React.ReactNode }) {
  return <p className="py-6 text-center text-sm text-muted-foreground">{children}</p>;
}

export function ErrorState({ error }: { error: unknown }) {
  const msg = apiErrorMessage(error);
  return <p className="py-6 text-center text-sm text-negative">Erreur : {msg || "inconnue"}</p>;
}
