// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useMemo, useState } from "react";
import { RotateCcw, ShieldAlert } from "lucide-react";
import {
  useArenaSettings,
  useResetArenaSettings,
  useSaveArenaSettings,
  type ArenaSettingsOut,
} from "@/api/arena-settings";
import { apiErrorMessage } from "@/api/client";
import { ArenaLoading, ArenaPage } from "@/components/arena/arena-page";
import { ErrorState } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { fmtUtcDate } from "@/lib/arena";
import {
  SETTING_GROUPS,
  boundOf,
  changesToBody,
  draftChanges,
  draftFrom,
  fieldId,
  fmtSettingValue,
  validateDraft,
  valueOf,
  type Draft,
  type SettingChange,
  type SettingGroup,
  type SettingSpec,
} from "@/lib/arena-settings";
import { cn } from "@/lib/utils";

const INPUT =
  "w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm outline-none focus:border-primary";

function domId(spec: SettingSpec): string {
  return `arena-setting-${fieldId(spec).replace(/\./g, "-")}`;
}

function boundsHint(data: ArenaSettingsOut, spec: SettingSpec): string | null {
  const b = boundOf(data, spec);
  if (!b || b.type === "bool" || b.min === null || b.max === null) return null;
  const f = (v: number) => v.toLocaleString("fr-FR", { maximumFractionDigits: 4 });
  return `de ${f(b.min)} à ${f(b.max)}`;
}

