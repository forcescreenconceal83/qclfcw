// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link } from "react-router-dom";
import { Play } from "lucide-react";
import {
  useArenaGeneration,
  useArenaOverview,
  useArenaPaper,
  useRunArenaGeneration,
  type ArenaOverviewOut,
} from "@/api/arena";
import { ApiError, apiErrorMessage } from "@/api/client";
import {
  ArenaEmpty,
  ArenaLoading,
  ArenaPage,
  NO_GENERATION_HINT,
} from "@/components/arena/arena-page";
import { GenerationStatusBadge } from "@/components/arena/badges";
import {
  EligibilityProgress,
  ReadyForLiveBadge,
  ReadyForLiveNotice,
} from "@/components/arena/paper";
import { LiveStage } from "@/components/arena/live";
import { StagePipeline } from "@/components/arena/stage-pipeline";
import { ErrorState, KpiTile, PctValue } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  fmtDuration,
  fmtRunRound,
  fmtScore,
  fmtUtcDate,
  runButtonLabel,
  verdictCounts,
} from "@/lib/arena";
import { fmtDate } from "@/lib/utils";

const WITNESS_LABEL: Record<string, string> = {
  cash: "Ne rien faire",
  btc_hold: "Acheter et garder du BTC",
};

/** Message clair pour un lancement refuse (409 deja fait ou en cours, 503 sans numpy). */
function runErrorMessage(err: unknown): string {
  const detail = apiErrorMessage(err);
  if (err instanceof ApiError && err.status === 409) {
    if (/en cours/i.test(detail)) return "Un run de l'arène est déjà en cours : patientez.";
    if (/deja fait|déjà fait/i.test(detail)) {
      return "Tous les tours du jour sont faits : augmentez « Tours par jour » dans Réglages, ou attendez demain.";
    }
    return `Lancement refusé : ${detail}`;
  }
  if (err instanceof ApiError && err.status === 503) {
    return "Le backend n'a pas numpy : reconstruire l'image du backend avant de lancer une génération.";
  }
  return `Lancement impossible : ${detail}`;
}

