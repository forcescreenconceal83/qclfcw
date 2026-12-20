// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Hooks et types de l'application AI Arena (separes des autres applications).
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";

export const ARENA_REFETCH = {
  overview: 60_000,
  coverage: 60_000,
  generations: 60_000,
  models: 60_000,
} as const;

/** Effectifs par etage : 1 historique, 2 Fake Engine de l'arene, 3 reel (bloque). */
export interface ArenaStagesOut {
  historical?: number | null;
  paper?: number | null;
  live?: number | null;
}

/** Statut d'une generation : running, done ou failed. */
export type ArenaGenerationStatus = "running" | "done" | "failed";

export interface ArenaGenerationOut {
  id?: number | null;
  run_date?: string | null;
  /** Tour dans la date (ADR-033). */
  round_no?: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  status?: string | null;
  population?: number | null;
  survivors?: number | null;
}

/** Temoin : "ne rien faire" (cash) ou "acheter et garder du BTC". */
export interface ArenaWitnessOut {
  key?: string | null;
  label?: string | null;
  /** Rendement net sur la derniere generation (fraction, 0,05 = 5 %). */
  return_net?: number | null;
}

export interface ArenaDataOut {
  status?: string | null;
  pairs?: number | null;
  first_ts?: string | null;
  last_ts?: string | null;
}

/**
 * Reponse de GET /arena/overview. Tous les champs sont optionnels : l'API est
 * construite en parallele et la page doit tenir sur une reponse partielle.
 */
export interface ArenaOverviewOut {
  stages?: ArenaStagesOut | null;
  last_generation?: ArenaGenerationOut | null;
  witnesses?: ArenaWitnessOut[] | null;
  data?: ArenaDataOut | null;
  /** Etage 3 bloque tant que le proprietaire n'a pas signe (defaut : vrai). */
  live_locked?: boolean | null;
  /** Tours termines aujourd'hui (UTC) et plafond par date (ADR-033). */
  rounds_today?: number | null;
  rounds_per_day?: number | null;
}

export function useArenaOverview() {
  return useQuery({
    queryKey: ["arena", "overview"],
    queryFn: () => apiGet<ArenaOverviewOut>("/arena/overview"),
    refetchInterval: ARENA_REFETCH.overview,
  });
}

/** Statut des donnees minute, calcule par le backend et affiche tel quel. */
export type ArenaDataStatus = "vide" | "partiel" | "à jour" | "en retard" | "indisponible";

/** Trou dans la serie de bougies 1 minute d'une paire. */
export interface ArenaGapOut {
  start: string;
  end: string;
  minutes: number;
}

/** Couverture d'une paire (PairCoverageOut cote backend). */
export interface ArenaPairCoverageOut {
  pair: string;
  first_ts: string | null;
  last_ts: string | null;
  rows: number;
  expected_rows: number;
  missing_minutes: number;
  n_gaps: number;
  /** Les dix plus grands trous, du plus long au plus court. */
  largest_gaps: ArenaGapOut[];
  /** Retard en secondes depuis la cloture de la derniere bougie. */
  lag_s: number | null;
  fresh: boolean;
}

/**
 * Reponse de GET /arena/data/coverage (CoverageOut). Statut "indisponible" et
 * liste vide quand le conteneur backend n'a pas numpy.
 */
export interface ArenaCoverageOut {
  generated_at: string;
  status: ArenaDataStatus | (string & {});
  expected_pairs: number;
  stale_after_s: number;
  pairs: ArenaPairCoverageOut[];
}

export function useArenaCoverage() {
  return useQuery({
    queryKey: ["arena", "data", "coverage"],
    queryFn: () => apiGet<ArenaCoverageOut>("/arena/data/coverage"),
    refetchInterval: ARENA_REFETCH.coverage,
  });
}

// --- generations, classement, fiche agent (lot 10.7) ---------------------------------------------

/** Verdict du juge : promouvoir, muter ou tuer. */
export type ArenaVerdict = "promote" | "mutate" | "kill";

/**
 * Resume d'une generation (GenerationSummaryOut). Les rendements sont des fractions,
 * les durees en secondes, les dates en ISO UTC.
 */
