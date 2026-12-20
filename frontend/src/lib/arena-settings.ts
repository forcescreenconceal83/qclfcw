// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Champs de la page Reglages de l'arene : libelles, explications, groupes et validation.
// Les bornes viennent du backend (GET /arena/settings, champ bounds) : la validation cote client
// reprend exactement celles de Pydantic, plus les memes contraintes croisees.
import type {
  ArenaSettingBound,
  ArenaSettingsIn,
  ArenaSettingsOut,
  ArenaSettingsSet,
} from "@/api/arena-settings";

export type SettingScope = "judge" | "nightly";

export type SettingGroupId = "eliminatoires" | "poids" | "verdicts" | "anti" | "nightly";

export interface SettingSpec {
  scope: SettingScope;
  /** Cle plate du backend : "min_trades", "weights.dsr", "size"... */
  key: string;
  label: string;
  help: string;
  /** Valeur exprimee en fraction : affiche l'equivalent en pourcentage. */
  pct?: boolean;
  unit?: string;
  /**
   * Sens dans lequel la valeur assouplit un garde-fou anti-hasard ("up" : l'augmenter
   * assouplit). Sert a avertir avant l'enregistrement.
   */
  loosens?: "up" | "down";
}

export interface SettingGroup {
  id: SettingGroupId;
  title: string;
  description: string;
  fields: SettingSpec[];
}

