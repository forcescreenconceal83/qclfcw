// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { AlertTriangle, ExternalLink, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import { useArenaModels, type ArenaModelOut, type ArenaModelUpliftOut } from "@/api/arena";
import { ArenaEmpty, ArenaLoading, ArenaPage } from "@/components/arena/arena-page";
import { ModelStatusBadge } from "@/components/arena/badges";
import { ErrorState } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  CUTOFF_KIND_LABEL,
  MODEL_FAMILY_LABEL,
  MODEL_KIND_LABEL,
  MODELS_MISSING_HINT,
  fmtSigned,
  fmtSignedPct,
  fmtUtcDate,
  modelName,
  seriesLabel,
  stageLabel,
} from "@/lib/arena";
import { signClass } from "@/lib/format";
import { cn } from "@/lib/utils";

const fmtInt = new Intl.NumberFormat("fr-FR");

function Intro() {
  return (
    <Card>
      <CardContent className="flex items-start gap-3 p-4">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
        <div className="space-y-1 text-sm">
          <p className="font-medium">Des modèles téléchargés, pas entraînés par nous</p>
          <p className="text-muted-foreground">
            Le zoo réutilise des modèles publiés sur Hugging Face, sans les réentraîner. Ils
            fournissent des signaux (prévisions de prix, sentiment des news) ; ce sont les règles
            quantitatives des agents qui décident. Chaque modèle doit prouver son apport : des
            agents identiques sont comparés avec et sans lui, et un modèle sans apport est retiré
            (il reste consultable ici).
          </p>
          <p className="text-muted-foreground">
            Règle anti-triche : un modèle n'est utilisé que sur des données postérieures à sa date
            de fin d'entraînement, pour qu'il ne puisse pas « se souvenir » du marché sur lequel on
            le teste. Sans date connue, il reste limité à l'étage 2 (marché présent).
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function MissingWeights() {
  return (
    <Card className="border-warning/50">
      <CardContent className="flex items-start gap-3 p-4">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
        <div className="space-y-1 text-sm">
          <p className="font-medium">Aucun poids de modèle disponible</p>
          <p className="text-muted-foreground">{MODELS_MISSING_HINT}</p>
        </div>
      </CardContent>
    </Card>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

function Cutoff({ model }: { model: ArenaModelOut }) {
  const known = model.cutoff_kind !== "unknown" && model.training_cutoff !== null;
  return (
    <div className="space-y-1 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="text-xs text-muted-foreground">Fin d'entraînement</span>
        <span className="text-sm font-medium tabular-nums">
          {known ? fmtUtcDate(model.training_cutoff) : "inconnue"}
        </span>
        <span className="text-xs text-muted-foreground">
          {CUTOFF_KIND_LABEL[model.cutoff_kind] ?? model.cutoff_kind}
        </span>
      </div>
      <p className="text-xs text-muted-foreground">
        {known
          ? `Prévisions utilisées seulement après le ${fmtUtcDate(model.training_cutoff)}.`
          : "Sans date, le modèle n'est jamais évalué sur l'historique."}{" "}
        Étage maximal : {stageLabel(model.max_stage)}.
      </p>
      {model.training_cutoff_source && (
        <details className="text-xs">
          <summary className="cursor-pointer text-primary">Source de la date</summary>
          <p className="mt-1 text-muted-foreground">{model.training_cutoff_source}</p>
        </details>
      )}
    </div>
  );
}

function Uplift({ uplift }: { uplift: ArenaModelUpliftOut | null | undefined }) {
  return (
    <div className="space-y-1 rounded-md border border-border p-3">
      <p className="text-xs text-muted-foreground">
        Preuve d'apport (contre le même agent sans le modèle)
      </p>
      {uplift ? (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Field label="Écart de score">
            <span className={cn("tabular-nums", signClass(uplift.mean_score_delta))}>
              {fmtSigned(uplift.mean_score_delta)}
            </span>
          </Field>
          <Field label="Écart de rendement net">
            <span className={cn("tabular-nums", signClass(uplift.mean_return_delta))}>
              {fmtSignedPct(uplift.mean_return_delta)}
            </span>
          </Field>
          <Field label="Générations">
            <span className="tabular-nums">{fmtInt.format(uplift.generations)}</span>
          </Field>
          <Field label="Dernière génération">
            <span className={cn("tabular-nums", signClass(uplift.last))}>
              {fmtSigned(uplift.last)}
            </span>
          </Field>
        </dl>
      ) : (
        <p className="text-sm">pas encore mesurée (lot 10.8)</p>
      )}
    </div>
  );
}

function ModelCard({ model }: { model: ArenaModelOut }) {
  const name = modelName(model);
  const isSentiment = model.kind === "sentiment";
  return (
    <article aria-label={name}>
      <Card className={cn("h-full", model.status === "retired" && "opacity-80")}>
        <CardHeader className="space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>{name}</CardTitle>
            <ModelStatusBadge status={model.status} />
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Badge variant="outline">{MODEL_FAMILY_LABEL[model.family] ?? model.family}</Badge>
            <Badge variant="outline">{MODEL_KIND_LABEL[model.kind] ?? model.kind}</Badge>
            <a
              href={model.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-primary underline"
            >
              {model.repo_id}
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
              <span className="sr-only">(Hugging Face, nouvel onglet)</span>
            </a>
          </div>
          <p className="text-sm text-muted-foreground">{model.description}</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <Cutoff model={model} />
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Field label="Poids">
              <Badge variant={model.weights_ready ? "positive" : "warning"}>
                {model.weights_ready ? "prêts" : "absents"}
              </Badge>
            </Field>
            <Field label={isSentiment ? "Points de sentiment" : "Prévisions stockées"}>
              <span className="tabular-nums">{fmtInt.format(model.n_forecasts)}</span>
            </Field>
            <Field label={isSentiment ? "Actifs couverts" : "Paires couvertes"}>
              <span className="tabular-nums">{seriesLabel(model.kind, model.n_series)}</span>
            </Field>
            <Field label="Période couverte">
              {model.first_forecast_ts ? (
                <span className="tabular-nums">
                  du {fmtUtcDate(model.first_forecast_ts, false)} au{" "}
                  {fmtUtcDate(model.last_forecast_ts, false)}
                </span>
              ) : (
                <span className="text-muted-foreground">aucune</span>
              )}
            </Field>
            <Field label="Licence">{model.license || "-"}</Field>
            <Field label="Version">
              <span className="break-all font-mono text-xs">{model.version || "-"}</span>
            </Field>
          </dl>
          <Uplift uplift={model.uplift} />
        </CardContent>
      </Card>
    </article>
  );
}

function ModelsContent({ models }: { models: ArenaModelOut[] }) {
  if (models.length === 0) {
    return <ArenaEmpty title="Aucun modèle disponible">{MODELS_MISSING_HINT}</ArenaEmpty>;
  }
  return (
    <>
      {models.every((m) => !m.weights_ready) && <MissingWeights />}
      <div className="grid gap-4 lg:grid-cols-2">
        {models.map((m) => (
          <ModelCard key={m.key} model={m} />
        ))}
      </div>
    </>
  );
}

export function ArenaModelsPage() {
  const models = useArenaModels();
  return (
    <ArenaPage
      pageId="arena-models"
      title="Modèles"
      description="Le zoo de modèles pré-entraînés (Kronos, Chronos, CryptoBERT, puis LightGBM) : date de fin d'entraînement, statut et apport mesuré dans l'arène."
    >
      <Intro />
      {models.isPending && <ArenaLoading>Chargement des modèles...</ArenaLoading>}
      {models.isError && <ErrorState error={models.error} />}
      {models.data && <ModelsContent models={models.data} />}
    </ArenaPage>
  );
}
