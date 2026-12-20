// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import {
  useArenaAiEngine,
  useArenaAiHypotheses,
  useRunArenaAiEngine,
  type ArenaAiContributionOut,
  type ArenaAiEngineOut,
  type ArenaAiGroupStatsOut,
  type ArenaAiHypothesisOut,
  type ArenaAiProposedGenomeOut,
  type ArenaAiReviewOut,
  type ArenaHypothesisStatus,
} from "@/api/arena-engine";
import { ApiError, apiErrorMessage } from "@/api/client";
import { ArenaEmpty, ArenaLoading, ArenaPage } from "@/components/arena/arena-page";
import { VerdictBadge } from "@/components/arena/badges";
import { EmptyState, ErrorState, KpiTile } from "@/components/format";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtRunDate, fmtScore } from "@/lib/arena";
import { fmtDate, fmtPct, fmtUsd } from "@/lib/utils";

export const HYPOTHESES_PAGE_SIZE = 20;

const HYPOTHESIS_STATUS_LABEL: Record<string, string> = {
  open: "en attente",
  confirmed: "confirmée",
  refuted: "réfutée",
  rejected: "refusée avant l'arène",
  withdrawn: "remplacée",
};

const HYPOTHESIS_STATUS_VARIANT: Record<string, BadgeProps["variant"]> = {
  open: "warning",
  confirmed: "positive",
  refuted: "negative",
  rejected: "secondary",
  withdrawn: "outline",
};

const STATUS_OPTIONS: { value: ArenaHypothesisStatus; label: string }[] = [
  { value: "open", label: "En attente" },
  { value: "confirmed", label: "Confirmées" },
  { value: "refuted", label: "Réfutées" },
  { value: "rejected", label: "Refusées avant l'arène" },
  { value: "withdrawn", label: "Remplacées" },
];

const ANOMALY_LABEL: Record<string, string> = {
  family_dominance: "Famille dominante",
  lineage_exhaustion: "Lignée qui s'épuise",
  witness_drift: "Dérive des témoins",
  model_no_contribution: "Modèle sans apport",
  other: "Autre",
};

/** Origines comparees pour l'apport de l'IA, dans l'ordre d'affichage. */
const CONTRIBUTION_ROWS = [
  { key: "ai_engine", label: "AI-Engine" },
  { key: "mutation", label: "Mutation déterministe" },
  { key: "crossover", label: "Croisement" },
  { key: "seed", label: "Graines aléatoires" },
] as const;

export function HypothesisStatusBadge({ status }: { status: string }) {
  return (
    <Badge variant={HYPOTHESIS_STATUS_VARIANT[status] ?? "outline"}>
      {HYPOTHESIS_STATUS_LABEL[status] ?? status}
    </Badge>
  );
}

/** Message clair pour une relance refusee (409 deja en cours, run nocturne, rien a lire). */
function runErrorMessage(err: unknown): string {
  const detail = apiErrorMessage(err);
  if (err instanceof ApiError && err.status === 409) {
    if (/nocturne/i.test(detail)) {
      return "Un run nocturne de l'arène est en cours : l'AI-Engine passera juste après.";
    }
    if (/aucune generation|aucune génération/i.test(detail)) {
      return "Aucune génération terminée à analyser pour l'instant.";
    }
    if (/tourne deja|tourne déjà/i.test(detail)) {
      return "L'AI-Engine tourne déjà : patientez.";
    }
    return `Relance refusée : ${detail}`;
  }
  return `Relance impossible : ${detail}`;
}

function RunButton({ running }: { running: boolean }) {
  const run = useRunArenaAiEngine();
  return (
    <div className="flex flex-col items-end gap-1">
      <Button size="sm" onClick={() => run.mutate()} disabled={run.isPending || running}>
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        {running ? "AI-Engine en cours..." : "Relancer l'AI-Engine"}
      </Button>
      {run.isSuccess && (
        <p role="status" className="text-xs text-positive">
          Analyse de la génération {run.data.generation_id} lancée en arrière-plan.
        </p>
      )}
      {run.isError && (
        <p role="alert" className="max-w-sm text-right text-xs text-negative">
          {runErrorMessage(run.error)}
        </p>
      )}
    </div>
  );
}

function DegradedBanner({ data }: { data: ArenaAiEngineOut }) {
  if (data.llm.available) return null;
  return (
    <div
      role="note"
      aria-label="Mode dégradé"
      className="rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-sm"
    >
      <p className="font-medium text-warning">Clé LLM absente : mode dégradé</p>
      <p className="text-muted-foreground">
        L'explication est un résumé généré par gabarit et aucune hypothèse n'est proposée : la
        mutation déterministe fournit seule les descendants. La clé se saisit dans la page{" "}
        <Link to="/configuration" className="text-primary underline">
          Configuration
        </Link>
        .
      </p>
    </div>
  );
}

