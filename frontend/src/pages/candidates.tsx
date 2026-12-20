// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Fragment, useEffect, useState } from "react";
import { Term } from "@/components/term";
import { PageHeader } from "@/components/page-header";
import { Link } from "react-router-dom";
import { Check, ExternalLink, X } from "lucide-react";
import { useCandidateDecision, useCandidates, useCandidateStats } from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { CandidateOut, CandidateStatus, FilterCheck, LlmReasoning } from "@/api/types";
import { EmptyState, ErrorState } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import {
  ALL_STATUSES,
  checkTitle,
  fmtCheckValue,
  fmtCompactUsd,
  fmtCountdown,
  fmtHours,
  PIPELINE_STAGES,
  SIDE_STAGES,
  STATUS_LABEL,
  STATUS_VARIANT,
  SUBSCORES,
} from "@/lib/candidates";
import { fmtNum } from "@/lib/format";
import { cn, fmtDate, fmtUsd } from "@/lib/utils";

const FILTER_SLOTS = 6;
const DECIDED_BY = "ui";

/** Horloge partagee pour les comptes a rebours, rafraichie toutes les 30 s. */
function useNow(intervalMs = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}

export function StatusBadge({ status }: { status: CandidateStatus }) {
  return (
    <Badge variant={STATUS_VARIANT[status] ?? "outline"}>{STATUS_LABEL[status] ?? status}</Badge>
  );
}

// ---------------------------------------------------------------------------
// Pipeline

function StageTile({
  label,
  count,
  active,
  onClick,
  muted = false,
}: {
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
  muted?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "flex min-w-[7rem] flex-col rounded-lg border px-3 py-2 text-left transition-colors",
        active ? "border-primary bg-primary/10" : "border-border bg-card hover:bg-muted/50",
        muted && !active && "opacity-70",
      )}
    >
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-lg font-semibold tabular-nums">{count}</span>
    </button>
  );
}

function Pipeline({
  counts,
  filter,
  onFilter,
}: {
  counts: Partial<Record<CandidateStatus, number>>;
  filter: string;
  onFilter: (status: string) => void;
}) {
  const toggle = (s: CandidateStatus) => onFilter(filter === s ? "" : s);
  return (
    <section aria-label="Pipeline satellite" className="flex flex-wrap items-center gap-2">
      {PIPELINE_STAGES.map((s, i) => (
        <Fragment key={s.status}>
          {i > 0 && (
            <span className="text-muted-foreground" aria-hidden="true">
              →
            </span>
          )}
          <StageTile
            label={s.label}
            count={counts[s.status] ?? 0}
            active={filter === s.status}
            onClick={() => toggle(s.status)}
          />
        </Fragment>
      ))}
      <span className="mx-1 hidden h-8 w-px bg-border sm:block" aria-hidden="true" />
      {SIDE_STAGES.map((s) => (
        <StageTile
          key={s.status}
          label={s.label}
          count={counts[s.status] ?? 0}
          active={filter === s.status}
          onClick={() => toggle(s.status)}
          muted
        />
      ))}
    </section>
  );
}

// ---------------------------------------------------------------------------
// Filtres durs

function FilterDots({ c }: { c: CandidateOut }) {
  const checks = c.filters?.checks ?? [];
  const slots = Array.from({ length: Math.max(FILTER_SLOTS, checks.length) }, (_, i) => checks[i]);
  return (
    <span className="inline-flex items-center gap-1" aria-label="Filtres durs">
      {slots.map((chk, i) => (
        <span
          key={i}
          role="img"
          title={chk ? checkTitle(chk) : "non évalué"}
          aria-label={chk ? checkTitle(chk) : "non évalué"}
          data-state={chk ? (chk.passed ? "pass" : "fail") : "unknown"}
          className={cn(
            "inline-block h-2.5 w-2.5 rounded-full",
            chk ? (chk.passed ? "bg-positive" : "bg-negative") : "bg-muted-foreground/40",
          )}
        />
      ))}
    </span>
  );
}

