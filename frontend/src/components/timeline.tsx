// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { TimelineEvent } from "@/api/types";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { EmptyState } from "@/components/format";
import { fmtDate } from "@/lib/utils";

const KIND_VARIANT: Record<string, BadgeProps["variant"]> = {
  open: "positive",
  order: "outline",
  reduce: "warning",
  close: "secondary",
};

export function Timeline({ events }: { events: TimelineEvent[] }) {
  if (events.length === 0) return <EmptyState>Aucun événement.</EmptyState>;
  return (
    <ol className="relative ml-2 border-l border-border pl-4">
      {events.map((e, i) => {
        const details = Object.entries(e.details ?? {});
        return (
          <li key={`${e.ts}-${i}`} className="relative pb-4 last:pb-0">
            <span
              className="absolute top-1.5 -left-[21px] h-2.5 w-2.5 rounded-full border-2 border-card bg-primary"
              aria-hidden="true"
            />
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-xs whitespace-nowrap text-muted-foreground">
                {fmtDate(e.ts)}
              </span>
              <Badge variant={KIND_VARIANT[e.kind] ?? "outline"}>{e.kind}</Badge>
              <span>{e.label}</span>
            </div>
            {details.length > 0 && (
              <div className="mt-1 font-mono text-xs text-muted-foreground">
                {details.map(([k, v]) => (
                  <span key={k} className="mr-3">
                    {k}={typeof v === "object" ? JSON.stringify(v) : String(v)}
                  </span>
                ))}
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
