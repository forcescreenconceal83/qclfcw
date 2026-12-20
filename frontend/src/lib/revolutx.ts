// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { BadgeProps } from "@/components/ui/badge";
import type {
  RevolutXBacktestBrief,
  RevolutXProfitDay,
  RevolutXRecommendation,
  RevolutXRule,
  RevolutXStance,
} from "@/api/types";
import { fmtPct, fmtUsd } from "@/lib/utils";

export const STANCE_LABEL: Record<RevolutXStance, string> = {
  strong_buy: "Achat fort",
  buy: "Achat",
  hold: "Conserver",
  reduce: "Réduire",
  exit: "Sortir",
  unknown: "Indéterminé",
  satellite: "Satellite",
  opportunity: "Opportunité",
};

export const STANCE_VARIANT: Record<RevolutXStance, BadgeProps["variant"]> = {
  strong_buy: "positive",
  buy: "positive",
  hold: "secondary",
  reduce: "warning",
  exit: "negative",
  unknown: "outline",
  satellite: "outline",
  opportunity: "warning",
};

export const RULE_LABEL: Record<RevolutXRule, string> = {
  hard_stop: "Stop dur",
  stop_loss: "Stop loss",
  trend_exit: "Sortie de tendance",
  trend_reduce: "Réduction défensive",
  concentration: "Concentration",
  trend_buy: "Tendance haussière",
  satellite_buy: "Candidat satellite",
  opportunity_buy: "Opportunité spéculative",
};

export const ENGINE_LABEL: Record<string, string> = {
  spot_advisor: "Conseiller spot (règles pures)",
  freqtrade: "Stratégies du labo Freqtrade",
  core: "Core funding arb (données Bybit)",
  veille: "Agent de veille (sentiment)",
  satellite: "Pipeline satellite",
  risk: "Risk et kill switch",
  news: "Agent news (LLM, entrée prudente)",
  backtest: "Backtest du conseiller",
};

/** Phrase courte d'une recommandation : "Vendre 120,00 $US de SOL". */
export function recommendationTitle(
  r: Pick<RevolutXRecommendation, "action" | "amount_usd" | "asset">,
) {
  const verb = r.action === "sell" ? "Vendre" : "Acheter";
  return `${verb} ${fmtUsd(r.amount_usd)} de ${r.asset}`;
}

/** Ordre de grandeur de la quantite, adapte au prix de l'actif. */
export function fmtQty(qty: number): string {
  const digits = qty >= 1000 ? 0 : qty >= 1 ? 4 : 8;
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits }).format(qty);
}

/** Libelle du signal d'une composante de tendance (+1 / 0 / -1). */
export function componentLabel(v: number | undefined): {
  text: string;
  variant: BadgeProps["variant"];
} {
  if (v === undefined) return { text: "?", variant: "outline" };
  if (v > 0) return { text: "haussier", variant: "positive" };
  if (v < 0) return { text: "baissier", variant: "negative" };
  return { text: "neutre", variant: "secondary" };
}

export function fmtScore(score: number | null | undefined): string {
  if (score === null || score === undefined) return "-";
  const s = score.toFixed(2).replace(".", ",");
  return score > 0 ? `+${s}` : s;
}

/** Message honnete sur la valeur des regles, a partir du dernier backtest. */
export function backtestMessage(bt: RevolutXBacktestBrief | null): {
  tone: "warning" | "positive" | "info";
  title: string;
  body: string;
} {
  if (!bt) {
    return {
      tone: "info",
      title: "Règles non backtestées",
      body: "Aucun backtest du conseiller n'est enregistré : lancer make backtest-revolutx avant de suivre ces conseils.",
    };
  }
  const period = bt.start && bt.end ? `du ${bt.start} au ${bt.end}` : "sur l'historique disponible";
  const basket = bt.benchmarks.basket;
  const btc = bt.benchmarks.btc;
  const refs = [
    basket ? `panier en hold ${fmtPct(basket.total_return, 1)}` : null,
    btc ? `BTC hold ${fmtPct(btc.total_return, 1)}` : null,
  ]
    .filter(Boolean)
    .join(", ");
  const perf = `Backtest ${period} : ${fmtPct(bt.total_return, 1)} (max drawdown ${fmtPct(bt.max_drawdown, 0)})${refs ? ` contre ${refs}` : ""}.`;
  if (bt.verdict === "positive") {
    return { tone: "positive", title: "Règles à espérance positive en backtest", body: perf };
  }
  if (bt.verdict === "defensive") {
    return {
      tone: "warning",
      title: "Garde-fou, pas une source de rendement",
      body: `${perf} Les règles ont limité les pertes face aux altcoins mais n'ont pas d'espérance positive démontrée.`,
    };
  }
  return {
    tone: "warning",
    title: "Règles sans espérance positive",
    body: `${perf} À utiliser avec prudence.`,
  };
}

export type ProfitRange = "30" | "90" | "all";

/** Derniers jours de la serie ; le cumul reste celui depuis le premier ordre. */
export function sliceRange(rows: RevolutXProfitDay[], range: ProfitRange): RevolutXProfitDay[] {
  if (range === "all") return rows;
  return rows.slice(-Number(range));
}

export const COHERENCE: Record<
  "coherent" | "prudence" | "contradiction",
  { label: string; variant: BadgeProps["variant"] }
> = {
  coherent: { label: "news cohérentes", variant: "positive" },
  prudence: { label: "prudence", variant: "warning" },
  contradiction: { label: "news contraires", variant: "negative" },
};

export const EXECUTION_PRESETS = [25, 50, 75, 100] as const;

/** Montant d'une part de recommandation, arrondi au centime (meme regle que le serveur). */
export function scaledAmount(amountUsd: number, pct: number): number {
  return Math.round(amountUsd * pct) / 100;
}

/** Pourcentage borne entre 1 et 100, entier. */
export function clampPct(value: number): number {
  if (!Number.isFinite(value)) return 100;
  return Math.min(100, Math.max(1, Math.round(value)));
}

export const TIER_LABEL: Record<string, string> = {
  exchange: "Annonce d'exchange",
  aggregator: "Agrégateur",
  data: "Données",
  media: "Média",
  newsletter: "Newsletter",
  social: "Réseau social (sentiment)",
};

export const QUANT_LABEL: Record<string, string> = {
  momentum: "Momentum relatif",
  volume: "Croissance du volume",
  fundamentals: "Fondamentaux DefiLlama",
  catalyst: "Listing récent",
  dev: "Activité GitHub",
};

export function isOpportunityRule(rule: string): boolean {
  return rule === "opportunity_buy";
}