export const SETTING_GROUPS: SettingGroup[] = [
  {
    id: "eliminatoires",
    title: "Éliminatoires",
    description:
      "Un seul échec suffit pour tuer l'agent. Ces seuils s'appliquent aux fenêtres de test, jamais à la fenêtre de sélection.",
    fields: [
      {
        scope: "judge",
        key: "min_trades",
        label: "Trades minimum",
        help: "Nombre de trades cumulés sur les fenêtres de test. En dessous, le résultat tient du hasard.",
        unit: "trades",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "max_drawdown",
        label: "Drawdown maximal",
        help: "Perte maximale depuis un sommet, en fraction (0,15 = 15 %). Au-delà, l'agent est tué.",
        pct: true,
        loosens: "up",
      },
      {
        scope: "judge",
        key: "max_pbo",
        label: "Probabilité de surapprentissage maximale",
        help: "Part des découpages où l'agent, bon en échantillon, retombe sous la médiane hors échantillon (PBO, 10 % comme FinRL-Crypto).",
        pct: true,
        loosens: "up",
      },
    ],
  },
  {
    id: "poids",
    title: "Poids du score",
    description:
      "Le score de classement additionne six composantes ramenées entre 0 et 1, pondérées puis normalisées par la somme des poids.",
    fields: [
      {
        scope: "judge",
        key: "weights.dsr",
        label: "Sharpe déflaté",
        help: "Probabilité que le Sharpe dépasse ce que le hasard donne après tous les essais déjà faits. Principal garde-fou anti-hasard du score.",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "weights.sharpe",
        label: "Sharpe hors échantillon",
        help: "Sharpe annualisé des fenêtres de test chaînées, divisé par la cible ci-dessous.",
      },
      {
        scope: "judge",
        key: "weights.loo",
        label: "Sharpe en retirant une fenêtre",
        help: "Pire Sharpe obtenu en retirant chaque fenêtre de test à tour de rôle : pénalise l'agent qui ne gagne que sur une période.",
      },
      {
        scope: "judge",
        key: "weights.robustness",
        label: "Robustesse aux voisins",
        help: "Médiane des Sharpe des génomes voisins (petits décalages de paramètres) rapportée à celui de l'agent.",
      },
      {
        scope: "judge",
        key: "weights.regimes",
        label: "Tenue par régime",
        help: "Part des régimes de marché actifs (haussier, baissier, range) où l'agent gagne.",
      },
      {
        scope: "judge",
        key: "weights.windows",
        label: "Fenêtres gagnantes",
        help: "Part des fenêtres de test où le rendement net est positif.",
      },
      {
        scope: "judge",
        key: "sharpe_target",
        label: "Sharpe cible",
        help: "Sharpe annualisé qui vaut 1 dans les composantes Sharpe et Sharpe en retirant une fenêtre.",
      },
    ],
  },
  {
    id: "verdicts",
    title: "Verdicts et coffre-fort",
    description:
      "PROMOUVOIR exige les éliminatoires, le score de promotion, aucune fragilité et le coffre-fort réussi. MUTER entre les deux seuils. TUER sinon.",
    fields: [
      {
        scope: "judge",
        key: "promote_score",
        label: "Score de promotion",
        help: "Score minimum pour être promu à l'étage 2 (si le coffre-fort est réussi).",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "mutate_score",
        label: "Score de mutation",
        help: "Score minimum pour muter au lieu d'être tué. Doit rester au plus égal au score de promotion.",
      },
      {
        scope: "judge",
        key: "vault_days",
        label: "Durée du coffre-fort",
        help: "Derniers jours de la période, jamais utilisés pour la sélection : l'examen final des candidats.",
        unit: "jours",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "vault_cooldown_days",
        label: "Attente avant un nouveau coffre-fort",
        help: "Une famille qui a passé le coffre-fort doit attendre ce nombre de jours avant d'y revenir pour être promue. Plus court : promotions plus rapides, mais coffre-fort en partie déjà vu. Au plus la durée du coffre-fort.",
        unit: "jours",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "vault_near_miss",
        label: "Tolérance du coffre-fort",
        help: "Écart toléré sous le seuil au coffre-fort pour muter au lieu d'être tué (fraction, 0,01 = 1 %).",
        pct: true,
        loosens: "up",
      },
    ],
  },
  {
    id: "anti",
    title: "Anti-surapprentissage",
    description:
      "Protections contre les gagnants par hasard et contre une évolution qui apprend les fenêtres de test (ADR-032).",
    fields: [
      {
        scope: "judge",
        key: "max_promotions_per_lineage",
        label: "Promotions par lignée",
        help: "Au plus ce nombre d'agents promus par lignée (même ancêtre) et par génération ; les suivants mutent.",
        loosens: "up",
      },
      {
        scope: "judge",
        key: "loo_sharpe_min",
        label: "Sharpe minimum en retirant une fenêtre",
        help: "En dessous, l'agent est jugé fragile : pas de promotion.",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "robustness_min",
        label: "Robustesse minimale",
        help: "Rapport minimum entre la médiane des voisins et l'agent ; en dessous, pic isolé de paramètres.",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "neighbors_k",
        label: "Voisins simulés",
        help: "Génomes voisins simulés par candidat pour mesurer la robustesse.",
      },
      {
        scope: "judge",
        key: "require_multi_regime",
        label: "Exiger plusieurs régimes",
        help: "Refuser la promotion d'un agent positif dans un seul régime de marché.",
        loosens: "down",
      },
      {
        scope: "judge",
        key: "relative_to_market",
        label: "Juger par rapport au marché",
        help: "Activé : un agent qui perd moins que BTC conservé (par exemple -2 % quand le BTC fait -10 %) n'est pas éliminé et peut réussir le coffre-fort. Désactivé : il faut en plus un gain net positif. Le passage au réel exige toujours un gain net positif.",
        loosens: "up",
      },
      {
        scope: "judge",
        key: "regime_vol_mult",
        label: "Multiplicateur des régimes",
        help: "Bande de volatilité qui sépare range et tendance (0,5 : le BTC est classé range environ la moitié du temps).",
      },
      {
        scope: "judge",
        key: "regime_min_trades",
        label: "Trades par régime",
        help: "Trades nécessaires pour qu'un régime compte comme actif pour l'agent.",
      },
      {
        scope: "judge",
        key: "regime_ma_minutes",
        label: "Moyenne longue des régimes",
        help: "Durée de la moyenne du BTC qui définit la tendance (1 440 minutes = 24 h).",
        unit: "minutes",
      },
      {
        scope: "judge",
        key: "pbo_blocks",
        label: "Blocs de la probabilité de surapprentissage",
        help: "Nombre pair de blocs de la validation croisée combinatoire (16 : 12 870 combinaisons).",
      },
      {
        scope: "judge",
        key: "period_minutes",
        label: "Pas des rendements",
        help: "Pas des rendements utilisés pour le Sharpe et la probabilité de surapprentissage.",
        unit: "minutes",
      },
      {
        scope: "judge",
        key: "selection_days",
        label: "Fenêtre de sélection",
        help: "Durée de chaque fenêtre de sélection, suivie de sa fenêtre de test.",
        unit: "jours",
      },
      {
        scope: "judge",
        key: "test_days",
        label: "Fenêtre de test",
        help: "Durée de chaque fenêtre de test, hors échantillon ; les fenêtres glissent de cette durée.",
        unit: "jours",
      },
    ],
  },
  {
    id: "nightly",
    title: "Run nocturne",
    description:
      "Composition et horaire de la génération de chaque nuit (étage 1). Une modification s'applique à la prochaine génération.",
    fields: [
      {
        scope: "nightly",
        key: "size",
        label: "Taille de la population",
        help: "Agents par génération, hors témoins. Montée prévue à 10 000 quand le run tient en moins de 4 h.",
        unit: "agents",
      },
      {
        scope: "nightly",
        key: "top_n",
        label: "Top de la passe fine",
        help: "Meilleurs agents de la passe rapide simulés finement puis jugés. Au plus la taille de la population.",
        unit: "agents",
      },
      {
        scope: "nightly",
        key: "max_promoted",
        label: "Promus par nuit",
        help: "Au plus ce nombre d'agents PROMOUVOIR passent à l'étage 2 chaque jour, tous tours confondus (top 50 par défaut).",
        unit: "agents",
        loosens: "up",
      },
      {
        scope: "nightly",
        key: "fallback_top",
        label: "Base sans survivant",
        help: "Sans aucun survivant, les meilleurs scores de la veille servent de parents.",
        unit: "agents",
      },
      {
        scope: "nightly",
        key: "offspring_share",
        label: "Part de descendants",
        help: "Part de la population faite de mutations et de croisements des meilleurs ; le reste en nouvelles graines.",
        pct: true,
      },
      {
        scope: "nightly",
        key: "crossover_share",
        label: "Part de croisements",
        help: "Part des croisements parmi les descendants.",
        pct: true,
      },
      {
        scope: "nightly",
        key: "mutations_per_mutate",
        label: "Mutations par agent MUTER",
        help: "Enfants de chaque agent en mutation la nuit suivante.",
      },
      {
        scope: "nightly",
        key: "external_share",
        label: "Part de graines externes",
        help: "Part des nouvelles graines qui écoutent une prévision de modèle, le sentiment ou le funding.",
        pct: true,
      },
      {
        scope: "nightly",
        key: "rounds_per_day",
        label: "Tours par jour",
        help: "Générations successives sur les mêmes données le même jour : le job nocturne les enchaîne, le bouton de la vue d'ensemble lance le tour suivant. Chaque tour ajoute environ 500 essais au Sharpe déflaté, ce qui relève la barre de promotion.",
        unit: "tours",
      },
      {
        scope: "nightly",
        key: "extra_round_offspring_share",
        label: "Part de descendants (tours 2 et suivants)",
        help: "Remplace la part de descendants à partir du deuxième tour : les tours supplémentaires servent surtout à explorer de nouvelles graines.",
        pct: true,
      },
      {
        scope: "nightly",
        key: "hour_utc",
        label: "Heure du run (UTC)",
        help: "Heure de lancement du run nocturne, en temps universel.",
        unit: "h",
      },
      {
        scope: "nightly",
        key: "minute",
        label: "Minute du run",
        help: "Minute de lancement du run nocturne.",
        unit: "min",
      },
    ],
  },
];

