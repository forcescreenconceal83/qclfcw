// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link } from "react-router-dom";
import { Radio, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";

/** Pastille de mode, toujours visible : PAPER (vert) ou LIVE (rouge). Clic : Configuration. */
export function ModePill({ mode, className }: { mode: string | undefined; className?: string }) {
  const live = mode === "live";
  const unknown = mode === undefined;
  return (
    <Link
      to="/configuration"
      aria-label={live ? "Mode live, argent reel" : "Mode paper, simulation"}
      data-mode={mode ?? "unknown"}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold tracking-wide uppercase",
        live && "border-negative-strong bg-negative-strong text-white",
        !live && !unknown && "border-positive/60 bg-positive/15 text-positive",
        unknown && "border-border bg-muted text-muted-foreground",
        className,
      )}
    >
      {live ? (
        <Radio className="h-3.5 w-3.5" aria-hidden="true" />
      ) : (
        <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      {live ? "LIVE" : unknown ? "mode ?" : "PAPER (dry-run)"}
    </Link>
  );
}
