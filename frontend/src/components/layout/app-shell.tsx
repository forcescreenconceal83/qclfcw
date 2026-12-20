// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { useHealth, useMode, usePortfolio } from "@/api/hooks";
import { ModePill } from "@/components/mode-pill";
import { BackendStatus } from "@/components/backend-status";
import { TopBarActions } from "@/components/layout/top-bar-actions";
import { AppSwitcher } from "@/components/layout/app-switcher";
import { WalletDialog } from "@/components/revolutx/wallet-dialog";
import { WalletDialogContext } from "@/lib/wallet-dialog";
import { cn } from "@/lib/utils";
import {
  appForPath,
  DEFAULT_APP,
  getApp,
  loadLastApp,
  saveLastApp,
  SHARED_ITEMS,
  type AppId,
  type NavItem,
} from "@/lib/apps";

const LINK_CLASS = ({ isActive }: { isActive: boolean }) =>
  cn(
    "flex shrink-0 items-center gap-2 rounded-md px-3 py-2 text-sm whitespace-nowrap transition-colors",
    isActive
      ? "bg-primary/15 font-medium text-primary"
      : "text-muted-foreground hover:bg-muted hover:text-foreground",
  );

function NavLinks({ items }: { items: NavItem[] }) {
  return items.map(({ to, label, icon: Icon, end }) => (
    <NavLink key={to} to={to} end={end} className={LINK_CLASS}>
      <Icon className="h-4 w-4" aria-hidden="true" />
      <span>{label}</span>
    </NavLink>
  ));
}

/** Pages de l'application courante, puis les pages communes. */
function SideNav({ app }: { app: AppId }) {
  const def = getApp(app);
  return (
    <nav
      aria-label="Navigation principale"
      className="flex shrink-0 gap-1 overflow-x-auto border-b border-border bg-card px-2 py-1 md:w-52 md:flex-col md:border-b-0 md:border-r md:px-2 md:py-3"
    >
      <p className="hidden px-3 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase md:block">
        {def.label}
      </p>
      <NavLinks items={def.items} />
      <div
        role="separator"
        className="mx-1 w-px shrink-0 bg-border md:mx-3 md:my-2 md:h-px md:w-auto"
      />
      <NavLinks items={SHARED_ITEMS} />
    </nav>
  );
}

/** Application courante : celle du chemin, sinon la derniere ouverte (pages communes). */
function useCurrentApp(): AppId {
  const { pathname } = useLocation();
  const fromPath = appForPath(pathname);
  const [last, setLast] = useState<AppId>(() => loadLastApp() ?? DEFAULT_APP);
  useEffect(() => {
    if (fromPath && fromPath !== last) {
      setLast(fromPath);
      saveLastApp(fromPath);
    }
  }, [fromPath, last]);
  return fromPath ?? last;
}

/** Logo et mot-symbole "Maz CryptoBot" aux couleurs du logo (Crypto en vert). */
function Brand() {
  return (
    <h1 className="flex items-center gap-2 text-base font-bold tracking-tight">
      <img src="/brand/logo-mark-64.png" alt="" className="h-8 w-8" aria-hidden="true" />
      <span className="sr-only">Maz CryptoBot</span>
      <span aria-hidden="true">
        Maz<span className="text-primary">Crypto</span>Bot
      </span>
    </h1>
  );
}

export function KillSwitchBanner({ reason }: { reason: string | null }) {
  return (
    <div
      role="alert"
      className="flex w-full items-center gap-2 bg-negative-strong px-4 py-2 text-sm font-semibold text-white"
    >
      <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>KILL SWITCH ACTIF : {reason ?? "raison inconnue"}</span>
    </div>
  );
}

export function AppShell() {
  const health = useHealth();
  const portfolio = usePortfolio();
  const mode = useMode();
  const killSwitch = portfolio.data?.kill_switch_active ?? false;
  const currentMode = mode.data?.mode ?? health.data?.mode;
  const live = currentMode === "live";
  const [walletOpen, setWalletOpen] = useState(false);
  const openWallet = useCallback(() => setWalletOpen(true), []);
  const closeWallet = useCallback(() => setWalletOpen(false), []);
  const app = useCurrentApp();

  return (
    <WalletDialogContext.Provider value={openWallet}>
      <div className={cn("flex min-h-full flex-col", live && "border-t-4 border-negative")}>
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-card px-4 py-2">
          <div className="flex items-center gap-3">
            <Brand />
            <ModePill mode={currentMode} />
          </div>
          <div className="flex flex-wrap items-center justify-end gap-3">
            <BackendStatus health={health.data} error={health.isError} loading={health.isPending} />
            <TopBarActions onOpenWallet={openWallet} />
            <AppSwitcher current={app} />
          </div>
        </header>
        {live && (
          <div
            role="status"
            className="bg-negative/15 px-4 py-1 text-xs font-semibold text-negative"
          >
            MODE LIVE : les ordres sont reels. Retour en paper dans{" "}
            <Link to="/configuration" className="underline">
              Configuration
            </Link>
            .
          </div>
        )}
        {killSwitch && <KillSwitchBanner reason={portfolio.data?.kill_switch_reason ?? null} />}
        <div className="flex flex-1 flex-col md:flex-row">
          <SideNav app={app} />
          <main className="min-w-0 flex-1 p-4">
            <Outlet />
          </main>
        </div>
      </div>
      <WalletDialog open={walletOpen} onClose={closeWallet} />
    </WalletDialogContext.Provider>
  );
}
