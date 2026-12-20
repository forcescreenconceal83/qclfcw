// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { ArenaSpan, ArenaWindowsOut } from "@/api/arena";
import { cn } from "@/lib/utils";

function ms(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t;
}

function fmtDay(t: number): string {
  return new Date(t).toLocaleDateString("fr-FR", { dateStyle: "short" });
}

function spanText(span: ArenaSpan): string {
  const a = ms(span[0]);
  const b = ms(span[1]);
  return a !== null && b !== null ? `du ${fmtDay(a)} au ${fmtDay(b)}` : "dates inconnues";
}

function Bar({
  span,
  min,
  max,
  className,
  label,
}: {
  span: ArenaSpan;
  min: number;
  max: number;
  className: string;
  label: string;
}) {
  const a = ms(span[0]);
  const b = ms(span[1]);
  if (a === null || b === null || max <= min) return null;
  const left = ((a - min) / (max - min)) * 100;
  const width = Math.max(0.5, ((b - a) / (max - min)) * 100);
  const title = `${label} ${spanText(span)}`;
  return (
    <div
      role="img"
      aria-label={title}
      title={title}
      className={cn("absolute top-0 h-full rounded-sm", className)}
      style={{ left: `${left}%`, width: `${width}%` }}
    />
  );
}

/** Frise des fenetres d'une generation : selection, test (par pli) et coffre-fort. */
export function WindowsTimeline({ windows }: { windows: ArenaWindowsOut }) {
  const all = [
    ms(windows.start),
    ms(windows.end),
    ...windows.folds.flatMap((f) => [...f.selection, ...f.test].map(ms)),
    ...windows.vault.map(ms),
  ].filter((t): t is number => t !== null);
  if (all.length < 2) {
    return <p className="text-sm text-muted-foreground">Fenêtres non renseignées.</p>;
  }
  const min = Math.min(...all);
  const max = Math.max(...all);
  return (
    <div className="space-y-2">
      <div className="space-y-1.5">
        {windows.folds.map((f, i) => (
          <div key={i} className="flex items-center gap-2">
            <span className="w-14 shrink-0 text-xs text-muted-foreground">Pli {i + 1}</span>
            <div className="relative h-3 flex-1 rounded-sm bg-muted">
              <Bar
                span={f.selection}
                min={min}
                max={max}
                className="bg-sky-400/70"
                label="Sélection"
              />
              <Bar span={f.test} min={min} max={max} className="bg-primary" label="Test" />
            </div>
          </div>
        ))}
        {windows.vault.length > 0 && (
          <div className="flex items-center gap-2">
            <span className="w-14 shrink-0 text-xs text-muted-foreground">Coffre</span>
            <div className="relative h-3 flex-1 rounded-sm bg-muted">
              <Bar
                span={windows.vault}
                min={min}
                max={max}
                className="bg-accent"
                label="Coffre-fort"
              />
            </div>
          </div>
        )}
      </div>
      <div className="flex justify-between pl-16 text-[11px] tabular-nums text-muted-foreground">
        <span>{fmtDay(min)}</span>
        <span>{fmtDay(max)}</span>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
        <span className="flex items-center gap-1">
          <span className="h-2 w-3 rounded-sm bg-sky-400/70" aria-hidden="true" /> sélection
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2 w-3 rounded-sm bg-primary" aria-hidden="true" /> test
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2 w-3 rounded-sm bg-accent" aria-hidden="true" /> coffre-fort (jamais
          vu pendant la sélection)
        </span>
      </div>
    </div>
  );
}