function FilterList({ checks }: { checks: FilterCheck[] }) {
  if (checks.length === 0) {
    return <p className="text-sm text-muted-foreground">Filtres non évalués.</p>;
  }
  return (
    <ul className="space-y-1 text-sm">
      {checks.map((chk) => (
        <li key={chk.name} className="flex items-start gap-2">
          {chk.passed ? (
            <Check className="mt-0.5 h-4 w-4 shrink-0 text-positive" aria-label="ok" />
          ) : (
            <X className="mt-0.5 h-4 w-4 shrink-0 text-negative" aria-label="échec" />
          )}
          <span className="flex-1">
            <span>{chk.label}</span>
            <span className="ml-2 font-mono text-xs text-muted-foreground">
              {fmtCheckValue(chk.value, chk.unit)} / seuil {fmtCheckValue(chk.threshold, chk.unit)}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------------------
// Analyse LLM

function ScoreBar({ label, value, comment }: { label: string; value: number; comment?: string }) {
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div className="space-y-0.5">
      <div className="flex items-center justify-between text-xs">
        <span>{label}</span>
        <span className="tabular-nums text-muted-foreground">{fmtNum(value, 0)}</span>
      </div>
      <div
        className="h-1.5 w-full rounded bg-muted"
        role="meter"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
      >
        <div className="h-full rounded bg-primary" style={{ width: `${pct}%` }} />
      </div>
      {comment && <p className="text-xs text-muted-foreground">{comment}</p>}
    </div>
  );
}

function ReasoningView({ r }: { r: LlmReasoning }) {
  return (
    <div className="space-y-3 text-sm">
      <p>
        <span className="text-muted-foreground">Score : </span>
        <span className="font-semibold tabular-nums">{fmtNum(r.score, 0)} / 100</span>
      </p>
      {r.summary && <p className="whitespace-pre-wrap">{r.summary}</p>}
      <div className="grid gap-2 sm:grid-cols-2">
        {SUBSCORES.map((s) => (
          <ScoreBar
            key={s.key}
            label={s.label}
            value={r[s.key] ?? 0}
            comment={r.comments?.[s.key]}
          />
        ))}
      </div>
      {r.risks && r.risks.length > 0 && (
        <div>
          <h5 className="mb-1 text-xs font-medium uppercase text-muted-foreground">Risques</h5>
          <ul className="list-disc space-y-0.5 pl-5 text-xs">
            {r.risks.map((risk, i) => (
              <li key={i}>{risk}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Detail d'un candidat

function CandidateDetail({ c }: { c: CandidateOut }) {
  const m = c.market ?? {};
  return (
    <div className="grid gap-4 py-2 lg:grid-cols-3">
      <div className="space-y-2">
        <h4 className="text-xs font-medium uppercase text-muted-foreground">
          Filtres durs{" "}
          {c.filters && (
            <Badge variant={c.filters.passed ? "positive" : "negative"} className="ml-1">
              {c.filters.passed ? "passés" : "échoués"}
            </Badge>
          )}
        </h4>
        <FilterList checks={c.filters?.checks ?? []} />
        {c.filters_at && (
          <p className="text-xs text-muted-foreground">Évalués le {fmtDate(c.filters_at)}</p>
        )}
      </div>
      <div className="space-y-2">
        <h4 className="text-xs font-medium uppercase text-muted-foreground">Analyse LLM</h4>
        {c.llm_reasoning ? (
          <ReasoningView r={c.llm_reasoning} />
        ) : (
          <p className="text-sm text-muted-foreground">Pas encore scoré.</p>
        )}
        {c.scored_at && (
          <p className="text-xs text-muted-foreground">Scoré le {fmtDate(c.scored_at)}</p>
        )}
      </div>
      <div className="space-y-2 text-sm">
        <h4 className="text-xs font-medium uppercase text-muted-foreground">Marché et liens</h4>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted-foreground">Nom</dt>
          <dd>{c.name || "-"}</dd>
          <dt className="text-muted-foreground">Chaîne</dt>
          <dd>{c.chain}</dd>
          <dt className="text-muted-foreground">Sources</dt>
          <dd>{(c.sources?.length ? c.sources : [c.source]).join(", ")}</dd>
          <dt className="text-muted-foreground">Prix</dt>
          <dd className="tabular-nums">{fmtUsd(m.price_usd ?? null, 6)}</dd>
          <dt className="text-muted-foreground">FDV</dt>
          <dd className="tabular-nums">{fmtCompactUsd(m.fdv_usd)}</dd>
          <dt className="text-muted-foreground">DEX</dt>
          <dd>{m.dex ?? "-"}</dd>
          <dt className="text-muted-foreground">Premier repérage</dt>
          <dd>{fmtDate(c.first_seen)}</dd>
          <dt className="text-muted-foreground">Lancement</dt>
          <dd>{fmtDate(c.launched_at)}</dd>
          {c.approved_by && (
            <>
              <dt className="text-muted-foreground">Approuvé par</dt>
              <dd>
                {c.approved_by} le {fmtDate(c.approved_at)}
              </dd>
            </>
          )}
          {c.position_id !== null && (
            <>
              <dt className="text-muted-foreground">Position</dt>
              <dd>
                <Link to={`/positions/${c.position_id}`} className="text-primary hover:underline">
                  #{c.position_id}
                </Link>
              </dd>
            </>
          )}
        </dl>
        <div>
          <div className="text-muted-foreground">Contrat</div>
          <code className="block break-all font-mono text-xs">{c.contract || "-"}</code>
        </div>
        {m.pair_address && (
          <div>
            <div className="text-muted-foreground">Paire</div>
            <code className="block break-all font-mono text-xs">{m.pair_address}</code>
          </div>
        )}
        {m.url && (
          <a
            href={m.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-primary hover:underline"
          >
            Voir le marché <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tableau

const COLUMNS = 11;

function CandidateRow({
  c,
  now,
  expanded,
  onToggle,
  onApprove,
  onReject,
  busy,
}: {
  c: CandidateOut;
  now: number;
  expanded: boolean;
  onToggle: () => void;
  onApprove: () => void;
  onReject: () => void;
  busy: boolean;
}) {
  const m = c.market ?? {};
  const pending = c.status === "pending_approval";
  return (
    <>
      <TR
        className="cursor-pointer"
        aria-expanded={expanded}
        onClick={onToggle}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onToggle();
          }
        }}
        tabIndex={0}
      >
        <TD>
          <div className="font-medium">{c.token}</div>
          <div className="text-xs text-muted-foreground">{c.name}</div>
        </TD>
        <TD>{c.chain}</TD>
        <TD className="text-xs text-muted-foreground">
          {(c.sources?.length ? c.sources : [c.source]).join(", ")}
        </TD>
        <TD className="text-right tabular-nums">{fmtCompactUsd(m.liquidity_usd)}</TD>
        <TD className="text-right tabular-nums">{fmtCompactUsd(m.volume_24h_usd)}</TD>
        <TD className="text-right tabular-nums">{fmtHours(m.age_hours)}</TD>
        <TD>
          <FilterDots c={c} />
        </TD>
        <TD className="text-right tabular-nums">
          {c.llm_score === null ? (
            <span className="text-muted-foreground">-</span>
          ) : (
            fmtNum(c.llm_score, 0)
          )}
        </TD>
        <TD>
          <StatusBadge status={c.status} />
        </TD>
        <TD className="whitespace-nowrap text-xs">
          {pending ? (
            <span
              className={
                fmtCountdown(c.approval_expires_at, now) === "expiré" ? "text-negative" : ""
              }
            >
              {fmtCountdown(c.approval_expires_at, now)}
            </span>
          ) : (
            <span className="text-muted-foreground">-</span>
          )}
        </TD>
        <TD>
          {pending && (
            <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
              <Button size="sm" onClick={onApprove} disabled={busy}>
                Approuver
              </Button>
              <Button size="sm" variant="outline" onClick={onReject} disabled={busy}>
                Rejeter
              </Button>
            </div>
          )}
        </TD>
      </TR>
      {expanded && (
        <tr className="border-b border-border bg-muted/30">
          <td colSpan={COLUMNS} className="px-4">
            <CandidateDetail c={c} />
          </td>
        </tr>
      )}
    </>
  );
}

const BASE_TABS = [
  { id: "tous", label: "Tous" },
  { id: "pending_approval", label: "À approuver" },
  { id: "entered", label: "En position" },
  { id: "rejected", label: "Rejetés" },
];
const CANDIDATE_TABS: readonly string[] = ["tous", ...ALL_STATUSES.map((s) => s.status)];

export function CandidatesPage() {
  const [tab, setTab] = useTabParam(CANDIDATE_TABS, "tous");
  const status = tab === "tous" ? "" : tab;
  const setStatus = (next: string) => setTab(next === "" ? "tous" : next);
  const [expanded, setExpanded] = useState<number | null>(null);
  const stats = useCandidateStats();
  const candidates = useCandidates({ status: status || undefined, limit: 200 });
  const decision = useCandidateDecision();
  const now = useNow();

  const approve = (c: CandidateOut) => {
    if (!window.confirm(`Approuver ${c.token} pour une entrée satellite ?`)) return;
    decision.mutate({ id: c.id, action: "approve", by: DECIDED_BY });
  };
  const reject = (c: CandidateOut) => {
    const reason = window.prompt(`Raison du rejet de ${c.token}`);
    if (reason === null || reason.trim() === "") return;
    decision.mutate({ id: c.id, action: "reject", by: DECIDED_BY, reason: reason.trim() });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageHeader pageId="candidates" />
      </div>

      {stats.isError && <ErrorState error={stats.error} />}
      <Pipeline counts={stats.data?.counts ?? {}} filter={status} onFilter={setStatus} />

      {decision.isError && (
        <p className="text-sm text-negative" role="alert">
          Erreur : {apiErrorMessage(decision.error)}
        </p>
      )}

      <Tabs
        label="Statut des candidats"
        value={tab}
        onChange={setTab}
        items={[
          ...BASE_TABS.map((t) => ({
            ...t,
            count: t.id === "tous" ? null : (stats.data?.counts[t.id as CandidateStatus] ?? null),
          })),
          // filtre choisi depuis une tuile du pipeline, hors onglets fixes
          ...(BASE_TABS.some((t) => t.id === tab)
            ? []
            : [{ id: tab, label: ALL_STATUSES.find((s) => s.status === tab)?.label ?? tab }]),
        ]}
      >
        <Card>
          <CardContent className="px-0 pt-0">
            {candidates.isPending && (
              <p className="p-4 text-sm text-muted-foreground">Chargement des candidats...</p>
            )}
            {candidates.isError && <ErrorState error={candidates.error} />}
            {candidates.data && candidates.data.length === 0 && (
              <EmptyState>Aucun candidat pour ce filtre.</EmptyState>
            )}
            {candidates.data && candidates.data.length > 0 && (
              <Table>
                <THead>
                  <TR>
                    <TH>Token</TH>
                    <TH>Chaîne</TH>
                    <TH>Source(s)</TH>
                    <TH className="text-right">
                      <Term id="liquidity">Liquidité</Term>
                    </TH>
                    <TH className="text-right">
                      <Term id="volume_ratio">Volume 24 h</Term>
                    </TH>
                    <TH className="text-right">
                      <Term id="age">Âge</Term>
                    </TH>
                    <TH>Filtres</TH>
                    <TH className="text-right">Score</TH>
                    <TH>Statut</TH>
                    <TH>Expiration</TH>
                    <TH>Actions</TH>
                  </TR>
                </THead>
                <TBody>
                  {candidates.data.map((c) => (
                    <CandidateRow
                      key={c.id}
                      c={c}
                      now={now}
                      expanded={expanded === c.id}
                      onToggle={() => setExpanded(expanded === c.id ? null : c.id)}
                      onApprove={() => approve(c)}
                      onReject={() => reject(c)}
                      busy={decision.isPending}
                    />
                  ))}
                </TBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </Tabs>
    </div>
  );
}