export interface ArenaGenerationSummaryOut {
  id: number;
  run_date: string | null;
  /** Tour dans la date (ADR-033). */
  round_no?: number | null;
  started_at: string;
  finished_at: string | null;
  status: ArenaGenerationStatus | (string & {});
  /** Agents hors temoins. */
  population: number;
  fine_pass_size: number;
  /** Verdicts promote et mutate. */
  survivors: number;
  promoted: number;
  promoted_to_stage2: number;
  /** Verdicts de la passe fine : promote, mutate, kill. */
  verdicts: Partial<Record<ArenaVerdict, number>>;
  /** Agents arretes a la passe rapide (comptes comme tues). */
  fast_only: number;
  /** compose, load, fast, fine, judge_first, neighbors_vault, judge_second, persist, total. */
  durations_s: Record<string, number>;
  memory_mb: number | null;
  params_version: number;
  best_score: number | null;
  error: string | null;
}

export interface ArenaGenerationsPageOut {
  total: number;
  limit: number;
  offset: number;
  items: ArenaGenerationSummaryOut[];
}

export interface ArenaReasonCountOut {
  code: string;
  label: string;
  count: number;
}

export interface ArenaGenerationWitnessOut {
  key: string;
  label: string;
  /** Fenetres de test chainees (fraction). */
  return_net: number | null;
  /** Coffre-fort (fraction). */
  vault_return: number | null;
}

/** Intervalle [debut, fin] en ISO UTC. */
export type ArenaSpan = (string | null)[];

export interface ArenaFoldOut {
  selection: ArenaSpan;
  test: ArenaSpan;
}

export interface ArenaWindowsOut {
  start: string | null;
  end: string | null;
  pairs: string[];
  folds: ArenaFoldOut[];
  vault: ArenaSpan;
}

export interface ArenaBestAgentOut {
  genome_id: number;
  verdict: ArenaVerdict | (string & {});
  score: number;
  net_return: number;
  max_drawdown: number;
  n_trades: number;
}

/** Detail d'une generation (GenerationDetailOut). */
export interface ArenaGenerationDetailOut extends ArenaGenerationSummaryOut {
  seed: number;
  /** survivors, top_score ou none. */
  basis: string | null;
  previous_generation_id: number | null;
  /** survivor, mutation, crossover, seed, ai_engine, witness. */
  composition: Record<string, number>;
  top_reasons: ArenaReasonCountOut[];
  witnesses: ArenaGenerationWitnessOut[];
  best: ArenaBestAgentOut | null;
  pbo: number | null;
  windows: ArenaWindowsOut | null;
  summary: Record<string, unknown>;
}

export interface ArenaRankingItemOut {
  rank: number | null;
  genome_id: number;
  genome_hash: string;
  label: string;
  family: string;
  /** seed, mutation, crossover ou ai_engine. */
  origin: string;
  /** Etage courant (1 a 3). */
  stage: number;
  /** alive, killed ou retired. */
  status: string;
  verdict: ArenaVerdict | null;
  /** Vide pour un agent arrete a la passe rapide. */
  score: number | null;
  /** Motifs principaux (3 au plus). */
  reasons: string[];
  net_return: number | null;
  max_drawdown: number | null;
  n_trades: number | null;
  pairs: string[];
  /** fine ou fast. */
  sim_pass: string;
  generation_id: number;
}

export interface ArenaRankingOut {
  generation_id: number | null;
  total: number;
  items: ArenaRankingItemOut[];
}

/** Resultat du coffre-fort : state (pass, near_miss, fail, missing, skipped) et mesures. */
export interface ArenaVaultOut {
  state?: string;
  net_return?: number | null;
  max_drawdown?: number | null;
  n_trades?: number | null;
  btc_hold_return?: number | null;
  [key: string]: unknown;
}

export interface ArenaAgentResultOut {
  generation_id: number;
  run_date: string | null;
  sim_pass: string;
  verdict: ArenaVerdict | null;
  score: number | null;
  rank: number | null;
  net_return: number | null;
  max_drawdown: number | null;
  n_trades: number | null;
  /** Tous les motifs. */
  reasons: string[];
  vault: ArenaVaultOut;
}

export interface ArenaStageEventOut {
  ts: string;
  from_stage: number | null;
  to_stage: number;
  generation_id: number | null;
  reason: string;
}

