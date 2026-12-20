// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Reponses de GET /arena/settings pour les tests (generees depuis le backend, lot 10.11).
import type { ArenaSettingsOut, ArenaSettingsSet } from "@/api/arena-settings";

export const ARENA_SETTINGS_DEFAULTS: ArenaSettingsSet = {
  judge: {
    min_trades: 50,
    max_drawdown: 0.15,
    max_pbo: 0.1,
    sharpe_target: 2.0,
    weights: {
      dsr: 0.3,
      sharpe: 0.15,
      loo: 0.2,
      robustness: 0.15,
      regimes: 0.1,
      windows: 0.1,
    },
    promote_score: 0.5,
    mutate_score: 0.3,
    vault_near_miss: 0.01,
    vault_days: 30,
    vault_cooldown_days: 15,
    max_promotions_per_lineage: 2,
    loo_sharpe_min: 0.5,
    robustness_min: 0.5,
    neighbors_k: 6,
    require_multi_regime: true,
    relative_to_market: true,
    regime_min_trades: 5,
    regime_ma_minutes: 1440,
    regime_vol_mult: 0.5,
    pbo_blocks: 16,
    period_minutes: 60,
    selection_days: 60,
    test_days: 15,
  },
  nightly: {
    size: 5000,
    top_n: 500,
    max_promoted: 50,
    fallback_top: 10,
    offspring_share: 0.3,
    crossover_share: 0.3,
    mutations_per_mutate: 5,
    external_share: 0.2,
    rounds_per_day: 10,
    extra_round_offspring_share: 0.1,
    hour_utc: 2,
    minute: 15,
  },
};

export const ARENA_SETTINGS_BOUNDS: ArenaSettingsOut["bounds"] = {
  judge: {
    min_trades: {
      type: "int",
      min: 1,
      max: 5000,
    },
    max_drawdown: {
      type: "float",
      min: 0.01,
      max: 0.9,
    },
    max_pbo: {
      type: "float",
      min: 0.01,
      max: 0.5,
    },
    sharpe_target: {
      type: "float",
      min: 0.5,
      max: 10.0,
    },
    "weights.dsr": {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    "weights.sharpe": {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    "weights.loo": {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    "weights.robustness": {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    "weights.regimes": {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    "weights.windows": {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    promote_score: {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    mutate_score: {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    vault_near_miss: {
      type: "float",
      min: 0.0,
      max: 0.1,
    },
    vault_days: {
      type: "int",
      min: 7,
      max: 90,
    },
    vault_cooldown_days: {
      type: "int",
      min: 1,
      max: 90,
    },
    max_promotions_per_lineage: {
      type: "int",
      min: 1,
      max: 50,
    },
    loo_sharpe_min: {
      type: "float",
      min: -2.0,
      max: 5.0,
    },
    robustness_min: {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    neighbors_k: {
      type: "int",
      min: 1,
      max: 20,
    },
    require_multi_regime: {
      type: "bool",
      min: null,
      max: null,
    },
    relative_to_market: {
      type: "bool",
      min: null,
      max: null,
    },
    regime_min_trades: {
      type: "int",
      min: 1,
      max: 100,
    },
    regime_ma_minutes: {
      type: "int",
      min: 60,
      max: 10080,
    },
    regime_vol_mult: {
      type: "float",
      min: 0.1,
      max: 3.0,
    },
    pbo_blocks: {
      type: "int",
      min: 4,
      max: 16,
    },
    period_minutes: {
      type: "int",
      min: 5,
      max: 1440,
    },
    selection_days: {
      type: "int",
      min: 7,
      max: 180,
    },
    test_days: {
      type: "int",
      min: 3,
      max: 60,
    },
  },
  nightly: {
    size: {
      type: "int",
      min: 50,
      max: 10000,
    },
    top_n: {
      type: "int",
      min: 10,
      max: 10000,
    },
    max_promoted: {
      type: "int",
      min: 0,
      max: 200,
    },
    fallback_top: {
      type: "int",
      min: 1,
      max: 100,
    },
    offspring_share: {
      type: "float",
      min: 0.0,
      max: 0.9,
    },
    crossover_share: {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    mutations_per_mutate: {
      type: "int",
      min: 1,
      max: 20,
    },
    external_share: {
      type: "float",
      min: 0.0,
      max: 1.0,
    },
    rounds_per_day: {
      type: "int",
      min: 1,
      max: 10,
    },
    extra_round_offspring_share: {
      type: "float",
      min: 0.0,
      max: 0.9,
    },
    hour_utc: {
      type: "int",
      min: 0,
      max: 23,
    },
    minute: {
      type: "int",
      min: 0,
      max: 59,
    },
  },
};

function clone<T>(v: T): T {
  return JSON.parse(JSON.stringify(v)) as T;
}

/** Aucune version en base : valeurs par defaut. */
export const ARENA_SETTINGS_EMPTY: ArenaSettingsOut = {
  version: 0,
  created_at: null,
  note: "",
  is_default: true,
  ...clone(ARENA_SETTINGS_DEFAULTS),
  defaults: clone(ARENA_SETTINGS_DEFAULTS),
  bounds: ARENA_SETTINGS_BOUNDS,
  nightly_next_run: null,
};

/** Version 3 enregistree, deux reglages modifies. */
export const ARENA_SETTINGS_V3: ArenaSettingsOut = {
  ...clone(ARENA_SETTINGS_EMPTY),
  version: 3,
  created_at: "2026-11-02T08:30:00Z",
  note: "essai population",
  is_default: false,
  judge: { ...clone(ARENA_SETTINGS_DEFAULTS.judge), max_promotions_per_lineage: 3 },
  nightly: { ...clone(ARENA_SETTINGS_DEFAULTS.nightly), size: 2000 },
  nightly_next_run: "2026-11-03T02:15:00Z",
};

export function settingsWith(base: ArenaSettingsOut, patch: Partial<ArenaSettingsOut>) {
  return { ...clone(base), ...patch };
}
