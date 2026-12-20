// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Hooks et types de l'AI-Engine de l'arene (lot 10.9), routes /arena/ai-engine.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";

export const AI_ENGINE_REFETCH = 30_000;

/** Statut d'une hypothese : open (en attente), confirmed, refuted, rejected, withdrawn. */
export type ArenaHypothesisStatus = "open" | "confirmed" | "refuted" | "rejected" | "withdrawn";

export interface ArenaAiLlmStatusOut {
  /** Cle presente ; sinon mode degrade (gabarit, aucune proposition). */
  available: boolean;
  provider: string;
  model: string;
  budget_daily_usd: number;
  spent_today_all_agents_usd: number;
}

export interface ArenaAiAnomalyOut {
  /** family_dominance | lineage_exhaustion | witness_drift | model_no_contribution | other */
  kind: string;
  subject: string;
  text: string;
}

export interface ArenaAiReviewOut {
  id: number;
  ts: string;
  generation_id: number | null;
  run_date: string | null;
  /** llm | template */
  source: string;
  degraded_reason: string | null;
  model: string | null;
  explanation: string;
  llm_call_id: number | null;
  cost_usd: number | null;
  anomalies: ArenaAiAnomalyOut[];
  report: Record<string, unknown>;
}

export interface ArenaAiProposedGenomeOut {
  index: number;
  genome_hash: string | null;
  /** queued (en file) | in_arena | rejected */
  state: string;
  summary_fr: string;
  reasons: string[];
  genome_id: number | null;
  genome_status: string | null;
  verdict: string | null;
  score: number | null;
  generation_id: number | null;
}

export interface ArenaAiHypothesisOut {
  id: number;
  created_at: string;
  statement: string;
  rationale: string;
  status: string;
  generation_id: number | null;
  lesson: string | null;
  lesson_source: string | null;
  closed_at: string | null;
  llm_call_id: number | null;
  descendants: number;
  best: Record<string, unknown> | null;
  genomes: ArenaAiProposedGenomeOut[];
}

export interface ArenaAiHypothesesPageOut {
  total: number;
  limit: number;
  offset: number;
  items: ArenaAiHypothesisOut[];
}

export interface ArenaAiLessonOut {
  hypothesis_id: number;
  status: string;
  statement: string;
  lesson: string;
  closed_at: string | null;
}

export interface ArenaAiCostOut {
  total_usd: number;
  today_usd: number;
  calls: number;
  calls_today: number;
}

/** Survie des genomes nes dans une generation, pour une origine. */
export interface ArenaAiGroupStatsOut {
  n: number;
  fine: number;
  promote: number;
  mutate: number;
  kill: number;
  promote_rate: number | null;
  mutate_rate: number | null;
  survival_rate: number | null;
  fine_survival_rate: number | null;
  mean_score: number | null;
}

export interface ArenaAiGenerationContributionOut {
  generation_id: number;
  run_date: string | null;
  /** ai_engine, mutation, crossover, seed */
  groups: Record<string, ArenaAiGroupStatsOut>;
}

export interface ArenaAiContributionOut {
  generations: ArenaAiGenerationContributionOut[];
  totals: Record<string, ArenaAiGroupStatsOut>;
}

export interface ArenaAiEngineOut {
  llm: ArenaAiLlmStatusOut;
  running: boolean;
  max_hypotheses: number;
  last_review: ArenaAiReviewOut | null;
  status_counts: Record<string, number>;
  queue_pending: number;
  hypotheses: ArenaAiHypothesisOut[];
  lessons: ArenaAiLessonOut[];
  cost: ArenaAiCostOut;
  contribution: ArenaAiContributionOut;
}

export interface ArenaAiEngineRunOut {
  started: boolean;
  generation_id: number;
}

export function useArenaAiEngine() {
  return useQuery({
    queryKey: ["arena", "ai-engine"],
    queryFn: () => apiGet<ArenaAiEngineOut>("/arena/ai-engine"),
    refetchInterval: AI_ENGINE_REFETCH,
  });
}

export function useArenaAiHypotheses(filters: {
  status?: ArenaHypothesisStatus;
  limit: number;
  offset: number;
}) {
  const params: Record<string, string | number> = { limit: filters.limit, offset: filters.offset };
  if (filters.status) params.status = filters.status;
  return useQuery({
    queryKey: ["arena", "ai-engine", "hypotheses", filters],
    queryFn: () => apiGet<ArenaAiHypothesesPageOut>("/arena/ai-engine/hypotheses", params),
    placeholderData: keepPreviousData,
  });
}

/** Relance l'AI-Engine sur la derniere generation (202), 409 si deja en cours. */
export function useRunArenaAiEngine() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<ArenaAiEngineRunOut>("/arena/ai-engine/run"),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["arena", "ai-engine"] });
    },
  });
}