function Kpis({ data }: { data: ArenaAiEngineOut }) {
  const c = data.status_counts;
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
      <KpiTile
        label="Coût LLM du jour"
        value={fmtUsd(data.cost.today_usd, 3)}
        sub={`${data.cost.calls_today} appel${data.cost.calls_today > 1 ? "s" : ""}`}
      />
      <KpiTile
        label="Coût LLM cumulé"
        value={fmtUsd(data.cost.total_usd, 3)}
        sub={`${data.cost.calls} appel${data.cost.calls > 1 ? "s" : ""}, budget ${fmtUsd(data.llm.budget_daily_usd, 0)} par jour`}
      />
      <KpiTile label="En attente" value={<span className="text-warning">{c.open ?? 0}</span>} />
      <KpiTile
        label="Confirmées"
        value={<span className="text-positive">{c.confirmed ?? 0}</span>}
      />
      <KpiTile label="Réfutées" value={<span className="text-negative">{c.refuted ?? 0}</span>} />
      <KpiTile
        label="Génomes en file"
        value={data.queue_pending}
        sub={`au plus ${data.max_hypotheses} hypothèses par passage`}
      />
    </div>
  );
}

function ReviewCard({ review }: { review: ArenaAiReviewOut | null }) {
  if (!review) {
    return (
      <ArenaEmpty title="Pas encore d'explication">
        L'AI-Engine passe après chaque génération terminée. Lancez une génération depuis la vue
        d'ensemble, ou relancez l'AI-Engine si une génération existe déjà.
      </ArenaEmpty>
    );
  }
  const isLlm = review.source === "llm";
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
        <CardTitle className="flex items-center gap-2">
          Dernière explication
          <Badge variant={isLlm ? "default" : "secondary"}>
            {isLlm ? `LLM${review.model ? ` (${review.model})` : ""}` : "résumé par gabarit"}
          </Badge>
        </CardTitle>
        {review.generation_id !== null && (
          <Link
            to={`/arena/generations/${review.generation_id}`}
            className="text-sm text-primary underline"
          >
            Génération {review.generation_id}
            {review.run_date ? ` du ${fmtRunDate(review.run_date)}` : ""}
          </Link>
        )}
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-xs text-muted-foreground">
          Le {fmtDate(review.ts)}
          {review.cost_usd !== null ? `, coût ${fmtUsd(review.cost_usd, 4)}` : ""}
          {review.degraded_reason ? `. Sans LLM : ${review.degraded_reason}` : ""}
        </p>
        <p className="whitespace-pre-line text-sm leading-relaxed">{review.explanation}</p>
      </CardContent>
    </Card>
  );
}