export interface ArenaEquityPointOut {
  ts: string;
  /** Base 1 au debut de la premiere fenetre de test. */
  equity: number;
}

export interface ArenaEquityCurveOut {
  generation_id: number;
  points: ArenaEquityPointOut[];
}

/** Fiche agent (AgentOut). */
export interface ArenaAgentOut {
  id: number;
  genome_hash: string;
  genome: Record<string, unknown>;
  summary_fr: string;
  label: string;
  family: string;
  origin: string;
  parents: number[];
  models: string[];
  is_witness: boolean;
  status: string;
  stage: number;
  pairs: string[];
  created_at: string;
  birth_generation_id: number | null;
  /** Dernier passage fin, sans la courbe (sharpe, dsr, pbo, robustness, ...). */
  metrics: Record<string, unknown> | null;
  /** De la generation la plus recente a la plus ancienne. */
  results: ArenaAgentResultOut[];
  stages: ArenaStageEventOut[];
  equity_curve: ArenaEquityCurveOut | null;
}

export interface ArenaRunStartedOut {
  started: boolean;
  run_date: string;
  round_no?: number | null;
}

export interface ArenaRankingFilters {
  stage?: number;
  verdict?: ArenaVerdict;
  generation?: number;
  limit: number;
  offset: number;
}

function defined(params: object): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(params)) {
    if (typeof v === "string" || typeof v === "number") out[k] = v;
  }
  return out;
}

export function useArenaGenerations(limit: number, offset: number) {
  return useQuery({
    queryKey: ["arena", "generations", { limit, offset }],
    queryFn: () => apiGet<ArenaGenerationsPageOut>("/arena/generations", { limit, offset }),
    placeholderData: keepPreviousData,
    refetchInterval: ARENA_REFETCH.generations,
  });
}

export function useArenaGeneration(id: number | null | undefined) {
  return useQuery({
    queryKey: ["arena", "generation", id],
    queryFn: () => apiGet<ArenaGenerationDetailOut>(`/arena/generations/${id}`),
    enabled: id !== null && id !== undefined && Number.isFinite(id),
  });
}

export function useArenaRanking(filters: ArenaRankingFilters) {
  return useQuery({
    queryKey: ["arena", "ranking", filters],
    queryFn: () => apiGet<ArenaRankingOut>("/arena/ranking", defined(filters)),
    placeholderData: keepPreviousData,
  });
}

export function useArenaAgent(id: string | undefined) {
  return useQuery({
    queryKey: ["arena", "agent", id],
    queryFn: () => apiGet<ArenaAgentOut>(`/arena/agents/${id}`),
    enabled: id !== undefined && id !== "",
  });
}

/** Lance la generation du jour (202), 409 si deja faite ou en cours, 503 sans numpy. */
export function useRunArenaGeneration() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<ArenaRunStartedOut>("/arena/generations/run"),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["arena"] });
    },
  });
}

// --- zoo de modeles pre-entraines (lot 10.3) -----------------------------------------------------

/**
 * Type de date de fin d'entrainement : documentee, borne superieure (commit des poids), inconnue,
 * ou walk_forward (LightGBM, lot 10.8 : fin du dernier entrainement).
 */
export type ArenaCutoffKind = "documented" | "upper_bound" | "unknown" | "walk_forward";

/** Statut d'un modele du zoo : candidat, actif ou retire (sans apport). */
export type ArenaModelStatus = "candidate" | "active" | "retired";

/**
 * Preuve d'apport d'un modele (lot 10.8) : agents identiques avec et sans le modele.
 * Ecarts = avec le modele moins sans ; rendement net en fraction (0,01 = 1 %).
 */
export interface ArenaModelUpliftOut {
  generations: number;
  mean_score_delta: number | null;
  mean_return_delta: number | null;
  /** Ecart de score de la derniere generation mesuree. */
  last: number | null;
}

