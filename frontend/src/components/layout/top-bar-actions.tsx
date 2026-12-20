// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { NavLink } from "react-router-dom";
import { Settings, Wallet } from "lucide-react";
import { cn } from "@/lib/utils";

const ICON_BUTTON =
  "inline-flex h-9 w-9 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** Icones a droite de la barre du haut : wallet Revolut X (dialog) et Configuration (page). */
export function TopBarActions({ onOpenWallet }: { onOpenWallet: () => void }) {
  return (
    <div className="flex items-center gap-1">
      <button
        type="button"
        onClick={onOpenWallet}
        aria-label="Wallet Revolut X"
        title="Wallet Revolut X"
        className={cn(ICON_BUTTON, "hover:text-accent")}
      >
        <Wallet className="h-5 w-5" aria-hidden="true" />
      </button>
      <NavLink
        to="/configuration"
        aria-label="Configuration"
        title="Configuration"
        className={({ isActive }) =>
          cn(ICON_BUTTON, isActive && "bg-primary/15 text-primary ring-1 ring-primary/60")
        }
      >
        <Settings className="h-5 w-5" aria-hidden="true" />
      </NavLink>
    </div>
  );
}
