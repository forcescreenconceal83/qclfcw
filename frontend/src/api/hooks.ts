// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "./client";
import type {
  BacktestOut,
  CandidateOut,
  CandidateStatsOut,
  EngineAction,
  EngineOut,
  Health,
  KillSwitchIn,
  KillSwitchOut,
  LlmCallOut,
  OrderOut,
  PnlDailyOut,
  PortfolioOut,
  PositionDetailOut,
  PositionOut,
  PostmortemOut,
  RiskEventOut,
} from "./types";

export const REFETCH = {
  health: 10_000,
  portfolio: 15_000,
  engines: 15_000,
  positions: 30_000,
  pnlDaily: 60_000,
  journal: 30_000,
  candidates: 30_000,
} as const;

type Params = Record<string, string | number>;

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => apiGet<Health>("/health"),
    refetchInterval: REFETCH.health,
  });
}

export function usePortfolio() {
  return useQuery({
    queryKey: ["portfolio"],
    queryFn: () => apiGet<PortfolioOut>("/portfolio"),
    refetchInterval: REFETCH.portfolio,
  });
}

export interface PnlDailyFilters {
  engine?: string;
  days?: number;
}

export function usePnlDaily(filters: PnlDailyFilters = {}) {
  const params: Params = {};
  if (filters.engine) params.engine = filters.engine;
  if (filters.days) params.days = filters.days;
  return useQuery({
    queryKey: ["pnl", "daily", params],
    queryFn: () => apiGet<PnlDailyOut[]>("/pnl/daily", params),
    refetchInterval: REFETCH.pnlDaily,
  });
}

export function useEngines() {
  return useQuery({
    queryKey: ["engines"],
    queryFn: () => apiGet<EngineOut[]>("/engines"),
    refetchInterval: REFETCH.engines,
  });
}

export interface PositionFilters {
  engine?: string;
  status?: string;
}

export function usePositions(filters: PositionFilters = {}) {
  const params: Params = {};
  if (filters.engine) params.engine = filters.engine;
  if (filters.status) params.status = filters.status;
  return useQuery({
    queryKey: ["positions", params],
    queryFn: () => apiGet<PositionOut[]>("/positions", params),
    refetchInterval: REFETCH.positions,
  });
}

export function usePosition(id: number | undefined) {
  return useQuery({
    queryKey: ["positions", "detail", id],
    queryFn: () => apiGet<PositionDetailOut>(`/positions/${id}`),
    enabled: id !== undefined && Number.isFinite(id),
    refetchInterval: REFETCH.positions,
  });
}

/** Mutation start/stop d'un moteur ; invalide moteurs et portefeuille en fin d'appel. */
export function useEngineAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ name, action }: { name: string; action: EngineAction }) =>
      apiPost<{ status: string }>(`/engines/${name}/${action}`),
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["engines"] }),
        qc.invalidateQueries({ queryKey: ["portfolio"] }),
      ]);
    },
  });
}

// ---------------------------------------------------------------------------
// Risk et journal

export interface RiskEventFilters {
  severity?: string;
  limit?: number;
}

export function useRiskEvents(filters: RiskEventFilters = {}) {
  const params: Params = {};
  if (filters.severity) params.severity = filters.severity;
  if (filters.limit) params.limit = filters.limit;
  return useQuery({
    queryKey: ["risk", "events", params],
    queryFn: () => apiGet<RiskEventOut[]>("/risk/events", params),
    refetchInterval: REFETCH.journal,
  });
}

export function useKillSwitch() {
  return useQuery({
    queryKey: ["risk", "killswitch"],
    queryFn: () => apiGet<KillSwitchOut>("/risk/killswitch"),
    refetchInterval: REFETCH.portfolio,
  });
}

/** Active ou desactive le kill switch ; invalide portefeuille, kill switch et evenements. */
export function useKillSwitchMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: KillSwitchIn) => apiPost<KillSwitchOut>("/risk/killswitch", body),
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["portfolio"] }),
        qc.invalidateQueries({ queryKey: ["risk"] }),
      ]);
    },
  });
}

export interface OrderFilters {
  engine?: string;
  limit?: number;
}

export function useOrders(filters: OrderFilters = {}) {
  const params: Params = {};
  if (filters.engine) params.engine = filters.engine;
  if (filters.limit) params.limit = filters.limit;
  return useQuery({
    queryKey: ["journal", "orders", params],
    queryFn: () => apiGet<OrderOut[]>("/journal/orders", params),
    refetchInterval: REFETCH.journal,
  });
}

export interface LlmCallFilters {
  agent?: string;
  limit?: number;
}

export function useLlmCalls(filters: LlmCallFilters = {}) {
  const params: Params = {};
  if (filters.agent) params.agent = filters.agent;
  if (filters.limit) params.limit = filters.limit;
  return useQuery({
    queryKey: ["journal", "llm-calls", params],
    queryFn: () => apiGet<LlmCallOut[]>("/journal/llm-calls", params),
    refetchInterval: REFETCH.journal,
  });
}

// ---------------------------------------------------------------------------
// Backtests