function SettingField({
  spec,
  data,
  draft,
  initial,
  error,
  onChange,
}: {
  spec: SettingSpec;
  data: ArenaSettingsOut;
  draft: Draft;
  initial: Draft;
  error: string | undefined;
  onChange: (id: string, v: string | boolean) => void;
}) {
  const id = domId(spec);
  const key = fieldId(spec);
  const raw = draft[key];
  const def = valueOf(data.defaults, spec);
  const hint = boundsHint(data, spec);
  const helpId = `${id}-help`;
  const errId = `${id}-error`;
  const modified = raw !== undefined && String(raw) !== String(initial[key]);
  return (
    <div className="grid gap-1 sm:grid-cols-[240px_1fr] sm:items-start">
      <label htmlFor={id} className="pt-1.5 text-sm">
        {spec.label}
        {modified && (
          <Badge variant="warning" className="ml-2">
            modifié
          </Badge>
        )}
      </label>
      <div className="space-y-1">
        {typeof raw === "boolean" ? (
          <input
            id={id}
            type="checkbox"
            className="mt-2"
            checked={raw}
            aria-describedby={helpId}
            onChange={(e) => onChange(key, e.target.checked)}
          />
        ) : (
          <input
            id={id}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            className={cn(INPUT, "max-w-48", error && "border-negative")}
            value={raw ?? ""}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${errId} ${helpId}` : helpId}
            onChange={(e) => onChange(key, e.target.value)}
          />
        )}
        {error && (
          <p id={errId} className="text-xs text-negative">
            {error}
          </p>
        )}
        <p id={helpId} className="text-xs text-muted-foreground">
          {spec.help}
          <span className="block">
            Défaut : {def === undefined ? "-" : fmtSettingValue(def, spec)}
            {hint && <span> ; bornes {hint}</span>}
          </span>
        </p>
      </div>
    </div>
  );
}

function GroupCard({
  group,
  data,
  draft,
  initial,
  errors,
  onChange,
}: {
  group: SettingGroup;
  data: ArenaSettingsOut;
  draft: Draft;
  initial: Draft;
  errors: Record<string, string>;
  onChange: (id: string, v: string | boolean) => void;
}) {
  return (
    <Card>
      <section aria-labelledby={`arena-group-${group.id}`}>
        <CardHeader>
          <CardTitle id={`arena-group-${group.id}`} className="text-sm font-semibold">
            {group.title}
          </CardTitle>
          <p className="text-xs text-muted-foreground">{group.description}</p>
        </CardHeader>
        <CardContent className="space-y-4">
          {group.fields.map((spec) => (
            <SettingField
              key={fieldId(spec)}
              spec={spec}
              data={data}
              draft={draft}
              initial={initial}
              error={errors[fieldId(spec)]}
              onChange={onChange}
            />
          ))}
        </CardContent>
      </section>
    </Card>
  );
}

function GuardrailNotice() {
  return (
    <Card className="border-warning/50 bg-warning/5">
      <CardContent className="flex gap-3 pt-4 text-sm">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
        <div className="space-y-1">
          <p className="font-medium">Garde-fous anti-hasard</p>
          <p className="text-muted-foreground">
            Le Sharpe déflaté et le coffre-fort sont les garde-fous anti-hasard de l'arène : avec
            des milliers d'essais, des gagnants apparaissent par simple chance. Les assouplir (poids
            du Sharpe déflaté plus faible, tolérance du coffre-fort plus large, seuils plus bas,
            plus de promotions par lignée) augmente le risque de promouvoir des agents chanceux
            plutôt que bons. L'étage 2 reste le vrai filtre.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function VersionLine({ data }: { data: ArenaSettingsOut }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm" aria-label="Version active">
      {data.version > 0 ? (
        <>
          <Badge variant="outline">Version {data.version}</Badge>
          <span className="text-muted-foreground">
            enregistrée le {fmtUtcDate(data.created_at)}
            {data.note && <> : {data.note}</>}
          </span>
        </>
      ) : (
        <Badge variant="secondary">Aucune version enregistrée</Badge>
      )}
      {data.is_default && <Badge variant="positive">valeurs par défaut</Badge>}
      {data.nightly_next_run && (
        <span className="text-muted-foreground">
          Prochain run nocturne : {fmtUtcDate(data.nightly_next_run)}
        </span>
      )}
    </div>
  );
}

function ChangesList({ changes }: { changes: SettingChange[] }) {
  return (
    <ul className="space-y-1 text-sm" aria-label="Modifications">
      {changes.map((c) => (
        <li key={fieldId(c.spec)} className="flex flex-wrap gap-x-2">
          <span className="font-medium">{c.spec.label}</span>
          <span className="text-muted-foreground">
            {fmtSettingValue(c.from, c.spec)} → {fmtSettingValue(c.to, c.spec)}
          </span>
          {c.loosens && <Badge variant="warning">assouplit un garde-fou</Badge>}
        </li>
      ))}
    </ul>
  );
}

function SettingsForm({ data }: { data: ArenaSettingsOut }) {
  const initial = useMemo(() => draftFrom(data), [data]);
  const [draft, setDraft] = useState<Draft>(initial);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const save = useSaveArenaSettings();
  const reset = useResetArenaSettings();

  const errors = useMemo(() => validateDraft(draft, data), [draft, data]);
  const nErrors = Object.keys(errors).length;
  const changes = useMemo(
    () => (nErrors === 0 ? draftChanges(draft, data) : []),
    [draft, data, nErrors],
  );
  const dirty = Object.entries(draft).some(([k, v]) => String(v) !== String(initial[k]));
  const loosening = changes.some((c) => c.loosens);

  const onChange = (id: string, v: string | boolean) => {
    setSaved(null);
    setDraft((d) => ({ ...d, [id]: v }));
  };

  const confirmSave = async () => {
    let out: ArenaSettingsOut;
    try {
      out = await save.mutateAsync(changesToBody(changes, note));
    } catch {
      return; // erreur affichee dans la fenetre (save.error)
    }
    setDraft(draftFrom(out));
    setConfirmOpen(false);
    setNote("");
    setSaved(`Version ${out.version} enregistrée.`);
  };

  const confirmReset = async () => {
    let out: ArenaSettingsOut;
    try {
      out = await reset.mutateAsync();
    } catch {
      return; // erreur affichee dans la fenetre (reset.error)
    }
    setDraft(draftFrom(out));
    setResetOpen(false);
    setSaved(
      out.version === data.version
        ? "Déjà aux valeurs par défaut."
        : `Valeurs par défaut rétablies (version ${out.version}).`,
    );
  };

  return (
    <div className="space-y-4">
      <VersionLine data={data} />
      <GuardrailNotice />
      {SETTING_GROUPS.map((g) => (
        <GroupCard
          key={g.id}
          group={g}
          data={data}
          draft={draft}
          initial={initial}
          errors={errors}
          onChange={onChange}
        />
      ))}
      <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t border-border bg-background py-3">
        <Button
          size="sm"
          onClick={() => setConfirmOpen(true)}
          disabled={!dirty || nErrors > 0 || changes.length === 0}
        >
          Enregistrer
        </Button>
        <Button size="sm" variant="outline" onClick={() => setDraft(initial)} disabled={!dirty}>
          Annuler les modifications
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() => setResetOpen(true)}
          disabled={data.is_default}
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          Revenir aux défauts
        </Button>
        {nErrors > 0 && (
          <span role="alert" className="text-xs text-negative">
            {nErrors === 1 ? "1 valeur à corriger" : `${nErrors} valeurs à corriger`}
          </span>
        )}
        {saved && (
          <span role="status" className="text-xs text-positive">
            {saved}
          </span>
        )}
      </div>

      <Dialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title="Enregistrer une nouvelle version des réglages"
        footer={
          <div className="flex flex-wrap items-center justify-end gap-2">
            {save.isError && (
              <span className="mr-auto text-xs text-negative">{apiErrorMessage(save.error)}</span>
            )}
            <Button size="sm" variant="outline" onClick={() => setConfirmOpen(false)}>
              Annuler
            </Button>
            <Button size="sm" onClick={confirmSave} disabled={save.isPending}>
              {save.isPending ? "Enregistrement..." : "Confirmer"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3">
          <p className="text-sm">
            {changes.length === 1 ? "1 réglage modifié" : `${changes.length} réglages modifiés`}. La
            version {data.version + 1} s'appliquera à la prochaine génération ; la modification est
            inscrite au journal.
          </p>
          <ChangesList changes={changes} />
          {loosening && (
            <p className="rounded-md border border-warning/50 bg-warning/10 p-2 text-sm">
              Au moins une modification assouplit un garde-fou anti-hasard : le risque de promouvoir
              des agents chanceux augmente.
            </p>
          )}
          <label className="block space-y-1 text-sm">
            <span>Note (facultative)</span>
            <input
              type="text"
              maxLength={200}
              className={INPUT}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
        </div>
      </Dialog>

      <Dialog
        open={resetOpen}
        onClose={() => setResetOpen(false)}
        title="Revenir aux valeurs par défaut"
        footer={
          <div className="flex flex-wrap items-center justify-end gap-2">
            {reset.isError && (
              <span className="mr-auto text-xs text-negative">{apiErrorMessage(reset.error)}</span>
            )}
            <Button size="sm" variant="outline" onClick={() => setResetOpen(false)}>
              Annuler
            </Button>
            <Button size="sm" onClick={confirmReset} disabled={reset.isPending}>
              {reset.isPending ? "Retour..." : "Revenir aux défauts"}
            </Button>
          </div>
        }
      >
        <p className="text-sm">
          Tous les seuils, poids et paramètres du run nocturne reprennent leur valeur par défaut,
          dans une nouvelle version. Les versions précédentes restent dans l'historique.
        </p>
      </Dialog>
    </div>
  );
}

export function ArenaSettingsPage() {
  const q = useArenaSettings();
  return (
    <ArenaPage
      pageId="arena-settings"
      title="Réglages"
      description="Seuils et poids du juge, taille de la population et horaire du run nocturne. Chaque enregistrement crée une version dans strategy_params et une ligne au journal."
    >
      {q.isPending && <ArenaLoading>Chargement des réglages...</ArenaLoading>}
      {q.isError && <ErrorState error={q.error} />}
      {q.data && <SettingsForm data={q.data} />}
    </ArenaPage>
  );
}