/** Modele du zoo (ModelOut de GET /arena/models). */
export interface ArenaModelOut {
  key: string;
  family: string;
  /** forecast ou sentiment. */
  kind: "forecast" | "sentiment" | (string & {});
  repo_id: string;
  url: string;
  version: string;
  license: string;
  description: string;
  training_cutoff: string | null;
  training_cutoff_source: string;
  cutoff_kind: ArenaCutoffKind | (string & {});
  /** 2 si la date de fin d'entrainement est inconnue (ADR-031), 3 sinon. */
  max_stage: number;
  status: ArenaModelStatus | (string & {});
  weights_ready: boolean;
  n_forecasts: number;
  /** Paires (prevision) ou actifs (sentiment) couverts. */
  n_series: number;
  first_forecast_ts: string | null;
  last_forecast_ts: string | null;
  /** Ajoute au lot 10.8 ; absent ou null tant que l'apport n'est pas mesure. */
  uplift?: ArenaModelUpliftOut | null;
}

export function useArenaModels() {
  return useQuery({
    queryKey: ["arena", "models"],
    queryFn: () => apiGet<ArenaModelOut[]>("/arena/models"),
    refetchInterval: ARENA_REFETCH.models,
  });
}

// --- etage 2, Fake Engine de l'arene (lot 10.10) -------------------------------------------------

/** Critere de passage a l'etage 3 (days, trades, degradation, drawdown, net_gain, witnesses). */
export interface ArenaPaperCriterionOut {
  code: string;
  label: string;
  ok: boolean;
  value: number | null;
  target: number | null;
  detail: string;
}

/** Test de degradation : part de la performance backtest gardee en papier. */
export interface ArenaPaperDegradationOut {
  passed: boolean;
  /** return (rendement net ramene a la duree du papier) ou sharpe. */
  metric: string;
  ratio: number | null;
  expected: number | null;
  actual: number | null;
  detail: string;
}

export interface ArenaPaperBacktestOut {
  net_return: number | null;
  days: number | null;
  sharpe: number | null;
  generation_id: number | null;
}

/** Agent de l'etage 2 et son livre papier (PaperAgentOut). */
export interface ArenaPaperAgentOut {
  genome_id: number;
  label: string;
  family: string;
  pairs: string[];
  /** alive ou ready_for_live a l'etage 2 ; retired apres une retrogradation. */
  status: string;
  stage: number;
  promoted_at: string | null;
  days_at_stage2: number;
  book_id: number | null;
  book_status: string | null;
  opened_at: string | null;
  last_tick_at: string | null;
  /** Periode papier traitee (jours). */
  days: number;
  initial_usd: number;
  equity_usd: number;
  net_return: number;
  max_drawdown: number;
  n_trades: number;
  /** Trades exiges pour cet agent, a son rythme backtest (ADR-036). */
  required_trades?: number | null;
  open_positions: number;
  sharpe: number | null;
  btc_hold_return: number | null;
  backtest: ArenaPaperBacktestOut;
  eligible: boolean;
  criteria: ArenaPaperCriterionOut[];
  degradation: ArenaPaperDegradationOut;
  /** Criteres remplis ; etage 3 si l'interrupteur Live AI Arena est actif (promotion du lundi). */
  ready_for_live: boolean;
  ready_at: string | null;
}

export interface ArenaPaperParamsOut {
  min_days: number;
  /** Plafond des trades exiges. */
  min_trades: number;
  /** Trades exiges au rythme de l'agent (ADR-036), avec un plancher. */
  min_trades_relative?: boolean | null;
  min_trades_floor?: number | null;
  degradation_min: number;
  degradation_metric: string;
  max_days: number;
  initial_usd: number;
  max_drawdown: number;
  promotion_day: string;
  promotion_hour_utc: number;
}

/** Reponse de GET /arena/paper. */
export interface ArenaPaperOverviewOut {
  count: number;
  ready: number;
  agents: ArenaPaperAgentOut[];
  params: ArenaPaperParamsOut;
  next_review_at: string;
  stage3_locked: boolean;
}

export interface ArenaPaperOrderOut {
  id: number;
  ts: string;
  pair: string;
  side: string;
  order_type: string;
  post_only: boolean;
  qty: number;
  limit_price: number | null;
  /** open, filled, cancelled ou rejected. */
  status: string;
  filled_qty: number;
  reason: string;
  closed_at: string | null;
  inputs: Record<string, unknown>;
}

export interface ArenaPaperFillOut {
  id: number;
  order_id: number;
  ts: string;
  pair: string;
  side: string;
  qty: number;
  price: number;
  fee_usd: number;
  slippage_usd: number;
  liquidity: string;
  realized_pnl_usd: number | null;
}

