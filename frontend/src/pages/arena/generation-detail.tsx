// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link, useParams } from "react-router-dom";
import { useArenaGeneration, type ArenaGenerationDetailOut } from "@/api/arena";
import { ApiError } from "@/api/client";
import { ArenaEmpty, ArenaLoading, ArenaPage } from "@/components/arena/arena-page";
import { GenerationStatusBadge, VerdictBadge, VerdictBar } from "@/components/arena/badges";
import { WindowsTimeline } from "@/components/arena/windows-timeline";
import { ErrorState, KpiTile, PctValue } from "@/components/format";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import {
  BASIS_LABEL,
  COMPOSITION_LABEL,
  DURATION_LABEL,
  fmtDuration,
  fmtRunRound,
  fmtScore,
  verdictCounts,
} from "@/lib/arena";
import { fmtDate, fmtPct } from "@/lib/utils";

const COMPOSITION_ORDER = ["survivor", "mutation", "crossover", "seed", "ai_engine", "witness"];

function Kpis({ gen }: { gen: ArenaGenerationDetailOut }) {
  const counts = verdictCounts(gen);
  return (
    <section
      aria-label="Chiffres de la génération"
      className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-8"
    >
      <KpiTile label="Population" value={gen.population} sub="hors témoins" />
      <KpiTile label="Passe fine" value={gen.fine_pass_size} sub="agents jugés" />
      <KpiTile label="Promus" value={<span className="text-positive">{counts.promote}</span>} />
      <KpiTile label="En mutation" value={<span className="text-warning">{counts.mutate}</span>} />
      <KpiTile
        label="Tués"
        value={<span className="text-negative">{counts.kill}</span>}
        sub={`dont ${gen.fast_only} à la passe rapide`}
      />
      <KpiTile label="Vers l'étage 2" value={gen.promoted_to_stage2} />
      <KpiTile label="PBO" value={fmtPct(gen.pbo, 0)} sub="probabilité de surapprentissage" />
      <KpiTile
        label="Durée"
        value={fmtDuration(gen.durations_s.total)}
        sub={gen.memory_mb !== null ? `${Math.round(gen.memory_mb)} Mo au pic` : undefined}
      />
    </section>
  );
}

function Composition({ gen }: { gen: ArenaGenerationDetailOut }) {
  const keys = [
    ...COMPOSITION_ORDER.filter((k) => k in gen.composition),
    ...Object.keys(gen.composition).filter((k) => !COMPOSITION_ORDER.includes(k)),
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Composition</CardTitle>
        {gen.basis && (
          <p className="text-xs text-muted-foreground">
            Base : {BASIS_LABEL[gen.basis] ?? gen.basis}
          </p>
        )}
      </CardHeader>
      <CardContent>
        {keys.length === 0 ? (
          <p className="text-sm text-muted-foreground">Composition non renseignée.</p>
        ) : (
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
            {keys.map((k) => (
              <div key={k} className="contents">
                <dt className="text-muted-foreground">{COMPOSITION_LABEL[k] ?? k}</dt>
                <dd className="text-right tabular-nums">{gen.composition[k]}</dd>
              </div>
            ))}
          </dl>
        )}
      </CardContent>
    </Card>
  );
}

