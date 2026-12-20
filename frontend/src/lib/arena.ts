// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Libelles et formats de l'application AI Arena (codes du backend vers le francais).
import type { ArenaGenerationSummaryOut } from "@/api/arena";

export const VERDICT_LABEL: Record<string, string> = {
  promote: "promu",
  mutate: "en mutation",
  kill: "tué",
};

export const VERDICT_OPTIONS = [
  { value: "promote", label: "Promus" },
  { value: "mutate", label: "En mutation" },
  { value: "kill", label: "Tués" },
] as const;

export const STAGE_LABEL: Record<number, string> = {
  1: "historique",
  2: "Fake Engine",
  3: "réel",
};

export const ORIGIN_LABEL: Record<string, string> = {
  seed: "graine",
  mutation: "mutation",
  crossover: "croisement",
  ai_engine: "AI-Engine",
  witness: "témoin",
};

export const AGENT_STATUS_LABEL: Record<string, string> = {
  alive: "vivant",
  killed: "éliminé",
  retired: "retiré",
  ready_for_live: "prêt pour le réel",
};

export const GENERATION_STATUS_LABEL: Record<string, string> = {
  running: "en cours",
  done: "terminée",
  failed: "en échec",
};

export const COMPOSITION_LABEL: Record<string, string> = {
  survivor: "Survivants repris",
  mutation: "Mutations",
  crossover: "Croisements",
  seed: "Graines aléatoires",
  ai_engine: "Propositions AI-Engine",
  witness: "Témoins",
};

export const BASIS_LABEL: Record<string, string> = {
  survivors: "survivants de la génération précédente",
  top_score: "meilleurs scores de la génération précédente (aucun survivant)",
  none: "population initiale aléatoire",
};

export const VAULT_STATE_LABEL: Record<string, string> = {
  pass: "réussi",
  near_miss: "raté de peu",
  fail: "raté",
  missing: "non évalué",
  skipped: "non testé",
  consumed: "déjà consommé par la lignée",
};

export const SIM_PASS_LABEL: Record<string, string> = {
  fine: "passe fine",
  fast: "passe rapide",
};

export const DURATION_LABEL: Record<string, string> = {
  compose: "Composition",
  load: "Chargement",
  fast: "Passe rapide",
  fine: "Passe fine",
  judge_first: "Juge (1er tour)",
  neighbors_vault: "Voisins et coffre-fort",
  judge_second: "Juge (2e tour)",
  persist: "Enregistrement",
  total: "Total",
};

export function stageLabel(stage: number | null | undefined): string {
  if (stage === null || stage === undefined) return "-";
  const name = STAGE_LABEL[stage];
  return name ? `Étage ${stage} : ${name}` : `Étage ${stage}`;
}

/** Duree lisible : secondes, minutes, heures. */
export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "-";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const min = Math.floor(s / 60);
  if (min < 60) return `${min} min ${String(s % 60).padStart(2, "0")}`;
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
}

/** Score du juge (sans unite). */
export function fmtScore(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  return new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 3,
  }).format(v);
}

/** Date d'un run (AAAA-MM-JJ) au format francais court. */
export function fmtRunDate(runDate: string | null | undefined): string {
  if (!runDate) return "-";
  const [y, m, d] = runDate.split("-");
  return y && m && d ? `${d}/${m}/${y}` : runDate;
}

/** Date du run, suivie du tour quand il y en a plusieurs le meme jour (ADR-033). */
export function fmtRunRound(
  runDate: string | null | undefined,
  roundNo: number | null | undefined,
): string {
  const date = fmtRunDate(runDate);
  return roundNo && roundNo > 1 ? `${date}, tour ${roundNo}` : date;
}

/** Libelle du bouton selon les tours deja faits aujourd'hui (ADR-033). */
export function runButtonLabel(done: number, perDay: number): string {
  if (done <= 0) return "Lancer la génération du jour";
  if (done >= perDay) return `Tours du jour faits (${done}/${perDay})`;
  return `Lancer un tour supplémentaire (${done + 1}/${perDay})`;
}

/** Repartition des verdicts d'une generation ; les agents de la passe rapide sont des tues. */
export function verdictCounts(gen: Pick<ArenaGenerationSummaryOut, "verdicts" | "fast_only">): {
  promote: number;
  mutate: number;
  kill: number;
} {
  return {
    promote: gen.verdicts.promote ?? 0,
    mutate: gen.verdicts.mutate ?? 0,
    kill: (gen.verdicts.kill ?? 0) + (gen.fast_only ?? 0),
  };
}