export function useBacktests(engine?: string) {
  const params: Params = {};
  if (engine) params.engine = engine;
  return useQuery({
    queryKey: ["backtests", params],
    queryFn: () => apiGet<BacktestOut[]>("/backtests", params),
  });
}

export function useBacktest(runId: string | undefined) {
  return useQuery({
    queryKey: ["backtests", "detail", runId],
    queryFn: () => apiGet<BacktestOut>(`/backtests/${runId}`),
    enabled: Boolean(runId),
  });
}

// ---------------------------------------------------------------------------
// Candidats satellite

export interface CandidateFilters {
  status?: string;
  limit?: number;
}

export function useCandidates(filters: CandidateFilters = {}) {
  const params: Params = {};
  if (filters.status) params.status = filters.status;
  if (filters.limit) params.limit = filters.limit;
  return useQuery({
    queryKey: ["candidates", "list", params],
    queryFn: () => apiGet<CandidateOut[]>("/candidates", params),
    refetchInterval: REFETCH.candidates,
  });
}

export function useCandidateStats() {
  return useQuery({
    queryKey: ["candidates", "stats"],
    queryFn: () => apiGet<CandidateStatsOut>("/candidates/stats"),
    refetchInterval: REFETCH.candidates,
  });
}

export type CandidateDecision =
  | { id: number; action: "approve"; by: string }
  | { id: number; action: "reject"; by: string; reason: string };

/** Approbation ou rejet manuel d'un candidat ; invalide la liste et les compteurs. */
export function useCandidateDecision() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (d: CandidateDecision) =>
      d.action === "approve"
        ? apiPost<CandidateOut>(`/candidates/${d.id}/approve`, { by: d.by })
        : apiPost<CandidateOut>(`/candidates/${d.id}/reject`, { by: d.by, reason: d.reason }),
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["candidates"] });
    },
  });
}

// ---------------------------------------------------------------------------
// Post-mortems

export function usePostmortems() {
  return useQuery({
    queryKey: ["postmortems", "list"],
    queryFn: () => apiGet<PostmortemOut[]>("/postmortems"),
  });
}

export function usePostmortem(id: number | undefined) {
  return useQuery({
    queryKey: ["postmortems", "detail", id],
    queryFn: () => apiGet<PostmortemOut>(`/postmortems/${id}`),
    enabled: id !== undefined,
  });
}

/** Genere le rapport de la semaine courante ; invalide la liste des post-mortems. */
export function useRunPostmortem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<PostmortemOut>("/postmortems/run"),
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["postmortems"] });
    },
  });
}

// ---------------------------------------------------------------------------
// Configuration et mode

import type { ModeOut, SettingsOut, SettingsTestOut, SettingsValue } from "./types";
import { apiPut } from "./client";

export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => apiGet<SettingsOut>("/settings"),
  });
}

/** Enregistre uniquement les cles modifiees ; invalide configuration, sante et mode. */
export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (values: Record<string, SettingsValue>) =>
      apiPut<SettingsOut>("/settings", { values }),
    onSuccess: (data) => {
      qc.setQueryData(["settings"], data);
    },
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["settings"] }),
        qc.invalidateQueries({ queryKey: ["health"] }),
        qc.invalidateQueries({ queryKey: ["mode"] }),
      ]);
    },
  });
}

export function useTestSettings() {
  return useMutation({
    mutationFn: (target: string) => apiPost<SettingsTestOut>(`/settings/test/${target}`),
  });
}

export function useMode() {
  return useQuery({
    queryKey: ["mode"],
    queryFn: () => apiGet<ModeOut>("/settings/mode"),
    refetchInterval: REFETCH.portfolio,
  });
}

/** Bascule paper / live ; le live exige la phrase de confirmation. */
export function useSetMode() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { mode: "paper" | "live"; confirm?: string }) =>
      apiPost<ModeOut>("/settings/mode", body),
    onSuccess: (data) => {
      qc.setQueryData(["mode"], data);
    },
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["mode"] }),
        qc.invalidateQueries({ queryKey: ["health"] }),
        qc.invalidateQueries({ queryKey: ["portfolio"] }),
        qc.invalidateQueries({ queryKey: ["engines"] }),
        qc.invalidateQueries({ queryKey: ["risk"] }),
      ]);
    },
  });
}

// ---------------------------------------------------------------------------
// Revolut X (conseils en lecture seule)

import type { RevolutXEquityPoint, RevolutXOverviewOut, RevolutXTradeOut } from "./types";

export function useRevolutXOverview() {
  return useQuery({
    queryKey: ["revolutx", "overview"],
    queryFn: () => apiGet<RevolutXOverviewOut>("/revolutx/overview"),
    // plus frequent pendant l'import de l'historique
    refetchInterval: (q) => (q.state.data?.sync_running ? 10_000 : 60_000),
  });
}

export function useRevolutXTrades(limit = 500) {
  return useQuery({
    queryKey: ["revolutx", "trades", limit],
    queryFn: () => apiGet<RevolutXTradeOut[]>("/revolutx/trades", { limit }),
    refetchInterval: 60_000,
  });
}