function AnomaliesCard({ review }: { review: ArenaAiReviewOut | null }) {
  const list = review?.anomalies ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Anomalies</CardTitle>
      </CardHeader>
      <CardContent>
        {list.length === 0 ? (
          <EmptyState>Aucune anomalie signalée sur la dernière génération analysée.</EmptyState>
        ) : (
          <ul className="space-y-2" aria-label="Anomalies">
            {list.map((a, i) => (
              <li key={i} className="flex flex-col gap-1 text-sm sm:flex-row sm:items-start">
                <Badge variant="warning" className="shrink-0">
                  {ANOMALY_LABEL[a.kind] ?? a.kind}
                </Badge>
                <span>
                  {a.subject && <span className="font-medium">{a.subject} : </span>}
                  {a.text}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function rate(v: number | null | undefined): string {
  return v === null || v === undefined ? "-" : fmtPct(v, 1);
}

function ContributionRow({ label, stats }: { label: string; stats?: ArenaAiGroupStatsOut }) {
  return (
    <TR>
      <TD className="font-medium">{label}</TD>
      <TD className="text-right tabular-nums">{stats?.n ?? 0}</TD>
      <TD className="text-right tabular-nums">{stats?.fine ?? 0}</TD>
      <TD className="text-right tabular-nums">{rate(stats?.promote_rate)}</TD>
      <TD className="text-right tabular-nums">{rate(stats?.mutate_rate)}</TD>
      <TD className="text-right tabular-nums">{rate(stats?.fine_survival_rate)}</TD>
      <TD className="text-right tabular-nums">{fmtScore(stats?.mean_score)}</TD>
    </TR>
  );
}

function ContributionCard({ contribution }: { contribution: ArenaAiContributionOut }) {
  const gens = contribution.generations.slice(-10).reverse();
  const hasData = Object.keys(contribution.totals).length > 0;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Apport mesuré de l'IA</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-xs text-muted-foreground">
          Génomes nés dans chaque génération, par origine. Les propositions de l'AI-Engine passent
          toujours en passe fine : la survie en passe fine les compare à armes égales avec la
          mutation déterministe.
        </p>
        {!hasData ? (
          <EmptyState>Aucune génération terminée à mesurer.</EmptyState>
        ) : (
          <Table aria-label="Apport cumulé par origine">
            <THead>
              <TR>
                <TH>Origine</TH>
                <TH className="text-right">Génomes</TH>
                <TH className="text-right">Passe fine</TH>
                <TH className="text-right">Promus</TH>
                <TH className="text-right">En mutation</TH>
                <TH className="text-right">Survie en passe fine</TH>
                <TH className="text-right">Score moyen</TH>
              </TR>
            </THead>
            <TBody>
              {CONTRIBUTION_ROWS.map((r) => (
                <ContributionRow key={r.key} label={r.label} stats={contribution.totals[r.key]} />
              ))}
            </TBody>
          </Table>
        )}
        {gens.length > 0 && (
          <Table aria-label="Apport par génération">
            <THead>
              <TR>
                <TH>Génération</TH>
                <TH className="text-right">AI-Engine : survie en passe fine</TH>
                <TH className="text-right">AI-Engine : score moyen</TH>
                <TH className="text-right">Mutation : survie en passe fine</TH>
                <TH className="text-right">Mutation : score moyen</TH>
              </TR>
            </THead>
            <TBody>
              {gens.map((g) => {
                const ai = g.groups.ai_engine;
                const mut = g.groups.mutation;
                return (
                  <TR key={g.generation_id}>
                    <TD>
                      <Link
                        to={`/arena/generations/${g.generation_id}`}
                        className="text-primary underline"
                      >
                        {g.generation_id}
                      </Link>{" "}
                      <span className="text-xs text-muted-foreground">
                        {fmtRunDate(g.run_date)}
                      </span>
                    </TD>
                    <TD className="text-right tabular-nums">
                      {ai ? `${rate(ai.fine_survival_rate)} (${ai.fine})` : "-"}
                    </TD>
                    <TD className="text-right tabular-nums">{fmtScore(ai?.mean_score)}</TD>
                    <TD className="text-right tabular-nums">
                      {mut ? `${rate(mut.fine_survival_rate)} (${mut.fine})` : "-"}
                    </TD>
                    <TD className="text-right tabular-nums">{fmtScore(mut?.mean_score)}</TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

const GENOME_STATE_LABEL: Record<string, string> = {
  queued: "en file",
  in_arena: "dans l'arène",
  rejected: "refusé",
};

function LinkedGenome({ g }: { g: ArenaAiProposedGenomeOut }) {
  if (g.genome_id !== null) {
    return (
      <li className="flex flex-wrap items-center gap-1">
        <Link
          to={`/arena/agents/${g.genome_id}`}
          className="font-medium text-primary underline"
          title={g.summary_fr}
        >
          Agent #{g.genome_id}
        </Link>
        <VerdictBadge verdict={g.verdict} />
        {g.score !== null && (
          <span className="text-muted-foreground tabular-nums">score {fmtScore(g.score)}</span>
        )}
      </li>
    );
  }
  const title = g.state === "rejected" ? g.reasons.join("\n") : g.summary_fr;
  return (
    <li className="flex flex-wrap items-center gap-1" title={title}>
      <Badge variant={g.state === "rejected" ? "negative" : "outline"}>
        {GENOME_STATE_LABEL[g.state] ?? g.state}
      </Badge>
      <span className="max-w-xs truncate text-muted-foreground">
        {g.state === "rejected" ? (g.reasons[0] ?? "") : g.summary_fr}
      </span>
    </li>
  );
}

function HypothesisRow({ h }: { h: ArenaAiHypothesisOut }) {
  return (
    <TR>
      <TD className="max-w-md align-top">
        <p className="font-medium">{h.statement}</p>
        {h.rationale && (
          <p className="mt-1 whitespace-pre-line text-xs text-muted-foreground">{h.rationale}</p>
        )}
        <p className="mt-1 text-xs text-muted-foreground">
          #{h.id}, le {fmtDate(h.created_at)}
          {h.generation_id !== null ? `, d'après la génération ${h.generation_id}` : ""}
        </p>
      </TD>
      <TD className="align-top">
        <HypothesisStatusBadge status={h.status} />
      </TD>
      <TD className="align-top text-xs">
        {h.genomes.length === 0 ? (
          <span className="text-muted-foreground">-</span>
        ) : (
          <ul className="space-y-1">
            {h.genomes.map((g) => (
              <LinkedGenome key={`${h.id}-${g.index}`} g={g} />
            ))}
          </ul>
        )}
        {h.descendants > 0 && (
          <p className="mt-1 text-muted-foreground">{h.descendants} descendant(s)</p>
        )}
      </TD>
      <TD className="max-w-sm align-top text-xs">
        {h.lesson ?? <span className="text-muted-foreground">-</span>}
      </TD>
    </TR>
  );
}

function HypothesesCard() {
  const [status, setStatus] = useState<ArenaHypothesisStatus | undefined>(undefined);
  const [page, setPage] = useState(1);
  const q = useArenaAiHypotheses({
    status,
    limit: HYPOTHESES_PAGE_SIZE,
    offset: (page - 1) * HYPOTHESES_PAGE_SIZE,
  });
  const data = q.data;
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / HYPOTHESES_PAGE_SIZE));
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
        <CardTitle>Hypothèses</CardTitle>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          Statut
          <Select
            aria-label="Statut des hypothèses"
            value={status ?? ""}
            onChange={(e) => {
              setStatus((e.target.value || undefined) as ArenaHypothesisStatus | undefined);
              setPage(1);
            }}
          >
            <option value="">Tous</option>
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </label>
      </CardHeader>
      <CardContent>
        {q.isPending && <ArenaLoading>Chargement des hypothèses...</ArenaLoading>}
        {q.isError && <ErrorState error={q.error} />}
        {data && data.items.length === 0 && (
          <EmptyState>
            {status
              ? "Aucune hypothèse avec ce statut."
              : "Aucune hypothèse pour l'instant : elles apparaissent après un passage de l'AI-Engine avec une clé LLM."}
          </EmptyState>
        )}
        {data && data.items.length > 0 && (
          <Table aria-label="Hypothèses de l'AI-Engine">
            <THead>
              <TR>
                <TH>Énoncé</TH>
                <TH>Statut</TH>
                <TH>Génomes liés</TH>
                <TH>Leçon</TH>
              </TR>
            </THead>
            <TBody>
              {data.items.map((h) => (
                <HypothesisRow key={h.id} h={h} />
              ))}
            </TBody>
          </Table>
        )}
        {pages > 1 && (
          <nav aria-label="Pagination" className="mt-3 flex items-center justify-end gap-2 text-sm">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
            >
              Précédent
            </Button>
            <span className="tabular-nums text-muted-foreground">
              Page {page} sur {pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= pages}
              onClick={() => setPage(page + 1)}
            >
              Suivant
            </Button>
          </nav>
        )}
      </CardContent>
    </Card>
  );
}

function LessonsCard({ data }: { data: ArenaAiEngineOut }) {
  if (data.lessons.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Leçons retenues</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="space-y-2 text-sm" aria-label="Leçons retenues">
          {data.lessons.map((l) => (
            <li key={l.hypothesis_id} className="flex flex-col gap-1 sm:flex-row sm:items-start">
              <HypothesisStatusBadge status={l.status} />
              <span>
                <span className="font-medium">{l.statement}</span>
                <span className="block text-muted-foreground">{l.lesson}</span>
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export function ArenaAiEnginePage() {
  const q = useArenaAiEngine();
  const data = q.data;
  return (
    <ArenaPage
      pageId="arena-ai-engine"
      title="AI-Engine"
      description="Le LLM qui surveille l'arène : il explique le classement, signale les anomalies et propose des génomes testés par le juge, qui seul décide. Il ne passe jamais d'ordre et n'écrit jamais de code."
      actions={<RunButton running={data?.running ?? false} />}
    >
      {q.isPending && <ArenaLoading>Chargement de l'AI-Engine...</ArenaLoading>}
      {q.isError && <ErrorState error={q.error} />}
      {data && (
        <>
          <DegradedBanner data={data} />
          <Kpis data={data} />
          <ReviewCard review={data.last_review} />
          <AnomaliesCard review={data.last_review} />
          <HypothesesCard />
          <LessonsCard data={data} />
          <ContributionCard contribution={data.contribution} />
        </>
      )}
    </ArenaPage>
  );
}
