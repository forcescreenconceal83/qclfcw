// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { AlertTriangle } from "lucide-react";
import { Link } from "react-router-dom";
import {
  useArenaCoverage,
  useArenaModels,
  type ArenaCoverageOut,
  type ArenaModelOut,
  type ArenaPairCoverageOut,
} from "@/api/arena";
import { ArenaEmpty, ArenaLoading, ArenaPage } from "@/components/arena/arena-page";
import { ErrorState, KpiTile } from "@/components/format";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import {
  MODEL_KIND_LABEL,
  MODELS_MISSING_HINT,
  fmtUtcDate,
  modelName,
  seriesLabel,
} from "@/lib/arena";
import { fmtDate } from "@/lib/utils";

const STATUS_VARIANT: Record<string, BadgeProps["variant"]> = {
  "à jour": "positive",
  partiel: "warning",
  "en retard": "negative",
  vide: "secondary",
  indisponible: "negative",
};

function DataStatusBadge({ status }: { status: string }) {
  return <Badge variant={STATUS_VARIANT[status] ?? "outline"}>{status}</Badge>;
}

const fmtInt = new Intl.NumberFormat("fr-FR");

/** Retard lisible : secondes, minutes, heures ou jours. */
function fmtLag(seconds: number | null): string {
  if (seconds === null || Number.isNaN(seconds)) return "-";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const min = Math.floor(s / 60);
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  if (h < 48) return `${h} h ${String(min % 60).padStart(2, "0")}`;
  return `${Math.floor(h / 24)} j`;
}

/** Statut d'une paire, sur les memes regles que le statut global du backend. */
function pairStatus(p: ArenaPairCoverageOut): string {
  if (p.rows === 0 || p.lag_s === null) return "vide";
  return p.fresh ? "à jour" : "en retard";
}

function gapsTitle(p: ArenaPairCoverageOut): string | undefined {
  if (p.largest_gaps.length === 0) return undefined;
  const lines = p.largest_gaps.map(
    (g) => `${fmtDate(g.start)} au ${fmtDate(g.end)} : ${fmtInt.format(g.minutes)} min`,
  );
  return `Plus grands trous :\n${lines.join("\n")}`;
}

function Summary({ cov }: { cov: ArenaCoverageOut }) {
  const known = cov.pairs.filter((p) => p.rows > 0);
  const firsts = known.flatMap((p) => (p.first_ts ? [p.first_ts] : [])).sort();
  const lasts = known.flatMap((p) => (p.last_ts ? [p.last_ts] : [])).sort();
  const first = firsts[0];
  const last = lasts[lasts.length - 1];
  const missing = cov.pairs.reduce((acc, p) => acc + p.missing_minutes, 0);
  return (
    <section aria-label="Résumé des données" className="grid grid-cols-2 gap-2 md:grid-cols-4">
      <KpiTile
        label="Paires"
        value={`${known.length} / ${cov.expected_pairs}`}
        sub="avec des bougies minute"
      />
      <KpiTile
        label="Période couverte"
        value={first ? fmtDate(first) : "-"}
        sub={last ? `jusqu'au ${fmtDate(last)}` : undefined}
      />
      <KpiTile
        label="Minutes manquantes"
        value={fmtInt.format(missing)}
        sub="toutes paires confondues"
      />
      <KpiTile
        label="Statut global"
        value={<DataStatusBadge status={cov.status} />}
        sub={`vérifié le ${fmtDate(cov.generated_at)}`}
      />
    </section>
  );
}