export interface ArenaPaperHoldingOut {
  qty: number;
  entry_price: number;
  entry_ts: number;
  mark: number;
  value_usd: number;
  unrealized_usd: number;
}

export interface ArenaPaperBookOut {
  id: number;
  status: string;
  opened_at: string;
  closed_at: string | null;
  closed_reason: string | null;
  initial_usd: number;
  cash_usd: number;
  equity_usd: number;
  fees_usd: number;
  n_trades: number;
  holdings: Record<string, ArenaPaperHoldingOut>;
  metrics: Record<string, unknown>;
}

/** Reponse de GET /arena/paper/{genome_id}. */
export interface ArenaPaperDetailOut {
  agent: ArenaPaperAgentOut;
  book: ArenaPaperBookOut;
  books: ArenaPaperBookOut[];
  /** Base 1 au debut du livre. */
  equity: ArenaEquityPointOut[];
  orders: ArenaPaperOrderOut[];
  fills: ArenaPaperFillOut[];
  stage3_locked: boolean;
}

export function useArenaPaper() {
  return useQuery({
    queryKey: ["arena", "paper"],
    queryFn: () => apiGet<ArenaPaperOverviewOut>("/arena/paper"),
    refetchInterval: ARENA_REFETCH.overview,
  });
}

/** Livre papier d'un agent ; 404 si l'agent n'a jamais ete a l'etage 2. */
export function useArenaPaperAgent(id: string | number | undefined) {
  return useQuery({
    queryKey: ["arena", "paper", String(id)],
    queryFn: () => apiGet<ArenaPaperDetailOut>(`/arena/paper/${id}`),
    enabled: id !== undefined && id !== "",
    retry: false,
    refetchInterval: ARENA_REFETCH.overview,
  });
}

// --- etage 3, argent reel (ADR-041) ------------------------------------------------------------

export interface ArenaLiveRunOut {
  id: number;
  created_at: string;
  status: "running" | "paused" | "stopped" | string;
  budget_eur: number;
  budget_usd: number;
  eur_usd: number;
  pause_reason: string | null;
  stopped_at: string | null;
  last_cycle_at: string | null;
  consecutive_refusals: number;
  breakers: { kind: string; action: string; reason: string }[];
}

export interface ArenaLivePositionOut {
  pair: string;
  asset: string;
  qty: number;
  avg_cost_usd: number;
  entry_ts_ms: number;
  opened_at: string;
}

export interface ArenaLiveBookOut {
  id: number;
  genome_id: number;
  label: string;
  status: "open" | "closing" | "closed" | string;
  close_reason: string | null;
  opened_at: string;
  closed_at: string | null;
  allocation_usd: number;
  cash_usd: number;
  equity_usd: number;
  fees_usd: number;
  pnl_usd: number;
  positions: ArenaLivePositionOut[];
}

export interface ArenaLiveOrderOut {
  id: number;
  book_id: number;
  genome_id: number;
  ts: string;
  action: "buy" | "sell" | string;
  pair: string;
  qty: number;
  price_usd: number;
  amount_usd: number;
  order_type: string;
  symbol: string;
  rule: string;
  status: string;
  sent: boolean;
  applied_qty: number;
  filled_price_usd: number | null;
  fee_usd: number;
  realized_pnl_usd: number | null;
  error: string | null;
}

export interface ArenaLiveStatusOut {
  run: ArenaLiveRunOut | null;
  books: ArenaLiveBookOut[];
  orders: ArenaLiveOrderOut[];
  ready_agents: number;
  limits: Record<string, number>;
  max_budget_eur: number;
  gate: { conditions: { label: string; ok: boolean | null }[] };
}

/** Etage 3 : run reel, poches des agents et derniers ordres. */
export function useArenaLive() {
  return useQuery({
    queryKey: ["arena", "live"],
    queryFn: () => apiGet<ArenaLiveStatusOut>("/arena/live"),
    refetchInterval: ARENA_REFETCH.overview,
  });
}

/** Interrupteur, pause et reprise de l'etage 3 (actions du proprietaire uniquement). */
export function useArenaLiveAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (a: { path: string; body?: unknown }) =>
      apiPost<ArenaLiveRunOut | Record<string, unknown>>(a.path, a.body),
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["arena"] });
    },
  });
}