export const ALL_FIELDS: SettingSpec[] = SETTING_GROUPS.flatMap((g) => g.fields);

/** Identifiant d'un champ dans le brouillon : "judge.weights.dsr", "nightly.size". */
export function fieldId(spec: Pick<SettingSpec, "scope" | "key">): string {
  return `${spec.scope}.${spec.key}`;
}

export type SettingValue = number | boolean;
/** Brouillon : texte saisi pour un nombre, booleen pour une case. */
export type Draft = Record<string, string | boolean>;

function getPath(obj: unknown, path: string): unknown {
  let cur: unknown = obj;
  for (const part of path.split(".")) {
    if (cur === null || typeof cur !== "object") return undefined;
    cur = (cur as Record<string, unknown>)[part];
  }
  return cur;
}

export function valueOf(set: ArenaSettingsSet, spec: SettingSpec): SettingValue | undefined {
  const v = getPath(set[spec.scope], spec.key);
  return typeof v === "number" || typeof v === "boolean" ? v : undefined;
}

export function boundOf(data: ArenaSettingsOut, spec: SettingSpec): ArenaSettingBound | undefined {
  return data.bounds[spec.scope][spec.key];
}

/** Brouillon initial : valeurs actives, nombres en texte francais (virgule decimale). */
export function draftFrom(set: ArenaSettingsSet): Draft {
  const out: Draft = {};
  for (const spec of ALL_FIELDS) {
    const v = valueOf(set, spec);
    if (v === undefined) continue;
    out[fieldId(spec)] = typeof v === "boolean" ? v : fmtSetting(v);
  }
  return out;
}

/** Nombre affiche sans separateur de milliers, virgule decimale. */
export function fmtSetting(v: number): string {
  return String(v).replace(".", ",");
}