function RunButton({ overview }: { overview: ArenaOverviewOut | undefined }) {
  const run = useRunArenaGeneration();
  const done = overview?.rounds_today ?? 0;
  const perDay = overview?.rounds_per_day ?? 1;
  const full = overview !== undefined && done >= perDay;
  return (
    <div className="flex flex-col items-end gap-1">
      <Button size="sm" onClick={() => run.mutate()} disabled={run.isPending || full}>
        <Play className="h-4 w-4" aria-hidden="true" />
        {run.isPending ? "Lancement..." : runButtonLabel(done, perDay)}
      </Button>
      {full && !run.isSuccess && (
        <p className="max-w-sm text-right text-xs text-muted-foreground">
          Plus de tours : augmentez « Tours par jour » dans Réglages.
        </p>
      )}
      {run.isSuccess && (
        <p role="status" className="text-xs text-positive">
          {fmtRunRound(run.data.run_date, run.data.round_no)} : génération lancée en arrière-plan,
          elle apparaîtra ici une fois terminée.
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

function LastGeneration({ gen }: { gen: ArenaOverviewOut["last_generation"] }) {
  const detail = useArenaGeneration(gen?.id);
  if (!gen || gen.id === null || gen.id === undefined) {
    return <ArenaEmpty title="Pas encore de génération">{NO_GENERATION_HINT}</ArenaEmpty>;
  }
  const d = detail.data;
  const counts = d ? verdictCounts(d) : null;
  const total = d?.durations_s.total;
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
        <CardTitle className="flex items-center gap-2">
          Génération {gen.id}
          {gen.status && <GenerationStatusBadge status={gen.status} />}
        </CardTitle>
        <Link to={`/arena/generations/${gen.id}`} className="text-sm text-primary underline">
          Voir le détail
        </Link>
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-xs text-muted-foreground">
          {gen.finished_at
            ? `Terminée le ${fmtDate(gen.finished_at)}`
            : `Démarrée le ${fmtDate(gen.started_at)}`}
        </p>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
          <KpiTile label="Population" value={gen.population ?? "-"} sub="hors témoins" />
          <KpiTile
            label="Promus"
            value={<span className="text-positive">{counts?.promote ?? "-"}</span>}
          />
          <KpiTile
            label="En mutation"
            value={<span className="text-warning">{counts?.mutate ?? "-"}</span>}
          />
          <KpiTile
            label="Tués"
            value={<span className="text-negative">{counts?.kill ?? "-"}</span>}
            sub={d ? `dont ${d.fast_only} à la passe rapide` : undefined}
          />
          <KpiTile label="Durée" value={fmtDuration(total)} />
          <KpiTile label="Meilleur score" value={fmtScore(d?.best_score)} />
        </div>
        {d?.error && <p className="text-sm text-negative">Erreur du run : {d.error}</p>}
        {detail.isError && <ErrorState error={detail.error} />}
      </CardContent>
    </Card>
  );
}

const PAPER_SHORT_LIST = 6;

/** Etage 2 : effectif, prochaine decision et progression des agents vers l'eligibilite. */
function PaperStage() {
  const paper = useArenaPaper();
  const data = paper.data;
  return (
    <section aria-label="Étage 2 : Fake Engine de l'arène" className="space-y-2">
      <h3 className="text-sm font-semibold">Étage 2 : Fake Engine de l'arène</h3>
      {paper.isError && <ErrorState error={paper.error} />}
      {data && (
        <Card>
          <CardHeader className="space-y-1">
            <CardTitle className="flex flex-wrap items-center gap-2">
              {data.count} {data.count > 1 ? "agents en papier" : "agent en papier"}
              {data.ready > 0 && (
                <Badge variant="warning">
                  {data.ready} prêt{data.ready > 1 ? "s" : ""} pour le réel
                </Badge>
              )}
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              Vers l'étage 3 : au moins {data.params.min_days} jours,{" "}
              {data.params.min_trades_relative
                ? `des trades au rythme de l'agent dans son historique (entre ${data.params.min_trades_floor ?? 10} et ${data.params.min_trades})`
                : `${data.params.min_trades} trades`}
              , au moins {Math.round(data.params.degradation_min * 100)} % de la performance
              backtest gardée, critères du juge tenus. Décision chaque {data.params.promotion_day}{" "}
              (prochaine : {fmtUtcDate(data.next_review_at)}) ; rétrogradation immédiate au-delà de{" "}
              {Math.round(data.params.max_drawdown * 100)} % de drawdown.
            </p>
          </CardHeader>
          <CardContent className="space-y-3">
            {data.ready > 0 && <ReadyForLiveNotice locked={data.stage3_locked} />}
            {data.agents.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Aucun agent à l'étage 2 pour l'instant : le run nocturne y promeut les meilleurs
                agents, qui tradent ensuite en papier minute par minute.
              </p>
            ) : (
              <ul aria-label="Agents de l'étage 2" className="divide-y divide-border">
                {data.agents.slice(0, PAPER_SHORT_LIST).map((a) => (
                  <li key={a.genome_id} className="space-y-2 py-2 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Link
                        to={`/arena/agents/${a.genome_id}`}
                        className="text-sm font-medium text-primary underline"
                      >
                        Agent {a.genome_id}
                        {a.label ? ` : ${a.label}` : ""}
                      </Link>
                      <span className="flex flex-wrap items-center gap-2 text-xs">
                        {a.ready_for_live ? (
                          <ReadyForLiveBadge locked={data.stage3_locked} />
                        ) : a.eligible ? (
                          <Badge variant="positive">éligible à la prochaine décision</Badge>
                        ) : null}
                        <span className="text-muted-foreground">rendement</span>
                        <PctValue value={a.net_return} />
                        <span className="text-muted-foreground">drawdown</span>
                        <PctValue value={a.max_drawdown} />
                      </span>
                    </div>
                    <EligibilityProgress
                      agent={a}
                      minDays={data.params.min_days}
                      minTrades={data.params.min_trades}
                    />
                  </li>
                ))}
              </ul>
            )}
            {data.agents.length > PAPER_SHORT_LIST && (
              <p className="text-xs text-muted-foreground">
                et {data.agents.length - PAPER_SHORT_LIST} autres agents (voir le classement filtré
                sur l'étage 2).
              </p>
            )}
          </CardContent>
        </Card>
      )}
    </section>
  );
}

function Witnesses({ witnesses }: { witnesses: ArenaOverviewOut["witnesses"] }) {
  const list = witnesses ?? [];
  if (list.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Les témoins "ne rien faire" et "acheter et garder du BTC" sont mesurés à chaque génération.
        Un agent qui fait moins bien qu'eux est éliminé.
      </p>
    );
  }
  return (
    <ul aria-label="Témoins" className="space-y-1 text-sm">
      {list.map((w, i) => {
        const key = w.key ?? String(i);
        const label = w.label ?? WITNESS_LABEL[key] ?? key;
        return (
          <li key={key} className="flex items-center justify-between gap-2">
            <span>{label}</span>
            {w.return_net === null || w.return_net === undefined ? (
              <span className="text-muted-foreground">pas encore mesuré</span>
            ) : (
              <PctValue value={w.return_net} />
            )}
          </li>
        );
      })}
    </ul>
  );
}

function DataStatus({ data }: { data: ArenaOverviewOut["data"] }) {
  if (!data || !data.pairs) {
    return (
      <p className="text-sm text-muted-foreground">
        Aucune bougie minute disponible pour l'instant.
        {data?.status ? ` État : ${data.status}.` : ""}{" "}
        <Link to="/arena/donnees" className="text-primary underline">
          Voir la page Données
        </Link>
      </p>
    );
  }
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
      <dt className="text-muted-foreground">Paires</dt>
      <dd className="tabular-nums">{data.pairs}</dd>
      <dt className="text-muted-foreground">Depuis</dt>
      <dd>{fmtDate(data.first_ts)}</dd>
      <dt className="text-muted-foreground">Dernière bougie</dt>
      <dd>{fmtDate(data.last_ts)}</dd>
      {data.status && (
        <>
          <dt className="text-muted-foreground">État</dt>
          <dd>{data.status}</dd>
        </>
      )}
    </dl>
  );
}

export function ArenaOverviewPage() {
  const overview = useArenaOverview();
  const data = overview.data;
  return (
    <ArenaPage
      pageId="arena"
      title="Vue d'ensemble"
      description="Les trois étages de l'arène et leurs effectifs, la dernière génération, les témoins et l'état des données. On monte lentement d'un étage à l'autre, on redescend instantanément."
      actions={<RunButton overview={data} />}
    >
      {overview.isPending && <ArenaLoading>Chargement de l'arène...</ArenaLoading>}
      {overview.isError && <ErrorState error={overview.error} />}
      {data && (
        <>
          <StagePipeline stages={data.stages} liveLocked={data.live_locked ?? true} />
          <PaperStage />
          <LiveStage />
          <section aria-label="Dernière génération" className="space-y-2">
            <h3 className="text-sm font-semibold">Dernière génération</h3>
            <LastGeneration gen={data.last_generation} />
          </section>
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Témoins</CardTitle>
                <p className="text-xs text-muted-foreground">
                  Rendement net sur les fenêtres de test de la dernière génération terminée.
                </p>
              </CardHeader>
              <CardContent>
                <Witnesses witnesses={data.witnesses} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Données</CardTitle>
              </CardHeader>
              <CardContent>
                <DataStatus data={data.data} />
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </ArenaPage>
  );
}