export function useRevolutXEquity(days = 90) {
  return useQuery({
    queryKey: ["revolutx", "equity", days],
    queryFn: () => apiGet<RevolutXEquityPoint[]>("/revolutx/equity", { days }),
    refetchInterval: 300_000,
  });
}

/** Synchronise le compte et recalcule les conseils ; met a jour toutes les vues Revolut X. */
export function useRevolutXRefresh() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<RevolutXOverviewOut>("/revolutx/refresh"),
    onSuccess: (data) => {
      qc.setQueryData(["revolutx", "overview"], data);
    },
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["revolutx"] });
    },
  });
}

import type {
  RevolutXExecuteIn,
  RevolutXExecuteOut,
  RevolutXExecutionRow,
  RevolutXOrderPlan,
} from "./types";

/** Previsualise l'ordre reel d'une recommandation (aucun envoi). */
export function useRevolutXPreview() {
  return useMutation({
    mutationFn: (body: RevolutXExecuteIn) =>
      apiPost<RevolutXOrderPlan>("/revolutx/execute/preview", body),
  });
}

/** Envoie l'ordre reel (confirmation du montant obligatoire). */
export function useRevolutXExecute() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: RevolutXExecuteIn) => apiPost<RevolutXExecuteOut>("/revolutx/execute", body),
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["revolutx"] });
    },
  });
}

export function useRevolutXExecutions() {
  return useQuery({
    queryKey: ["revolutx", "executions"],
    queryFn: () => apiGet<RevolutXExecutionRow[]>("/revolutx/executions"),
    refetchInterval: 30_000,
  });
}

import type { RevolutXAnalysis } from "./types";

/** Analyse LLM d'une recommandation (sans effet sur le montant ni la regle). */
export function useRevolutXExplain() {
  return useMutation({
    mutationFn: (body: { snapshot_id: number; action: string; asset: string }) =>
      apiPost<RevolutXAnalysis>("/revolutx/explain", body),
  });
}

import type { NewsArticle, NewsDigestHead, NewsDigestWithArticles } from "./types";

export function useNewsDigest(id?: number) {
  return useQuery({
    queryKey: ["news", "digest", id ?? "latest"],
    queryFn: () =>
      apiGet<NewsDigestWithArticles>(id ? `/news/digests/${id}` : "/news/digest/latest"),
    refetchInterval: id ? false : 300_000,
  });
}

export function useNewsDigests() {
  return useQuery({
    queryKey: ["news", "digests"],
    queryFn: () => apiGet<NewsDigestHead[]>("/news/digests"),
  });
}

export function useNewsArticles(params: {
  hours?: number;
  asset?: string;
  tier?: string;
  q?: string;
  relevant?: boolean;
}) {
  const query: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "" || v === false) continue;
    query[k] = typeof v === "boolean" ? "true" : v;
  }
  return useQuery({
    queryKey: ["news", "articles", query],
    queryFn: () => apiGet<NewsArticle[]>("/news", query),
  });
}

export function useNewsTerms() {
  return useQuery({
    queryKey: ["news", "terms"],
    queryFn: () => apiGet<Record<string, string[]>>("/news/terms"),
  });
}

export function useNewsRefresh() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<NewsDigestWithArticles>("/news/digest/refresh"),
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["news"] });
    },
  });
}

import type {
  AutobotAiViewRow,
  AutobotDecisionRow,
  AutobotMethod,
  AutobotOrderRow,
  AutobotRun,
  AutobotStatus,
} from "./types";

export function useAutobotStatus() {
  return useQuery({
    queryKey: ["autobot", "status"],
    queryFn: () => apiGet<AutobotStatus>("/autobot/status"),
    refetchInterval: 30_000,
  });
}

export function useAutobotDecisions() {
  return useQuery({
    queryKey: ["autobot", "decisions"],
    queryFn: () => apiGet<AutobotDecisionRow[]>("/autobot/decisions", { limit: 100 }),
    refetchInterval: 60_000,
  });
}

export function useAutobotOrders(book: "ia" | "sans_ia" = "ia") {
  return useQuery({
    queryKey: ["autobot", "orders", book],
    queryFn: () => apiGet<AutobotOrderRow[]>("/autobot/orders", { book }),
    refetchInterval: 60_000,
  });
}

export function useAutobotEquity() {
  return useQuery({
    queryKey: ["autobot", "equity"],
    queryFn: () => apiGet<{ ts: string; ia: number; sans_ia: number }[]>("/autobot/equity"),
    refetchInterval: 60_000,
  });
}

export function useAutobotAiViews() {
  return useQuery({
    queryKey: ["autobot", "ai-views"],
    queryFn: () => apiGet<AutobotAiViewRow[]>("/autobot/ai-views"),
  });
}

export function useAutobotMethod() {
  return useQuery({
    queryKey: ["autobot", "method"],
    queryFn: () => apiGet<AutobotMethod>("/autobot/method"),
  });
}

/** Actions du proprietaire : demarrer (mode ombre), pause, reprise, cycle, arret. */
export function useAutobotAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (a: { path: string; body?: unknown }) =>
      apiPost<AutobotRun | Record<string, unknown>>(a.path, a.body),
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["autobot"] });
    },
  });
}
