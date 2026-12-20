// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  useAutobotAction,
  useAutobotStatus,
  useMode,
  useSetMode,
  useSettings,
  useTestSettings,
  useUpdateSettings,
} from "@/api/hooks";
import { useArenaLive, useArenaLiveAction } from "@/api/arena";
import { apiErrorMessage } from "@/api/client";
import type {
  ModeOut,
  SettingsFieldOut,
  SettingsGroupOut,
  SettingsValue,
  SettingsTestOut,
} from "@/api/types";
import { ErrorState } from "@/components/format";
import { MarkdownView } from "@/components/markdown";
import { GROUP_HELP } from "@/content/settings-help";
import { Info } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { Dialog } from "@/components/ui/dialog";
import { cn, fmtUsd } from "@/lib/utils";

const SOURCE_LABEL: Record<SettingsFieldOut["source"], string> = {
  panel: "panneau",
  env: "env",
  default: "défaut",
};

const MULTI_LABEL: Record<string, string> = {
  alertes: "Alertes",
  ordres: "Ordres",
  recommandations: "Recommandations",
  opportunites: "Opportunités",
  resume: "Résumés",
  satellite: "Satellite",
  ops: "Exploitation",
  autobot: "AutoCryptoBot",
  arena: "AI Arena",
};

function FieldInput({
  field,
  value,
  onChange,
}: {
  field: SettingsFieldOut;
  value: SettingsValue | undefined;
  onChange: (v: SettingsValue) => void;
}) {
  const id = `field-${field.key}`;
  const base =
    "w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm outline-none focus:border-primary";
  if (field.kind === "select") {
    return (
      <select
        id={id}
        className={base}
        value={String(value ?? field.value ?? "")}
        onChange={(e) => onChange(e.target.value)}
      >
        {(field.options ?? []).map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    );
  }
  if (field.kind === "multiselect") {
    const current = String(value ?? field.value ?? "");
    const chosen = new Set(current.split(",").filter(Boolean));
    const toggle = (option: string, on: boolean) => {
      const next = new Set(chosen);
      if (on) next.add(option);
      else next.delete(option);
      // au moins une case : une liste vide reviendrait aux valeurs par defaut cote serveur
      if (next.size === 0) return;
      onChange((field.options ?? []).filter((o) => next.has(o)).join(","));
    };
    return (
      <div id={id} role="group" aria-label={field.label} className="flex flex-wrap gap-x-4 gap-y-1">
        {(field.options ?? []).map((o) => (
          <label key={o} className="flex items-center gap-1.5 text-sm">
            <input
              type="checkbox"
              checked={chosen.has(o)}
              onChange={(e) => toggle(o, e.target.checked)}
            />
            {MULTI_LABEL[o] ?? o}
          </label>
        ))}
      </div>
    );
  }
  if (field.kind === "bool") {
    return (
      <input
        id={id}
        type="checkbox"
        checked={Boolean(value ?? field.value)}
        onChange={(e) => onChange(e.target.checked)}
      />
    );
  }
  if (field.kind === "number") {
    return (
      <input
        id={id}
        type="number"
        step="any"
        className={base}
        value={value === undefined ? String(field.value ?? "") : String(value)}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
      />
    );
  }
  if (field.kind === "secret" && field.multiline) {
    return (
      <textarea
        id={id}
        rows={4}
        autoComplete="off"
        spellCheck={false}
        className={cn(base, "font-mono text-xs")}
        placeholder={
          field.set
            ? `${String(field.value)} (coller une nouvelle clé pour la remplacer)`
            : "-----BEGIN PRIVATE KEY-----"
        }
        value={value === undefined ? "" : String(value ?? "")}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  if (field.kind === "secret") {
    return (
      <input
        id={id}
        type="password"
        autoComplete="off"
        className={base}
        placeholder={field.set ? String(field.value) : "non défini"}
        value={value === undefined ? "" : String(value ?? "")}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  return (
    <input
      id={id}
      type="text"
      className={base}
      value={value === undefined ? String(field.value ?? "") : String(value ?? "")}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function GroupCard({
  group,
  fields,
  llmProvider,
}: {
  group: SettingsGroupOut;
  fields: SettingsFieldOut[];
  llmProvider: string;
}) {
  const [draft, setDraft] = useState<Record<string, SettingsValue>>({});
  const [helpOpen, setHelpOpen] = useState(false);
  const help = GROUP_HELP[group.id];
  const [saved, setSaved] = useState(false);
  const update = useUpdateSettings();
  const test = useTestSettings();
  const [testResult, setTestResult] = useState<SettingsTestOut | null>(null);
  const dirty = Object.keys(draft).length > 0;

  useEffect(() => {
    if (!saved) return;
    const t = setTimeout(() => setSaved(false), 2500);
    return () => clearTimeout(t);
  }, [saved]);

  const save = async () => {
    await update.mutateAsync(draft);
    setDraft({});
    setSaved(true);
  };
  const runTest = async () => {
    const target = group.test_target === "llm" ? llmProvider : group.test_target;
    if (!target) return;
    setTestResult(null);
    const r = await test.mutateAsync(target);
    setTestResult(r);
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm font-semibold text-foreground">
          {group.label}
          {help && (
            <button
              type="button"
              onClick={() => setHelpOpen(true)}
              aria-label={`Guide : ${help.title}`}
              title={help.title}
              className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-primary"
            >
              <Info className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </CardTitle>
        <p className="text-xs text-muted-foreground">{group.description}</p>
        {help && (
          <Dialog open={helpOpen} onClose={() => setHelpOpen(false)} title={help.title}>
            <MarkdownView source={help.body} />
          </Dialog>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {fields.map((f) => (
          <div key={f.key} className="grid gap-1 sm:grid-cols-[220px_1fr] sm:items-center">
            <label htmlFor={`field-${f.key}`} className="text-sm">
              {f.label}
              {f.kind === "secret" && (
                <Badge variant={f.set ? "positive" : "secondary"} className="ml-2">
                  {f.set ? "défini" : "non défini"}
                </Badge>
              )}
            </label>
            <div className="space-y-1">
              <FieldInput
                field={f}
                value={draft[f.key]}
                onChange={(v) => setDraft((d) => ({ ...d, [f.key]: v }))}
              />
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge variant="outline">{SOURCE_LABEL[f.source]}</Badge>
                {f.restart_required && <Badge variant="warning">redémarrage requis</Badge>}
                {f.description && <span>{f.description}</span>}
              </div>
            </div>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button size="sm" onClick={save} disabled={!dirty || update.isPending}>
            {update.isPending ? "Enregistrement..." : "Enregistrer"}
          </Button>
          {group.test_target && (
            <Button size="sm" variant="outline" onClick={runTest} disabled={test.isPending}>
              {test.isPending ? "Test..." : "Tester"}
            </Button>
          )}
          {saved && <span className="text-xs text-positive">Enregistré</span>}
          {update.isError && (
            <span className="text-xs text-negative">{apiErrorMessage(update.error)}</span>
          )}
          {testResult && (
            <span
              role="status"
              className={cn("text-xs", testResult.ok ? "text-positive" : "text-negative")}
            >
              {testResult.ok ? "OK : " : "Échec : "}
              {testResult.message}
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function LiveDialog({
  mode,
  open,
  onClose,
}: {
  mode: ModeOut;
  open: boolean;
  onClose: () => void;
}) {
  const [phrase, setPhrase] = useState("");
  const setMode = useSetMode();
  const submit = async () => {
    await setMode.mutateAsync({ mode: "live", confirm: phrase });
    setPhrase("");
    onClose();
  };
  return (
    <Dialog open={open} onClose={onClose} title="Passer en mode live (argent réel)">
      <div className="space-y-3 text-sm">
        <p>
          Le mode live envoie des ordres réels. Pour confirmer, taper exactement la phrase{" "}
          <code className="rounded bg-muted px-1">{mode.confirm_phrase}</code> ci-dessous.
        </p>
        <ul className="space-y-1" aria-label="Conditions">
          {mode.requirements.map((r) => (
            <li key={r.label} className={r.ok ? "text-positive" : "text-negative"}>
              {r.ok ? "✓" : "✗"} {r.label}
            </li>
          ))}
        </ul>
        <input
          aria-label="Phrase de confirmation"
          className="w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm"
          value={phrase}
          onChange={(e) => setPhrase(e.target.value)}
          placeholder={mode.confirm_phrase}
        />
        {setMode.isError && (
          <p className="text-negative" role="alert">
            {apiErrorMessage(setMode.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose}>
            Annuler
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={submit}
            disabled={setMode.isPending || phrase.trim() !== mode.confirm_phrase}
          >
            Basculer en LIVE
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Switch({
  checked,
  label,
  disabled,
  onChange,
}: {
  checked: boolean;
  label: string;
  disabled?: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "border-negative-strong bg-negative-strong" : "border-border bg-muted",
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "inline-block h-4 w-4 rounded-full bg-foreground transition-transform",
          checked ? "translate-x-6" : "translate-x-1",
        )}
      />
    </button>
  );
}

function LiveRow({
  title,
  scope,
  live,
  children,
  control,
}: {
  title: string;
  scope: string;
  live: boolean;
  children?: ReactNode;
  control: ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-md border p-3 sm:flex-row sm:items-start sm:justify-between",
        live ? "border-negative bg-negative/5" : "border-border",
      )}
    >
      <div className="space-y-1">
        <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
          {title}
          <Badge variant={live ? "negative" : "outline"}>{live ? "LIVE" : "non live"}</Badge>
        </p>
        <p className="text-xs text-muted-foreground">{scope}</p>
        {children}
      </div>
      <div className="flex shrink-0 items-center gap-2">{control}</div>
    </div>
  );
}

/** Systeme : moteurs de la plateforme (core, satellite, Hummingbot). Interrupteur + phrase (ADR-029). */
function SystemLiveRow() {
  const mode = useMode();
  const setMode = useSetMode();
  const [open, setOpen] = useState(false);
  if (mode.isPending) return <p className="text-sm text-muted-foreground">Chargement du mode...</p>;
  if (mode.isError) return <ErrorState error={mode.error} />;
  const m = mode.data;
  const live = m.mode === "live";
  return (
    <LiveRow
      title="Système"
      scope={
        live
          ? "Moteurs de la plateforme (core, satellite, Hummingbot) : ordres réels. Retour en paper immédiat."
          : "Moteurs de la plateforme (core, satellite, Hummingbot) en paper : données réelles, aucun ordre."
      }
      live={live}
      control={
        <Switch
          checked={live}
          label="Live système"
          disabled={setMode.isPending}
          onChange={(on) => (on ? setOpen(true) : setMode.mutate({ mode: "paper" }))}
        />
      }
    >
      <ul className="space-y-0.5 text-xs" aria-label="Prérequis du live système">
        {m.requirements.map((r) => (
          <li key={r.label} className={r.ok ? "text-positive" : "text-muted-foreground"}>
            {r.ok ? "✓" : "○"} {r.label}
          </li>
        ))}
      </ul>
      {setMode.isError && <p className="text-xs text-negative">{apiErrorMessage(setMode.error)}</p>}
      <LiveDialog mode={m} open={open} onClose={() => setOpen(false)} />
    </LiveRow>
  );
}

/** Revolut X : autorise le bouton Executer (ordres reels sur clic, ADR-021 et ADR-026). */
function RevolutXLiveRow() {
  const settings = useSettings();
  const update = useUpdateSettings();
  const [open, setOpen] = useState(false);
  const field = (key: string) => settings.data?.fields.find((f) => f.key === key)?.value;
  const live = Boolean(field("revolutx_execution_enabled"));
  return (
    <LiveRow
      title="Revolut X"
      scope="Compte réel : autorise le bouton Exécuter (recommandations et opportunités), chaque ordre reste confirmé par vous."
      live={live}
      control={
        <Switch
          checked={live}
          label="Live Revolut X"
          disabled={update.isPending || settings.isPending}
          onChange={(on) =>
            on ? setOpen(true) : update.mutate({ revolutx_execution_enabled: false })
          }
        />
      }
    >
      <p className="text-xs text-muted-foreground">
        Plafonds : {fmtUsd(Number(field("revolutx_max_order_usd") ?? 0))} par ordre,{" "}
        {fmtUsd(Number(field("revolutx_daily_max_usd") ?? 0))} par jour (onglet Revolut X).
      </p>
      {update.isError && <p className="text-xs text-negative">{apiErrorMessage(update.error)}</p>}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Autoriser les ordres réels Revolut X"
      >
        <div className="space-y-3 text-sm">
          <p>
            Le bouton Exécuter enverra de vrais ordres sur votre compte Revolut X. Chaque ordre
            reste prévisualisé, contrôlé (soldes, prix, plafonds, kill switch) et confirmé par vous.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" onClick={() => setOpen(false)}>
              Annuler
            </Button>
            <Button
              variant="destructive"
              size="sm"
              onClick={() => {
                update.mutate({ revolutx_execution_enabled: true });
                setOpen(false);
              }}
            >
              Autoriser
            </Button>
          </div>
        </div>
      </Dialog>
    </LiveRow>
  );
}

/** AutoCryptoBot : ordres reels autonomes, budget plafonne a 200 EUR (ADR-028, ADR-030). */
function AutobotLiveRow() {
  const status = useAutobotStatus();
  const action = useAutobotAction();
  const [open, setOpen] = useState(false);
  const [budget, setBudget] = useState("200");
  const run = status.data?.run ?? null;
  const gate = status.data?.live_gate;
  const maxBudget = status.data?.max_budget_eur ?? 200;
  const live = run?.mode === "live" && run.status !== "stopped";
  const configured = gate?.conditions.find((c) => c.label.startsWith("Revolut X"))?.ok !== false;
  const value = Number(budget.replace(",", "."));
  const validBudget = value > 0 && value <= maxBudget;
  return (
    <LiveRow
      title="AutoCryptoBot"
      scope={
        live
          ? `Run #${run!.id} en réel : ordres autonomes sur Revolut X, budget ${run!.budget_eur.toFixed(2)} EUR.`
          : run && run.status !== "stopped"
            ? `Run #${run.id} en mode ombre (aucun ordre réel). Activer le réel remplace ce run.`
            : "Ordres réels autonomes sur Revolut X, budget plafonné à 200 EUR."
      }
      live={live}
      control={
        <Switch
          checked={live}
          label="Live AutoCryptoBot"
          disabled={!gate?.implemented || !configured || action.isPending}
          onChange={(on) => (on ? setOpen(true) : action.mutate({ path: "/autobot/live/off" }))}
        />
      }
    >
      {gate && (
        <ul className="space-y-0.5 text-xs" aria-label="Prérequis du live AutoCryptoBot">
          {gate.conditions.map((c) => (
            <li
              key={c.label}
              className={
                c.ok ? "text-positive" : c.ok === false ? "text-negative" : "text-muted-foreground"
              }
            >
              {c.ok ? "✓" : c.ok === false ? "✗" : "○"} {c.label}
            </li>
          ))}
        </ul>
      )}
      {action.isError && <p className="text-xs text-negative">{apiErrorMessage(action.error)}</p>}
      <Dialog open={open} onClose={() => setOpen(false)} title="Activer AutoCryptoBot en réel">
        <div className="space-y-3 text-sm">
          <p>
            Le bot achètera et vendra seul sur votre compte Revolut X, sans confirmation par ordre,
            dans la limite du budget. Le backtest ne montre aucun avantage mesuré : n'engagez que de
            l'argent que vous acceptez de perdre. Couper l'interrupteur annule les ordres ouverts et
            laisse les positions sur le compte.
          </p>
          <label className="flex items-center gap-2">
            Budget (EUR, {maxBudget} au plus)
            <input
              type="number"
              min={1}
              max={maxBudget}
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              aria-label="Budget réel en euros"
              className="w-24 rounded-md border border-border bg-background px-2 py-1 text-right tabular-nums"
            />
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" onClick={() => setOpen(false)}>
              Annuler
            </Button>
            <Button
              variant="destructive"
              size="sm"
              disabled={!validBudget || action.isPending}
              onClick={() => {
                action.mutate({ path: "/autobot/live", body: { budget_eur: value } });
                setOpen(false);
              }}
            >
              Activer le réel ({validBudget ? value.toFixed(2) : "-"} EUR)
            </Button>
          </div>
        </div>
      </Dialog>
    </LiveRow>
  );
}

const ARENA_ACKS = [
  "J'ai signé l'étage 3 dans ADR-031 (docs/decisions.md).",
  "J'ai ajouté l'exception de l'arène à la règle 1 de CLAUDE.md.",
  "J'accepte de perdre tout le budget engagé.",
];

/** AI Arena, etage 3 : ordres reels des agents promus, budget plafonne a 200 EUR (ADR-041). */
function ArenaLiveRow() {
  const status = useArenaLive();
  const action = useArenaLiveAction();
  const [open, setOpen] = useState(false);
  const [budget, setBudget] = useState("200");
  const [acks, setAcks] = useState<boolean[]>(ARENA_ACKS.map(() => false));
  const run = status.data?.run ?? null;
  const maxBudget = status.data?.max_budget_eur ?? 200;
  const live = run !== null && run.status !== "stopped";
  const configured =
    status.data?.gate.conditions.find((c) => c.label.startsWith("Revolut X"))?.ok !== false;
  const value = Number(budget.replace(",", "."));
  const validBudget = value > 0 && value <= maxBudget;
  const allAck = acks.every(Boolean);
  const close = () => {
    setOpen(false);
    setAcks(ARENA_ACKS.map(() => false));
  };
  return (
    <LiveRow
      title="AI Arena (étage 3)"
      scope={
        live
          ? `Run #${run.id} en réel${run.status === "paused" ? " (en pause)" : ""} : agents de l'étage 3 sur Revolut X, budget ${run.budget_eur.toFixed(2)} EUR.`
          : "Ordres réels autonomes des agents promus à l'étage 3, 3 agents au plus, budget plafonné à 200 EUR. Prérequis d'ADR-031 à remplir par vous."
      }
      live={live}
      control={
        <Switch
          checked={live}
          label="Live AI Arena"
          disabled={status.isPending || !configured || action.isPending}
          onChange={(on) => (on ? setOpen(true) : action.mutate({ path: "/arena/live/off" }))}
        />
      }
    >
      {status.data && (
        <ul className="space-y-0.5 text-xs" aria-label="Prérequis du live AI Arena">
          {status.data.gate.conditions.map((c) => (
            <li
              key={c.label}
              className={
                c.ok ? "text-positive" : c.ok === false ? "text-negative" : "text-muted-foreground"
              }
            >
              {c.ok ? "✓" : c.ok === false ? "✗" : "○"} {c.label}
            </li>
          ))}
        </ul>
      )}
      {action.isError && <p className="text-xs text-negative">{apiErrorMessage(action.error)}</p>}
      <Dialog open={open} onClose={close} title="Activer l'étage 3 de l'AI Arena en réel">
        <div className="space-y-3 text-sm">
          <p>
            Les agents promus à l'étage 3 (un par semaine au plus, 3 au plus) achèteront et vendront
            seuls sur votre compte Revolut X, chacun avec un tiers du budget. Aucun agent n'a encore
            prouvé d'avantage en argent réel. Couper l'interrupteur annule les ordres ouverts,
            laisse les positions sur le compte et renvoie les agents en papier.
          </p>
          <fieldset className="space-y-1" aria-label="Prérequis à confirmer">
            {ARENA_ACKS.map((label, i) => (
              <label key={label} className="flex items-start gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={acks[i]}
                  onChange={(e) =>
                    setAcks((prev) => prev.map((v, j) => (j === i ? e.target.checked : v)))
                  }
                />
                {label}
              </label>
            ))}
          </fieldset>
          <label className="flex items-center gap-2">
            Budget (EUR, {maxBudget} au plus)
            <input
              type="number"
              min={1}
              max={maxBudget}
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              aria-label="Budget réel de l'arène en euros"
              className="w-24 rounded-md border border-border bg-background px-2 py-1 text-right tabular-nums"
            />
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" onClick={close}>
              Annuler
            </Button>
            <Button
              variant="destructive"
              size="sm"
              disabled={!validBudget || !allAck || action.isPending}
              onClick={() => {
                action.mutate({
                  path: "/arena/live",
                  body: { budget_eur: value, acknowledged: true },
                });
                close();
              }}
            >
              Activer le réel ({validBudget ? value.toFixed(2) : "-"} EUR)
            </Button>
          </div>
        </div>
      </Dialog>
    </LiveRow>
  );
}

/** Quatre interrupteurs live independants : systeme, Revolut X, AutoCryptoBot, AI Arena. */
export function LiveModesCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold text-foreground">Modes live</CardTitle>
        <p className="text-xs text-muted-foreground">
          Quatre interrupteurs indépendants : activer l'un n'active jamais les autres. La plateforme
          et l'assistant ne les basculent jamais seuls.
        </p>
      </CardHeader>
      <CardContent className="space-y-3">
        <SystemLiveRow />
        <RevolutXLiveRow />
        <AutobotLiveRow />
        <ArenaLiveRow />
      </CardContent>
    </Card>
  );
}

// champs pilotes par la carte Modes live, retires de leur groupe pour eviter deux controles
const LIVE_FIELDS = new Set(["revolutx_execution_enabled"]);

const SETTINGS_TABS = [
  { id: "general", label: "Général" },
  { id: "llm", label: "LLM" },
  { id: "exchanges", label: "Exchanges" },
  { id: "revolutx", label: "Revolut X" },
  { id: "sources", label: "Sources" },
  { id: "notifications", label: "Notifications" },
] as const;
const SETTINGS_TAB_IDS = SETTINGS_TABS.map((t) => t.id);

const GROUP_TAB: Record<string, (typeof SETTINGS_TAB_IDS)[number]> = {
  capital: "general",
  llm: "llm",
  exchange: "exchanges",
  hummingbot: "exchanges",
  freqtrade: "exchanges",
  revolutx: "revolutx",
  sources: "sources",
  wallets: "sources",
  notifications: "notifications",
};

/** Un groupe inconnu tombe dans Général pour ne jamais disparaitre de l'UI. */
function tabOfGroup(groupId: string) {
  return GROUP_TAB[groupId] ?? "general";
}

export function SettingsPage() {
  const settings = useSettings();
  const [tab, setTab] = useTabParam(SETTINGS_TAB_IDS, "general");
  const byGroup = useMemo(() => {
    const map = new Map<string, SettingsFieldOut[]>();
    for (const f of settings.data?.fields ?? []) {
      if (LIVE_FIELDS.has(f.key)) continue;
      map.set(f.group, [...(map.get(f.group) ?? []), f]);
    }
    return map;
  }, [settings.data]);
  const provider = String(
    settings.data?.fields.find((f) => f.key === "llm_provider")?.value ?? "anthropic",
  );

  return (
    <div className="space-y-4">
      <PageHeader pageId="settings" title="Configuration" />
      <LiveModesCard />
      {settings.isPending && <p className="text-sm text-muted-foreground">Chargement...</p>}
      {settings.isError && <ErrorState error={settings.error} />}
      {settings.data && (
        <Tabs
          label="Sections de la configuration"
          value={tab}
          onChange={setTab}
          items={SETTINGS_TABS}
        >
          {/* tous les groupes restent montes : un brouillon non enregistre survit au changement d'onglet */}
          {SETTINGS_TABS.map((t) => (
            <div key={t.id} hidden={t.id !== tab} className="space-y-4">
              {settings.data.groups
                .filter((g) => tabOfGroup(g.id) === t.id)
                .map((g) => (
                  <GroupCard
                    key={g.id}
                    group={g}
                    fields={byGroup.get(g.id) ?? []}
                    llmProvider={provider}
                  />
                ))}
            </div>
          ))}
        </Tabs>
      )}
      <p className="text-xs text-muted-foreground">
        Les secrets sont chiffrés sur le serveur (data/secrets.json.enc), jamais en base ni dans
        git. Voir le guide "Comptes et wallets".
      </p>
    </div>
  );
}