/** Lecture d'un nombre saisi (virgule ou point) ; null si invalide. */
export function parseSetting(raw: string): number | null {
  const s = raw.trim().replace(/\s/g, "").replace(",", ".");
  if (s === "" || !/^-?\d+(\.\d+)?$/.test(s)) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function fmtBound(v: number): string {
  return v.toLocaleString("fr-FR", { maximumFractionDigits: 4 });
}

/** Valeurs lues du brouillon (nombres et booleens), sans validation. */
export function parsedDraft(draft: Draft): Record<string, SettingValue | null> {
  const out: Record<string, SettingValue | null> = {};
  for (const [id, raw] of Object.entries(draft)) {
    out[id] = typeof raw === "boolean" ? raw : parseSetting(raw);
  }
  return out;
}

/** Erreurs par champ, alignees sur les bornes et les contraintes croisees du backend. */
export function validateDraft(draft: Draft, data: ArenaSettingsOut): Record<string, string> {
  const errors: Record<string, string> = {};
  const values = parsedDraft(draft);
  for (const spec of ALL_FIELDS) {
    const id = fieldId(spec);
    if (!(id in draft)) continue;
    const bound = boundOf(data, spec);
    const v = values[id];
    if (bound?.type === "bool") continue;
    if (typeof v !== "number") {
      errors[id] = "Nombre attendu.";
      continue;
    }
    if (bound?.type === "int" && !Number.isInteger(v)) {
      errors[id] = "Nombre entier attendu.";
      continue;
    }
    if (bound?.min !== null && bound?.min !== undefined && v < bound.min) {
      errors[id] = `Minimum ${fmtBound(bound.min)}.`;
    } else if (bound?.max !== null && bound?.max !== undefined && v > bound.max) {
      errors[id] = `Maximum ${fmtBound(bound.max)}.`;
    }
  }
  const num = (id: string): number | null => {
    const v = values[id];
    return typeof v === "number" && !errors[id] ? v : null;
  };
  const pbo = num("judge.pbo_blocks");
  if (pbo !== null && pbo % 2 !== 0) errors["judge.pbo_blocks"] = "Nombre pair attendu.";
  const promote = num("judge.promote_score");
  const mutate = num("judge.mutate_score");
  if (promote !== null && mutate !== null && mutate > promote) {
    errors["judge.mutate_score"] = "Doit rester au plus égal au score de promotion.";
  }
  const size = num("nightly.size");
  const top = num("nightly.top_n");
  if (size !== null && top !== null && top > size) {
    errors["nightly.top_n"] = "Ne peut pas dépasser la taille de la population.";
  }
  const weightIds = ALL_FIELDS.filter((f) => f.key.startsWith("weights.")).map(fieldId);
  if (weightIds.every((id) => num(id) !== null) && weightIds.every((id) => num(id) === 0)) {
    errors["judge.weights.dsr"] = "Au moins un poids du score doit être non nul.";
  }
  return errors;
}

export interface SettingChange {
  spec: SettingSpec;
  from: SettingValue;
  to: SettingValue;
  /** La modification assouplit un garde-fou anti-hasard. */
  loosens: boolean;
}

/** Champs modifies par rapport au jeu actif (brouillon suppose valide). */
export function draftChanges(draft: Draft, current: ArenaSettingsSet): SettingChange[] {
  const values = parsedDraft(draft);
  const out: SettingChange[] = [];
  for (const spec of ALL_FIELDS) {
    const from = valueOf(current, spec);
    const to = values[fieldId(spec)];
    if (from === undefined || to === null || to === undefined || to === from) continue;
    let loosens = false;
    if (spec.loosens && typeof from === typeof to) {
      if (typeof to === "boolean") loosens = spec.loosens === "down" ? !to : to;
      else loosens = spec.loosens === "up" ? to > (from as number) : to < (from as number);
    }
    out.push({ spec, from, to, loosens });
  }
  return out;
}

/** Corps de PUT /arena/settings : seulement les champs modifies. */
export function changesToBody(changes: SettingChange[], note: string): ArenaSettingsIn {
  const body: { judge?: Record<string, unknown>; nightly?: Record<string, unknown> } = {};
  for (const c of changes) {
    const scope = (body[c.spec.scope] ??= {});
    const parts = c.spec.key.split(".");
    let target = scope;
    for (const p of parts.slice(0, -1)) {
      target = (target[p] ??= {}) as Record<string, unknown>;
    }
    target[parts[parts.length - 1]] = c.to;
  }
  return { ...(body as ArenaSettingsIn), note };
}

/** Valeur lisible : nombre a la francaise, pourcentage entre parenthese, oui / non. */
export function fmtSettingValue(v: SettingValue, spec: SettingSpec): string {
  if (typeof v === "boolean") return v ? "oui" : "non";
  const base = v.toLocaleString("fr-FR", { maximumFractionDigits: 4 });
  const unit = spec.unit ? ` ${spec.unit}` : "";
  if (spec.pct) {
    const pct = (v * 100).toLocaleString("fr-FR", { maximumFractionDigits: 2 });
    return `${base} (${pct} %)`;
  }
  return `${base}${unit}`;
}