// --- zoo de modeles (lot 10.3) ---

export const MODEL_STATUS_LABEL: Record<string, string> = {
  active: "actif",
  candidate: "candidat",
  retired: "retiré",
};

export const MODEL_KIND_LABEL: Record<string, string> = {
  forecast: "prévision",
  sentiment: "sentiment",
};

export const MODEL_FAMILY_LABEL: Record<string, string> = {
  kronos: "Kronos",
  chronos: "Chronos",
  cryptobert: "CryptoBERT",
  lightgbm: "LightGBM",
};

export const CUTOFF_KIND_LABEL: Record<string, string> = {
  documented: "documentée",
  upper_bound: "borne supérieure (date de publication des poids)",
  unknown: "inconnue, limité à l'étage 2",
  walk_forward: "entraîné en walk-forward : fin du dernier entraînement",
};

/** Date ISO du backend lue en UTC (une date sans fuseau est consideree UTC). */
function parseUtc(iso: string): Date {
  return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : `${iso}Z`);
}

/** Date UTC courte (JJ/MM/AAAA), suivie de l'heure UTC si elle n'est pas minuit. */
export function fmtUtcDate(iso: string | null | undefined, withTime = true): string {
  if (!iso) return "-";
  const d = parseUtc(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (n: number) => String(n).padStart(2, "0");
  const day = `${p(d.getUTCDate())}/${p(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}`;
  if (!withTime || (d.getUTCHours() === 0 && d.getUTCMinutes() === 0)) return day;
  return `${day} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
}

/** Nombre signe au format francais (+0,12 ; -0,3). */
export function fmtSigned(v: number | null | undefined, digits = 3): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  const s = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits }).format(Math.abs(v));
  return `${v > 0 ? "+" : v < 0 ? "-" : ""}${s}`;
}

/** Fraction signee en pourcentage (+1,25 % ; -0,40 %). */
export function fmtSignedPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  const s = (Math.abs(v) * 100).toFixed(digits).replace(".", ",");
  return `${v > 0 ? "+" : v < 0 ? "-" : ""}${s} %`;
}

/** Nom lisible d'un modele : dernier segment de l'identifiant Hugging Face. */
export function modelName(m: { repo_id: string; key: string }): string {
  return m.repo_id.split("/").pop() || m.key;
}

/** Libelle des series couvertes : paires pour une prevision, actifs pour le sentiment. */
export function seriesLabel(kind: string, n: number): string {
  const unit = kind === "sentiment" ? "actif" : "paire";
  return `${new Intl.NumberFormat("fr-FR").format(n)} ${unit}${n > 1 ? "s" : ""}`;
}

/** Commande a lancer quand le zoo est vide (torch absent ou poids non telecharges). */
export const MODELS_MISSING_HINT =
  "Le backend n'a pas encore torch ou les poids ne sont pas téléchargés : reconstruisez l'image Docker du control plane, puis lancez scripts/arena_models_pull.py.";

// --- etage 2, Fake Engine de l'arene (lot 10.10) ---

/** Statut "pret pour le reel" : criteres de l'etage 3 remplis, etage 3 bloque. */
export const READY_FOR_LIVE = "ready_for_live";

export const PAPER_ORDER_STATUS_LABEL: Record<string, string> = {
  open: "ouvert",
  filled: "exécuté",
  cancelled: "annulé",
  rejected: "rejeté",
};

export const PAPER_ORDER_REASON_LABEL: Record<string, string> = {
  entry: "entrée",
  signal: "sortie sur signal",
  signal_timeout: "signal non rempli, sortie au marché",
  signal_rejected: "post-only rejeté, sortie au marché",
  stop: "stop",
  take_profit: "prise de profit",
  max_hold: "durée maximale",
  expired: "expiré sans être traversé",
  rejected: "rejeté (post-only)",
  pending: "en attente",
};

export const BOOK_CLOSED_REASON_LABEL: Record<string, string> = {
  drawdown: "drawdown au-delà de la limite du juge",
  clear_failure: "échec net",
  expired: "étage 2 expiré",
  window_cap: "fenêtre maximale atteinte, nouveau livre",
  left_stage2: "sorti de l'étage 2",
};

/** Jours avec une decimale (5,0 ; 12,3). */
export function fmtDays(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  return new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(v);
}

/** Part d'un objectif atteinte, bornee a 100 % (barres de progression). */
export function progressShare(
  value: number | null | undefined,
  target: number | null | undefined,
): number {
  if (!value || !target || target <= 0) return 0;
  return Math.max(0, Math.min(1, value / target));
}
