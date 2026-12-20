// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/page-header";
import { usePostmortem, usePostmortems, useRunPostmortem } from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { HypothesisOut, PostmortemOut } from "@/api/types";
import { EmptyState, ErrorState } from "@/components/format";
import { MarkdownView } from "@/components/markdown";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtInputValue } from "@/lib/format";
import { cn, fmtDate } from "@/lib/utils";

function AppliedBadge({ applied }: { applied: boolean }) {
  return applied ? (
    <Badge variant="positive">appliqué</Badge>
  ) : (
    <Badge variant="secondary">non appliqué</Badge>
  );
}

function WeekList({
  items,
  selected,
  onSelect,
}: {
  items: PostmortemOut[];
  selected: number | undefined;
  onSelect: (id: number) => void;
}) {
  return (
    <ul className="divide-y divide-border" aria-label="Semaines">
      {items.map((pm) => {
        const active = pm.id === selected;
        return (
          <li key={pm.id}>
            <button
              type="button"
              aria-current={active ? "true" : undefined}
              onClick={() => onSelect(pm.id)}
              className={cn(
                "flex w-full flex-col gap-1 px-4 py-3 text-left text-sm transition-colors hover:bg-muted/50",
                active && "bg-primary/10",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Semaine {pm.week}</span>
                <AppliedBadge applied={pm.applied} />
              </div>
              <span className="text-xs text-muted-foreground">
                {fmtDate(pm.created_at)} · {pm.hypotheses.length} hypothèse
                {pm.hypotheses.length > 1 ? "s" : ""}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function HypothesesTable({ rows }: { rows: HypothesisOut[] }) {
  if (rows.length === 0) return <EmptyState>Aucune hypothèse proposée cette semaine.</EmptyState>;
  return (
    <Table>
      <THead>
        <TR>
          <TH>Paramètre</TH>
          <TH>Moteur</TH>
          <TH className="text-right">Valeur actuelle</TH>
          <TH className="text-right">Proposée</TH>
          <TH>Justification</TH>
          <TH>Backtest requis</TH>
        </TR>
      </THead>
      <TBody>
        {rows.map((h, i) => (
          <TR key={`${h.engine}-${h.parameter}-${i}`}>
            <TD className="font-mono text-xs">{h.parameter}</TD>
            <TD className="text-muted-foreground">{h.engine}</TD>
            <TD className="text-right font-mono text-xs tabular-nums">
              {fmtInputValue(h.parameter, h.current_value)}
            </TD>
            <TD className="text-right font-mono text-xs font-medium tabular-nums">
              {fmtInputValue(h.parameter, h.proposed_value)}
            </TD>
            <TD className="max-w-md text-xs whitespace-pre-wrap">{h.justification}</TD>
            <TD>{h.backtest_required ? "oui" : "non"}</TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

const POSTMORTEM_TABS = ["rapport", "hypotheses"] as const;

function ReportDetail({ id, fallback }: { id: number; fallback: PostmortemOut | undefined }) {
  const q = usePostmortem(id);
  const [tab, setTab] = useTabParam(POSTMORTEM_TABS, "rapport");
  const pm = q.data ?? fallback;
  if (!pm) {
    if (q.isError) return <ErrorState error={q.error} />;
    return <p className="text-sm text-muted-foreground">Chargement du rapport...</p>;
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold">Semaine {pm.week}</h3>
        <AppliedBadge applied={pm.applied} />
        <span className="ml-auto text-xs text-muted-foreground">
          Généré le {fmtDate(pm.created_at)}
        </span>
      </div>
      <Tabs
        label="Sections du post-mortem"
        value={tab}
        onChange={setTab}
        items={[
          { id: "rapport", label: "Rapport" },
          { id: "hypotheses", label: "Hypothèses", count: pm.hypotheses.length },
        ]}
      >
        {tab === "rapport" && (
          <Card>
            <CardHeader>
              <CardTitle>Rapport</CardTitle>
            </CardHeader>
            <CardContent>
              <MarkdownView source={pm.report_md} />
            </CardContent>
          </Card>
        )}
        {tab === "hypotheses" && (
          <Card>
            <CardHeader>
              <CardTitle>Hypothèses de paramètres</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 px-0">
              <p className="px-4 text-xs text-muted-foreground">
                Les hypothèses sont des propositions de l'agent post-mortem. Elles ne sont jamais
                appliquées automatiquement : toute modification passe par un backtest puis une
                décision humaine versionnée dans <code className="font-mono">strategy_params</code>.
              </p>
              <HypothesesTable rows={pm.hypotheses} />
            </CardContent>
          </Card>
        )}
      </Tabs>
    </div>
  );
}

export function PostmortemsPage() {
  const [selected, setSelected] = useState<number | undefined>(undefined);
  const list = usePostmortems();
  const run = useRunPostmortem();
  const items = list.data ?? [];

  const data = list.data;
  useEffect(() => {
    if (!data || data.length === 0) return;
    if (selected === undefined || !data.some((pm) => pm.id === selected)) {
      setSelected(data[0].id);
    }
  }, [data, selected]);

  const generate = () => {
    run.mutate(undefined, { onSuccess: (pm) => setSelected(pm.id) });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageHeader pageId="postmortems" />
        <div className="flex flex-col items-end gap-1">
          <Button size="sm" onClick={generate} disabled={run.isPending}>
            {run.isPending ? "Génération en cours..." : "Générer le rapport de la semaine"}
          </Button>
          {run.isError && (
            <p className="text-xs text-negative" role="alert">
              Erreur : {apiErrorMessage(run.error)}
            </p>
          )}
        </div>
      </div>

      {list.isPending && (
        <p className="text-sm text-muted-foreground">Chargement des rapports...</p>
      )}
      {list.isError && <ErrorState error={list.error} />}
      {list.data && items.length === 0 && (
        <Card>
          <CardContent className="pt-4">
            <EmptyState>
              Aucun post-mortem. Générer le rapport de la semaine pour commencer.
            </EmptyState>
          </CardContent>
        </Card>
      )}
      {items.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
          <Card className="self-start">
            <CardHeader>
              <CardTitle>
                {items.length} rapport{items.length > 1 ? "s" : ""}
              </CardTitle>
            </CardHeader>
            <CardContent className="px-0">
              <WeekList items={items} selected={selected} onSelect={setSelected} />
            </CardContent>
          </Card>
          <div className="min-w-0">
            {selected !== undefined && (
              <ReportDetail id={selected} fallback={items.find((pm) => pm.id === selected)} />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
