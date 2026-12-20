// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
// Types miroir des schemas Pydantic du backend (backend/app/api/schemas.py).

export type { Health } from "./client";

export interface EngineOut {
  name: string;
  mode: string;
  status: string;
  last_seen: string | null;
  details: Record<string, unknown>;
}

export interface PositionOut {
  id: number;
  engine: string;
  strategy: string;
  pair: string;
  side: string;
  status: string;
  opened_at: string;
  closed_at: string | null;
  entry_price: number;
  exit_price: number | null;
  qty: number;
  notional_usd: number;
  pnl_net: number;
  fees: number;
  funding: number;
  exit_reason: string | null;
  explanation_text: string | null;
  exit_explanation_text: string | null;
  unrealized_pnl?: number | null;
  liq_distance?: number | null;
}

export interface OrderOut {
  id: number;
  engine: string;
  position_id: number | null;
  pair: string;
  side: string;
  order_type: string;
  qty: number;
  price: number;
  fill_price: number | null;
  fees: number;
  status: string;
  ts: string;
  details: Record<string, unknown>;
}

export interface TimelineEvent {
  ts: string;
  kind: string;
  label: string;
  details: Record<string, unknown>;
}

/** Forme des inputs stockes a l'ouverture (core_paper / funding_arb). Les cles sont libres. */
export interface PositionInputs {
  rule?: string;
  reason?: string;
  metrics?: Record<string, unknown>;
  params?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface PositionDetailOut extends PositionOut {
  inputs: PositionInputs;
  state: Record<string, unknown>;
  orders: OrderOut[];
  timeline: TimelineEvent[];
}

export interface PnlDailyOut {
  date: string;
  engine: string;
  pnl_net: number;
  fees: number;
  funding: number;
  exposure: number;
  equity: number;
  btc_hold_ref: number;
}

export interface EnginePortfolio {
  name: string;
  status: string;
  mode: string;
  equity_usd: number;
  initial_capital_usd: number;
  realized: number;
  unrealized: number;
  fees: number;
  funding: number;
  exposure_usd: number;
  open_positions: number;
  min_liq_distance: number | null;
}

export interface PortfolioOut {
  mode: string;
  total_equity_usd: number;
  total_initial_usd: number;
  pnl_total: number;
  pnl_day: number;
  pnl_week: number;
  pnl_month: number;
  exposure_usd: number;
  min_liq_distance: number | null;
  kill_switch_active: boolean;
  kill_switch_reason: string | null;
  engines: EnginePortfolio[];
  btc_hold_pnl: number | null;
}

export interface RiskEventOut {
  id: number;
  ts: string;
  type: string;
  severity: string;
  engine: string | null;
  details: Record<string, unknown>;
  action: string;
}

export interface KillSwitchOut {
  active: boolean;
  activated_at: string | null;
  reason: string | null;
  activated_by: string | null;
}

export type EngineAction = "start" | "stop";

export interface KillSwitchIn {
  active: boolean;
  reason?: string;
  by?: string;
}

export type RiskSeverity = "info" | "warning" | "critical";

export interface LlmCallOut {
  id: number;
  agent: string;
  ts: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  ok: boolean;
  error: string | null;
  response_preview: string;
}

export type BacktestEngine = "funding_arb" | "freqtrade";

/** Les metriques sont un JSON libre cote backend ; voir lib/backtests.ts pour la lecture typee. */
export interface BacktestOut {
  id: number;
  run_id: string;
  engine: BacktestEngine | string;
  strategy: string;
  created_at: string;
  params: Record<string, unknown>;
  metrics: Record<string, unknown>;
  report_url: string | null;
}

export interface FundingArbGridRow {
  entry: number;
  exit: number;
  annualized_return: number;
  sharpe: number;
  max_drawdown: number;
  rotations: number;
  total_funding: number;
  total_fees: number;
  exposure_pct: number;
  best: boolean;
}

export interface FreqtradeWindow {
  train: string;
  test: string;
  trades: number;
  profit_total: number;
  sharpe: number;
  max_drawdown: number;
  winrate: number;
  market_change: number;
  params: Record<string, unknown>;
}

export type CandidateStatus =
  | "sourced"
  | "rejected"
  | "filtered"
  | "scored"
  | "pending_approval"
  | "approved"
  | "expired"
  | "entered"
  | "closed";

export interface CandidateMarket {
  liquidity_usd?: number | null;
  volume_24h_usd?: number | null;
  price_usd?: number | null;
  fdv_usd?: number | null;
  age_hours?: number | null;
  pair_address?: string | null;
  dex?: string | null;
  url?: string | null;
}

export interface FilterCheck {
  name: string;
  label: string;
  passed: boolean;
  value: number | boolean | null;
  threshold: number | boolean | null;
  unit: string;
}

export interface CandidateFilters {
  passed: boolean;
  checks: FilterCheck[];
}

export type LlmSubscoreKey =
  "team" | "backers" | "utility" | "traction" | "news_coherence" | "shill_signals";

export interface LlmReasoning {
  score: number;
  summary: string;
  team: number;
  backers: number;
  utility: number;
  traction: number;
  news_coherence: number;
  shill_signals: number;
  comments?: Partial<Record<LlmSubscoreKey, string>>;
  risks: string[];
}

export interface CandidateOut {
  id: number;
  token: string;
  name: string;
  chain: string;
  contract: string;
  source: string;
  sources: string[];
  first_seen: string;
  launched_at: string | null;
  market: CandidateMarket;
  filters: CandidateFilters | null;
  filters_passed: boolean | null;
  filters_at: string | null;
  llm_score: number | null;
  llm_reasoning: LlmReasoning | null;
  scored_at: string | null;
  status: CandidateStatus;
  approved_by: string | null;
  approved_at: string | null;
  approval_expires_at: string | null;
  position_id: number | null;
}

export interface CandidateStatsOut {
  counts: Partial<Record<CandidateStatus, number>>;
}

export interface HypothesisOut {
  parameter: string;
  engine: string;
  current_value: unknown;
  proposed_value: unknown;
  justification: string;
  backtest_required: boolean;
}

export interface PostmortemOut {
  id: number;
  week: string;
  created_at: string;
  report_md: string;
  hypotheses: HypothesisOut[];
  applied: boolean;
}

// ---------------------------------------------------------------------------
// Configuration (backend/app/api/settings.py)

export type SettingsFieldKind = "secret" | "text" | "number" | "bool" | "select" | "multiselect";
export type SettingsValue = string | number | boolean | null;

export interface SettingsFieldOut {
  key: string;
  label: string;
  group: string;
  kind: SettingsFieldKind;
  options?: string[] | null;
  value: SettingsValue;
  set: boolean;
  source: "panel" | "env" | "default";
  description: string;
  restart_required: boolean;
  multiline?: boolean;
}

export interface SettingsGroupOut {
  id: string;
  label: string;
  description: string;
  test_target: string | null;
}

export interface SettingsOut {
  groups: SettingsGroupOut[];
  fields: SettingsFieldOut[];
}

export interface SettingsTestOut {
  ok: boolean;
  message: string;
  details?: Record<string, unknown> | null;
}

export interface ModeRequirement {
  label: string;
  ok: boolean;
}

export interface ModeOut {
  mode: "paper" | "live";
  live_trading_flag: boolean;
  confirm_phrase: string;
  requirements: ModeRequirement[];
}

// ---------------------------------------------------------------------------
// Revolut X (backend/app/api/revolutx.py, payload de app/revolutx/service.py)

export type RevolutXStance =
  "strong_buy" | "buy" | "hold" | "reduce" | "exit" | "unknown" | "satellite" | "opportunity";

export type RevolutXRule =
  | "hard_stop"
  | "stop_loss"
  | "trend_exit"
  | "trend_reduce"
  | "concentration"
  | "trend_buy"
  | "satellite_buy"
  | "opportunity_buy";

export interface RevolutXRecommendation {
  action: "buy" | "sell";
  asset: string;
  amount_usd: number;
  qty: number;
  price_usd: number;
  rule: RevolutXRule;
  score: number | null;
  stance: RevolutXStance;
  headline: string;
  reasons: string[];
  est_fee_usd: number;
  est_slippage_usd: number;
  fraction_of_holding: number | null;
  inputs: Record<string, unknown>;
}

export interface RevolutXComponents {
  ema_trend?: number;
  donchian?: number;
  regime?: number;
  sentiment?: number;
}

export interface RevolutXWalletRow {
  asset: string;
  symbol: string;
  qty: number;
  available_qty: number;
  staked_qty: number;
  price_usd: number;
  value_usd: number;
  weight: number;
  avg_cost_usd: number | null;
  qty_unknown_cost: number;
  unrealized_pnl_usd: number | null;
  unrealized_return: number | null;
  score: number | null;
  stance: RevolutXStance;
  target_weight: number | null;
  components: RevolutXComponents;
  vetoes: string[];
  reasons: string[];
}

export interface RevolutXMarketRow {
  asset: string;
  symbol: string;
  price_usd: number;
  change_1d: number | null;
  volume_24h_usd: number | null;
  score: number | null;
  stance: RevolutXStance;
  target_weight: number | null;
  components: RevolutXComponents;
  vetoes: string[];
  reasons: string[];
  funding_annualized: number | null;
  sentiment: number | null;
  news?: RevolutXNewsScore | null;
  satellite_approved: boolean;
  major: boolean;
  held: boolean;
}

export interface RevolutXNewsScore {
  score: number;
  confidence: number;
  n_news: number;
  rationale: string;
  facts: string[];
  ts: string;
}

export interface RevolutXMarketContext {
  fear_greed: number | null;
  fear_greed_label: string | null;
  sentiment_mode: string;
}

export interface RevolutXAnalysis {
  summary: string;
  risks: string[];
  news_considered: string[];
  coherence: "coherent" | "prudence" | "contradiction";
  why: string;
  model: string;
  n_news: number;
  cached: boolean;
}

export interface RevolutXTradeRef {
  asset: string;
  pnl_usd: number | null;
  return_pct: number | null;
  ts: number;
  order_id: string;
}

export interface RevolutXStats {
  n_trades: number;
  n_buys: number;
  n_sells: number;
  realized_pnl_usd: number;
  realized_pnl_recent_usd: number | null;
  unrealized_pnl_usd: number;
  total_pnl_usd: number;
  wins: number;
  losses: number;
  win_rate: number | null;
  avg_win_usd: number | null;
  avg_loss_usd: number | null;
  profit_factor: number | null;
  best_trade: RevolutXTradeRef | null;
  worst_trade: RevolutXTradeRef | null;
  fees_usd: number;
  volume_usd: number;
  unknown_cost_value_usd: number;
  first_trade_ts: number | null;
  last_trade_ts: number | null;
}

export interface RevolutXEngineRow {
  id: string;
  status: "ok" | "info" | "warning" | "blocked";
  detail: string;
}

export interface RevolutXBacktestPerf {
  total_return: number;
  annualized_return: number;
  sharpe: number;
  max_drawdown: number;
}

export interface RevolutXBacktestBrief {
  run_id: string;
  verdict: "positive" | "defensive" | "negative" | null;
  start: string | null;
  end: string | null;
  total_return: number | null;
  annualized_return: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  benchmarks: Partial<Record<"basket" | "btc", RevolutXBacktestPerf>>;
}

export interface RevolutXSummary {
  total_value_usd: number;
  cash_usd: number;
  cash_total_usd: number;
  cash_weight: number;
  invested_usd: number;
  min_cash_usd: number;
  entries_allowed: boolean;
  sell_total_usd: number;
  buy_total_usd: number;
  est_costs_usd: number;
  n_sells: number;
  n_buys: number;
}

export interface RevolutXSync {
  backfill_done: boolean;
  backfill_from: string | null;
  synced_until: string | null;
  last_sync_at: string | null;
  last_error: string | null;
}

export interface RevolutXProfitDay {
  date: string;
  profit_usd: number;
  cumulative_usd: number;
  realized_usd: number;
  fees_usd: number;
  book_value_usd: number;
}

export interface RevolutXProfitKpi {
  money_in_usd: number;
  money_in_usd_now: number;
  money_in_by_currency: Record<string, number>;
  deposits_usd: number;
  withdrawals_usd: number;
  spot_value_usd: number;
  profit_usd: number;
  trading_profit_usd: number;
  staking_value_usd: number;
  other_usd: number;
}

export interface RevolutXProfit {
  kpi: RevolutXProfitKpi;
  series: RevolutXProfitDay[];
  transfers: { id: string; ts: string; currency: string; amount: number }[];
  rewards: { asset: string; qty: number; value_usd: number | null }[];
  missing_rates: string[];
}

export interface RevolutXOpportunityCheck {
  name: string;
  label: string;
  passed: boolean | null;
  value: string;
}

export interface RevolutXCatalyst {
  fact: string;
  source: string;
  tier: string;
}

export interface RevolutXOpportunity {
  asset: string;
  name: string;
  symbol: string | null;
  price_usd: number | null;
  volume_24h_usd: number | null;
  market_cap_usd: number | null;
  market_cap_rank: number | null;
  selected: boolean;
  recommended: boolean;
  filters_passed: boolean;
  checks: RevolutXOpportunityCheck[];
  quant_score: number;
  quant_components: Record<string, number>;
  ai_score: number | null;
  total_score: number;
  reasons: string[];
  warnings: string[];
  catalysts: RevolutXCatalyst[];
  risks: string[];
  thesis: string;
  studied_at: string | null;
}

export interface RevolutXSourceStatus {
  id: string;
  label: string;
  tier: string;
  status: "ok" | "info" | "warning" | "missing_key" | "unavailable";
  detail: string;
}

export interface RevolutXOpportunities {
  candidates: RevolutXOpportunity[];
  pocket: { held_alt_weight: number; pocket_max: number; weight: number; max_picks: number };
  sources: RevolutXSourceStatus[];
  params: Record<string, number>;
}

export interface RevolutXPayload {
  generated_at: string;
  advice_only: boolean;
  summary: RevolutXSummary;
  recommendations: RevolutXRecommendation[];
  wallet: RevolutXWalletRow[];
  cash: { currency: string; qty: number; value_usd: number }[];
  market: RevolutXMarketRow[];
  stats: RevolutXStats;
  engines: RevolutXEngineRow[];
  backtest: RevolutXBacktestBrief | null;
  params: Record<string, number>;
  params_version: number;
  warnings: string[];
  unpriced_balances: string[];
  sync: RevolutXSync;
  profit?: RevolutXProfit | null;
  market_context?: RevolutXMarketContext;
  opportunities?: RevolutXOpportunities | null;
  asset_names?: Record<string, string>;
}

export interface RevolutXOverviewOut {
  configured: boolean;
  snapshot_id: number | null;
  generated_at: string | null;
  payload: RevolutXPayload | null;
  sync_running: boolean;
}

export interface RevolutXTradeOut {
  id: string;
  ts: string;
  symbol: string;
  asset: string;
  side: "buy" | "sell";
  order_type: string;
  qty: number;
  price: number;
  quote: string;
  value_usd: number | null;
  fee_usd: number | null;
  fee_known: boolean;
  realized_pnl_usd: number | null;
  return_pct: number | null;
  cost_basis_usd: number | null;
  unmatched_qty: number;
}

export interface RevolutXEquityPoint {
  ts: string;
  total_value_usd: number;
  realized_pnl_usd: number | null;
  unrealized_pnl_usd: number | null;
}

export interface RevolutXExecuteIn {
  snapshot_id: number;
  action: "buy" | "sell";
  asset: string;
  order_type: "market" | "limit";
  /** Part de la recommandation executee, entre 0,01 et 1. */
  fraction: number;
  confirm_amount_usd?: number;
  /** Ordre manuel sur une opportunite speculative (ADR-026). */
  source?: "recommendation" | "manual_opportunity";
  amount_usd?: number;
  intent_id?: string;
  confirm_asset?: string;
}

export interface RevolutXOrderPlan {
  allowed: boolean;
  blockers: string[];
  action: string;
  asset: string;
  symbol: string | null;
  side: string;
  order_type: "market" | "limit";
  fraction: number;
  base_size: string | null;
  quote_size: string | null;
  price: string | null;
  est_price_usd: number | null;
  est_amount_usd: number;
  est_fee_usd: number;
  client_order_id: string;
  already_sent: boolean;
  warnings: string[];
  source?: string;
}

export interface RevolutXExecuteOut {
  plan: RevolutXOrderPlan;
  venue_order_id: string;
  state: string;
}

export interface RevolutXExecutionRow {
  client_order_id: string;
  snapshot_id: number;
  action: string;
  asset: string;
  symbol: string;
  order_type: string;
  est_amount_usd: number;
  fraction: number;
  status: string;
  venue_order_id: string | null;
  error: string | null;
  created_at: string;
}

// ---------------------------------------------------------------------------
// News (ADR-027)

export interface NewsArticle {
  id: number;
  title: string;
  summary: string;
  url: string;
  source: string;
  tier: string | null;
  published_at: string;
  score: number;
  assets: string[];
  reasons: string[];
}

export interface NewsFact {
  text: string;
  article_id: number;
}

export interface NewsDigestHead {
  id: number;
  ts: string;
  mode: "llm" | "sans_llm";
  model: string;
  trigger: string;
  n_articles: number;
}

export interface NewsDigest extends NewsDigestHead {
  headline: string | null;
  themes: { title: string; summary: string; assets: string[]; facts: NewsFact[] }[];
  by_asset: {
    asset: string;
    summary: string;
    tone: "positive" | "neutre" | "negative";
    facts: NewsFact[];
  }[];
  calendar: { date: string; event: string; assets: string[]; article_id: number }[];
  watch: string[];
}

export interface NewsDigestWithArticles {
  digest: NewsDigest | null;
  articles: NewsArticle[];
}

// ---------------------------------------------------------------------------
// AutoCryptoBot (ADR-028)

export interface AutobotBreaker {
  kind: string;
  action: string;
  reason: string;
}

export interface AutobotRun {
  id: number;
  created_at: string;
  mode: "shadow" | "live";
  status: "running" | "paused" | "stopped";
  budget_eur: number;
  budget_usd: number;
  eur_usd: number;
  params_version: number;
  pause_reason: string | null;
  no_buy_day: string | null;
  stopped_at: string | null;
  last_cycle_at: string | null;
  breakers: AutobotBreaker[];
  shadow_days: number;
}

export interface AutobotBook {
  book: "ia" | "sans_ia";
  cash_usd: number;
  equity_usd: number;
  pnl_usd: number;
  pnl_pct: number;
  fees_usd: number;
  day_start_equity_usd: number | null;
}

export interface AutobotPosition {
  book: "ia" | "sans_ia";
  asset: string;
  qty: number;
  avg_cost_usd: number;
  tp_done: number;
  opened_at: string;
}

export interface AutobotStatus {
  run: AutobotRun | null;
  books: AutobotBook[];
  positions: AutobotPosition[];
  limits: Record<string, number>;
  max_budget_eur: number;
  live_gate: { implemented: boolean; conditions: { label: string; ok: boolean | null }[] };
}

export interface AutobotSignalRow {
  action: "buy" | "sell";
  asset: string;
  amount_usd: number;
  rule: string;
  reasons: string[];
  fee_usd: number;
}

export interface AutobotDecisionRow {
  id: number;
  ts: string;
  kind: string;
  equity_ia_usd: number;
  equity_sans_ia_usd: number;
  n_signals: number;
  skipped: boolean;
  payload: {
    meta?: Record<string, number | null>;
    breakers?: AutobotBreaker[];
    books?: Record<
      string,
      {
        equity_after: number;
        spec_share: number;
        targets: Record<string, number>;
        signals: AutobotSignalRow[];
        scores: Record<
          string,
          { quant: number | null; ai: number | null; combined: number | null; eligible: boolean }
        >;
      }
    >;
  };
}

export interface AutobotOrderRow {
  id: number;
  ts: string;
  mode: string;
  action: "buy" | "sell";
  asset: string;
  qty: number;
  price_usd: number;
  amount_usd: number;
  fee_usd: number;
  slippage_usd: number;
  rule: string;
  status: string;
  order_type?: string;
  venue_order_id?: string | null;
  error?: string | null;
  realized_pnl_usd: number | null;
  reasons: string[];
}

export interface AutobotAiViewRow {
  asset: string;
  ts: string;
  conviction: number;
  horizon: string;
  thesis: string;
  facts: { text: string; source: string }[];
}

export interface AutobotMethod {
  params: Record<string, number | boolean>;
  params_version: number;
  limits: Record<string, number>;
  backtest: {
    run_id: string;
    created_at: string;
    metrics: {
      start?: string;
      end?: string;
      verdict?: string;
      variants?: Record<
        string,
        {
          total_return: number;
          sharpe: number;
          max_drawdown: number;
          orders: number;
          fees_usd: number;
        }
      >;
      benchmarks?: Record<
        string,
        { total_return: number; sharpe: number; max_drawdown: number } | null
      >;
      walk_forward?: {
        oos: { total_return: number; sharpe: number; max_drawdown: number };
        oos_btc: { total_return: number; sharpe: number; max_drawdown: number } | null;
        criterion_passed: boolean;
        windows: {
          test_start: number;
          test_end: number;
          variant: string;
          test_return: number;
          btc_return: number | null;
        }[];
      };
    };
  } | null;
}
