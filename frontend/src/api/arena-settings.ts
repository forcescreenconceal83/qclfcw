// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Hooks et types des reglages de l'arene (lot 10.11), routes /arena/settings.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, apiPut } from "./client";

/** Bornes d'un champ, servies par le backend (memes bornes que la validation Pydantic). */
export interface ArenaSettingBound {
  type: "int" | "float" | "bool" | (string & {});
  min: number | null;
  max: number | null;
}

export interface ArenaScoreWeights {
  dsr: number;
  sharpe: number;
  loo: number;
  robustness: number;
  regimes: number;
  windows: number;
}

/** Seuils et poids du juge (JudgeSettings cote backend). */
export interface ArenaJudgeSettings {
  min_trades: number;
  max_drawdown: number;
  max_pbo: number;
  sharpe_target: number;
  weights: ArenaScoreWeights;
  promote_score: number;
  mutate_score: number;
  vault_near_miss: number;
  vault_days: number;
  /** Attente d'une famille avant un nouveau coffre-fort, en jours (ADR-034). */
  vault_cooldown_days: number;
  max_promotions_per_lineage: number;
  loo_sharpe_min: number;
  robustness_min: number;
  neighbors_k: number;
  require_multi_regime: boolean;
  /** Gain juge par rapport a BTC conserve et non en absolu (ADR-035). */
  relative_to_market: boolean;
  regime_min_trades: number;
  regime_ma_minutes: number;
  regime_vol_mult: number;
  pbo_blocks: number;
  period_minutes: number;
  selection_days: number;
  test_days: number;
}

/** Parametres reglables du run nocturne (NightlySettings cote backend), horaire en UTC. */
export interface ArenaNightlySettings {
  size: number;
  top_n: number;
  max_promoted: number;
  fallback_top: number;
  offspring_share: number;
  crossover_share: number;
  mutations_per_mutate: number;
  external_share: number;
  /** Tours par date (ADR-033). */
  rounds_per_day: number;
  /** Part des descendants a partir du tour 2 (ADR-033). */
  extra_round_offspring_share: number;
  hour_utc: number;
  minute: number;
}

export interface ArenaSettingsSet {
  judge: ArenaJudgeSettings;
  nightly: ArenaNightlySettings;
}

/** Reponse de GET /arena/settings (et des ecritures). */
export interface ArenaSettingsOut extends ArenaSettingsSet {
  /** 0 : aucune version en base, valeurs par defaut. */
  version: number;
  created_at: string | null;
  note: string;
  is_default: boolean;
  defaults: ArenaSettingsSet;
  /** Cles plates : "min_trades", "weights.dsr", "size"... */
  bounds: {
    judge: Record<string, ArenaSettingBound>;
    nightly: Record<string, ArenaSettingBound>;
  };
  nightly_next_run: string | null;
}

/** Corps de PUT /arena/settings : modification partielle, champs absents gardes. */
export interface ArenaSettingsIn {
  judge?: Partial<Omit<ArenaJudgeSettings, "weights">> & { weights?: Partial<ArenaScoreWeights> };
  nightly?: Partial<ArenaNightlySettings>;
  note?: string;
}

const KEY = ["arena", "settings"] as const;

export function useArenaSettings() {
  return useQuery({
    queryKey: KEY,
    queryFn: () => apiGet<ArenaSettingsOut>("/arena/settings"),
  });
}

export function useSaveArenaSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ArenaSettingsIn) => apiPut<ArenaSettingsOut>("/arena/settings", body),
    onSuccess: (data) => qc.setQueryData(KEY, data),
  });
}

export function useResetArenaSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<ArenaSettingsOut>("/arena/settings/reset"),
    onSuccess: (data) => qc.setQueryData(KEY, data),
  });
}
