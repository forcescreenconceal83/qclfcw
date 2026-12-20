// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Les quatre applications de l'interface et leurs pages (navigation uniquement).
import {
  BookOpen,
  Bot,
  Boxes,
  BrainCircuit,
  CandlestickChart,
  Database,
  Dna,
  FileSearch,
  FlaskConical,
  FlaskRound,
  Layers,
  LayoutDashboard,
  Newspaper,
  ScrollText,
  SlidersHorizontal,
  Sparkles,
  Swords,
  Trophy,
  type LucideIcon,
} from "lucide-react";

export type AppId = "revolutx" | "autobot" | "fake-engine" | "arena";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Actif seulement sur le chemin exact (accueil prefixe des autres pages de l'application). */
  end?: boolean;
}

export interface AppDef {
  id: AppId;
  label: string;
  icon: LucideIcon;
  /** Page ouverte quand on bascule sur l'application. */
  home: string;
  items: NavItem[];
}

export const APPS: AppDef[] = [
  {
    id: "revolutx",
    label: "Revolut X",
    icon: CandlestickChart,
    home: "/revolut-x",
    items: [{ to: "/revolut-x", label: "Revolut X", icon: CandlestickChart }],
  },
  {
    id: "autobot",
    label: "AutoCryptoBot",
    icon: Bot,
    home: "/autobot",
    items: [{ to: "/autobot", label: "AutoCryptoBot", icon: Bot }],
  },
  {
    id: "fake-engine",
    label: "Fake Engine",
    icon: FlaskRound,
    home: "/dashboard",
    items: [
      { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { to: "/positions", label: "Positions", icon: Layers },
      { to: "/candidats", label: "Candidats", icon: Sparkles },
      { to: "/journal", label: "Journal", icon: ScrollText },
      { to: "/backtests", label: "Backtests", icon: FlaskConical },
      { to: "/post-mortem", label: "Post-mortem", icon: FileSearch },
    ],
  },
  {
    id: "arena",
    label: "AI Arena",
    icon: Swords,
    home: "/arena",
    // La fiche agent (/arena/agents/:id) n'est pas dans la navigation.
    items: [
      { to: "/arena", label: "Vue d'ensemble", icon: LayoutDashboard, end: true },
      { to: "/arena/classement", label: "Classement", icon: Trophy },
      { to: "/arena/generations", label: "Générations", icon: Dna },
      { to: "/arena/modeles", label: "Modèles", icon: Boxes },
      { to: "/arena/ai-engine", label: "AI-Engine", icon: BrainCircuit },
      { to: "/arena/donnees", label: "Données", icon: Database },
      { to: "/arena/reglages", label: "Réglages", icon: SlidersHorizontal },
    ],
  },
];

/** Pages communes, visibles dans toutes les applications. */
export const SHARED_ITEMS: NavItem[] = [
  { to: "/news", label: "News", icon: Newspaper },
  { to: "/guide", label: "Guide", icon: BookOpen },
];

export const DEFAULT_APP: AppId = "revolutx";

/** Application proprietaire d'un chemin, ou null pour une page commune ou inconnue. */
export function appForPath(pathname: string): AppId | null {
  for (const app of APPS) {
    for (const item of app.items) {
      if (pathname === item.to || pathname.startsWith(`${item.to}/`)) return app.id;
    }
  }
  return null;
}

export function getApp(id: AppId): AppDef {
  return APPS.find((a) => a.id === id) ?? APPS[0];
}

const STORAGE_KEY = "maz.app";

/** Derniere application ouverte (confort local, peut etre indisponible). */
export function loadLastApp(): AppId | null {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    return APPS.some((a) => a.id === v) ? (v as AppId) : null;
  } catch {
    return null;
  }
}

export function saveLastApp(id: AppId): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, id);
  } catch {
    // stockage indisponible : on garde seulement l'etat en memoire
  }
}