function CoverageTable({ cov }: { cov: ArenaCoverageOut }) {
  const staleMin = Math.round(cov.stale_after_s / 60);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Couverture par paire</CardTitle>
        <p className="text-xs text-muted-foreground">
          Une paire est en retard quand sa dernière bougie date de plus de {staleMin} min. Survolez
          les trous pour voir les plus longs.
        </p>
      </CardHeader>
      <CardContent>
        <Table aria-label="Couverture par paire">
          <THead>
            <TR>
              <TH>Paire</TH>
              <TH>Première bougie</TH>
              <TH>Dernière bougie</TH>
              <TH className="text-right">Bougies</TH>
              <TH className="text-right">Minutes manquantes</TH>
              <TH className="text-right">Trous</TH>
              <TH className="text-right">Retard</TH>
              <TH>Statut</TH>
            </TR>
          </THead>
          <TBody>
            {cov.pairs.map((p) => {
              const ratio = p.expected_rows > 0 ? p.rows / p.expected_rows : null;
              return (
                <TR key={p.pair}>
                  <TD className="font-medium">{p.pair}</TD>
                  <TD>{fmtDate(p.first_ts)}</TD>
                  <TD>{fmtDate(p.last_ts)}</TD>
                  <TD className="text-right tabular-nums">
                    {fmtInt.format(p.rows)}
                    {ratio !== null && (
                      <span className="ml-1 text-xs text-muted-foreground">
                        ({(ratio * 100).toFixed(1)} %)
                      </span>
                    )}
                  </TD>
                  <TD className="text-right tabular-nums">{fmtInt.format(p.missing_minutes)}</TD>
                  <TD className="text-right tabular-nums" title={gapsTitle(p)}>
                    {fmtInt.format(p.n_gaps)}
                  </TD>
                  <TD className="text-right tabular-nums">{fmtLag(p.lag_s)}</TD>
                  <TD>
                    <DataStatusBadge status={pairStatus(p)} />
                  </TD>
                </TR>
              );
            })}
          </TBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function Unavailable() {
  return (
    <Card className="border-warning/50">
      <CardContent className="flex items-start gap-3 p-4">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
        <div className="space-y-1 text-sm">
          <p className="font-medium">Données minute indisponibles</p>
          <p className="text-muted-foreground">
            Le conteneur backend n'a pas encore numpy : il ne peut pas lire les bougies minute.
            Reconstruisez l'image du control plane pour l'ajouter, puis rechargez la page.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function CoverageContent({ cov }: { cov: ArenaCoverageOut }) {
  if (cov.status === "indisponible") return <Unavailable />;
  if (cov.status === "vide" || cov.pairs.every((p) => p.rows === 0)) {
    return (
      <ArenaEmpty title="Pas encore de bougies minute">
        Aucune paire n'a de données. Lancez le backfill de 12 mois (scripts/backfill_arena_1m.py),
        puis le job incrémental prendra le relais.
      </ArenaEmpty>
    );
  }
  return (
    <>
      <Summary cov={cov} />
      <CoverageTable cov={cov} />
    </>
  );
}

function SignalsSummary({ models }: { models: ArenaModelOut[] }) {
  const sum = (kind: string) =>
    models.filter((m) => m.kind === kind).reduce((acc, m) => acc + m.n_forecasts, 0);
  const ready = models.filter((m) => m.weights_ready).length;
  return (
    <>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
        <KpiTile
          label="Prévisions stockées"
          value={fmtInt.format(sum("forecast"))}
          sub="tous modèles de prévision"
        />
        <KpiTile
          label="Points de sentiment"
          value={fmtInt.format(sum("sentiment"))}
          sub="news notées par CryptoBERT"
        />
        <KpiTile label="Modèles avec poids" value={`${ready} / ${models.length}`} />
      </div>
      <Card>
        <CardContent className="pt-4">
          <Table aria-label="Prévisions par modèle">
            <THead>
              <TR>
                <TH>Modèle</TH>
                <TH>Type</TH>
                <TH className="text-right">Prévisions</TH>
                <TH className="text-right">Couverture</TH>
                <TH>Période</TH>
              </TR>
            </THead>
            <TBody>
              {models.map((m) => (
                <TR key={m.key}>
                  <TD className="font-medium">{modelName(m)}</TD>
                  <TD>{MODEL_KIND_LABEL[m.kind] ?? m.kind}</TD>
                  <TD className="text-right tabular-nums">{fmtInt.format(m.n_forecasts)}</TD>
                  <TD className="text-right tabular-nums">{seriesLabel(m.kind, m.n_series)}</TD>
                  <TD className="tabular-nums">
                    {m.first_forecast_ts
                      ? `${fmtUtcDate(m.first_forecast_ts, false)} au ${fmtUtcDate(m.last_forecast_ts, false)}`
                      : "-"}
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent>
      </Card>
    </>
  );
}

function SignalsSection() {
  const models = useArenaModels();
  return (
    <section aria-label="Prévisions et sentiment" className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">Prévisions et sentiment</h3>
        <Link to="/arena/modeles" className="text-sm text-primary underline">
          Dates de fin d'entraînement et apport : page Modèles
        </Link>
      </div>
      {models.isPending && <ArenaLoading>Chargement des prévisions...</ArenaLoading>}
      {models.isError && <ErrorState error={models.error} />}
      {models.data &&
        (models.data.length === 0 ? (
          <ArenaEmpty title="Aucun modèle disponible">{MODELS_MISSING_HINT}</ArenaEmpty>
        ) : (
          <SignalsSummary models={models.data} />
        ))}
    </section>
  );
}

export function ArenaDataPage() {
  const coverage = useArenaCoverage();
  return (
    <ArenaPage
      pageId="arena-data"
      title="Données"
      description="Couverture et fraîcheur des bougies minute des 20 paires, des prévisions des modèles et du sentiment des news."
    >
      {coverage.isPending && (
        <p role="status" className="py-6 text-center text-sm text-muted-foreground">
          Chargement de la couverture...
        </p>
      )}
      {coverage.isError && <ErrorState error={coverage.error} />}
      {coverage.data && <CoverageContent cov={coverage.data} />}
      <SignalsSection />
    </ArenaPage>
  );
}