function TopReasons({ gen }: { gen: ArenaGenerationDetailOut }) {
  const max = Math.max(1, ...gen.top_reasons.map((r) => r.count));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Motifs d'élimination les plus fréquents</CardTitle>
      </CardHeader>
      <CardContent>
        {gen.top_reasons.length === 0 ? (
          <p className="text-sm text-muted-foreground">Aucun motif enregistré.</p>
        ) : (
          <ul aria-label="Motifs d'élimination" className="space-y-1.5 text-sm">
            {gen.top_reasons.map((r) => (
              <li key={r.code} className="space-y-0.5">
                <div className="flex justify-between gap-2">
                  <span>{r.label}</span>
                  <span className="tabular-nums text-muted-foreground">{r.count}</span>
                </div>
                <div className="h-1.5 rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-negative/60"
                    style={{ width: `${(r.count / max) * 100}%` }}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function Witnesses({ gen }: { gen: ArenaGenerationDetailOut }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Témoins</CardTitle>
      </CardHeader>
      <CardContent>
        <Table aria-label="Témoins de la génération">
          <THead>
            <TR>
              <TH>Témoin</TH>
              <TH className="text-right">Test</TH>
              <TH className="text-right">Coffre-fort</TH>
            </TR>
          </THead>
          <TBody>
            {gen.witnesses.map((w) => (
              <TR key={w.key}>
                <TD>{w.label}</TD>
                <TD className="text-right">
                  <PctValue value={w.return_net} />
                </TD>
                <TD className="text-right">
                  <PctValue value={w.vault_return} />
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function Best({ gen }: { gen: ArenaGenerationDetailOut }) {
  const b = gen.best;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Meilleur agent</CardTitle>
      </CardHeader>
      <CardContent>
        {!b ? (
          <p className="text-sm text-muted-foreground">Aucun agent jugé dans cette génération.</p>
        ) : (
          <div className="space-y-2 text-sm">
            <div className="flex items-center gap-2">
              <Link
                to={`/arena/agents/${b.genome_id}`}
                className="font-medium text-primary underline"
              >
                Agent {b.genome_id}
              </Link>
              <VerdictBadge verdict={b.verdict} />
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
              <dt className="text-muted-foreground">Score</dt>
              <dd className="text-right tabular-nums">{fmtScore(b.score)}</dd>
              <dt className="text-muted-foreground">Rendement net</dt>
              <dd className="text-right">
                <PctValue value={b.net_return} />
              </dd>
              <dt className="text-muted-foreground">Drawdown max</dt>
              <dd className="text-right">
                <PctValue value={b.max_drawdown} />
              </dd>
              <dt className="text-muted-foreground">Trades</dt>
              <dd className="text-right tabular-nums">{b.n_trades}</dd>
            </dl>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Durations({ gen }: { gen: ArenaGenerationDetailOut }) {
  const entries = Object.entries(gen.durations_s);
  if (entries.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Durées</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
          {entries.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className={k === "total" ? "font-medium" : "text-muted-foreground"}>
                {DURATION_LABEL[k] ?? k}
              </dt>
              <dd className="text-right tabular-nums">{fmtDuration(v)}</dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}

function Detail({ gen }: { gen: ArenaGenerationDetailOut }) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
        <GenerationStatusBadge status={gen.status} />
        <span>Run du {fmtRunRound(gen.run_date, gen.round_no)}</span>
        <span>
          {gen.finished_at
            ? `terminé le ${fmtDate(gen.finished_at)}`
            : `démarré le ${fmtDate(gen.started_at)}`}
        </span>
        <span>graine {gen.seed}</span>
        <span>paramètres v{gen.params_version}</span>
        {gen.previous_generation_id !== null && (
          <Link
            to={`/arena/generations/${gen.previous_generation_id}`}
            className="text-primary underline"
          >
            Génération précédente ({gen.previous_generation_id})
          </Link>
        )}
        <Link to={`/arena/classement?generation=${gen.id}`} className="text-primary underline">
          Classement de cette génération
        </Link>
      </div>
      {gen.error && <p className="text-sm text-negative">Erreur du run : {gen.error}</p>}
      <Kpis gen={gen} />
      <div className="max-w-md">
        <VerdictBar gen={gen} />
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Composition gen={gen} />
        <TopReasons gen={gen} />
        <Witnesses gen={gen} />
        <Best gen={gen} />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Fenêtres</CardTitle>
          {gen.windows && gen.windows.pairs.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {gen.windows.pairs.length} paires : {gen.windows.pairs.join(", ")}
            </p>
          )}
        </CardHeader>
        <CardContent>
          {gen.windows ? (
            <WindowsTimeline windows={gen.windows} />
          ) : (
            <p className="text-sm text-muted-foreground">Fenêtres non renseignées.</p>
          )}
        </CardContent>
      </Card>
      <Durations gen={gen} />
    </>
  );
}

export function ArenaGenerationDetailPage() {
  const { id } = useParams();
  const num = Number(id);
  const valid = Number.isInteger(num) && num > 0;
  const gen = useArenaGeneration(valid ? num : null);
  const notFound = !valid || (gen.error instanceof ApiError && gen.error.status === 404);
  return (
    <ArenaPage
      pageId="arena-generations"
      title={`Génération ${id ?? ""}`.trim()}
      description="Le détail d'un run : composition de la population, motifs d'élimination, témoins, meilleur agent, probabilité de surapprentissage et fenêtres de sélection, de test et du coffre-fort."
    >
      <Link to="/arena/generations" className="text-sm text-primary underline">
        Toutes les générations
      </Link>
      {notFound ? (
        <ArenaEmpty title="Génération introuvable">
          Aucune génération ne porte ce numéro.
        </ArenaEmpty>
      ) : (
        <>
          {gen.isPending && <ArenaLoading>Chargement de la génération...</ArenaLoading>}
          {gen.isError && <ErrorState error={gen.error} />}
          {gen.data && <Detail gen={gen.data} />}
        </>
      )}
    </ArenaPage>
  );
}
