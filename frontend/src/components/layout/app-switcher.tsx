// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link } from "react-router-dom";
import { APPS, type AppId } from "@/lib/apps";
import { cn } from "@/lib/utils";

/** Bascule entre les applications, tout a droite de la barre du haut. */
export function AppSwitcher({ current }: { current: AppId }) {
  return (
    <nav
      aria-label="Application"
      className="flex items-center rounded-lg border border-border bg-muted/50 p-0.5"
    >
      {APPS.map(({ id, label, icon: Icon, home }) => {
        const active = id === current;
        return (
          <Link
            key={id}
            to={home}
            aria-current={active ? "page" : undefined}
            title={label}
            className={cn(
              "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              active
                ? "bg-primary/15 font-medium text-primary"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span className={cn(!active && "sr-only sm:not-sr-only")}>{label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
