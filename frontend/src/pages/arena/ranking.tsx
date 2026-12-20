// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link, useSearchParams } from "react-router-dom";
import {
  useArenaGenerations,
  useArenaRanking,
  type ArenaRankingItemOut,
  type ArenaVerdict,
} from "@/api/arena";
import {
  ArenaEmpty,
  ArenaLoading,
  ArenaPage,
  NO_GENERATION_HINT,
} from "@/components/arena/arena-page";
import { StageBadge, VerdictBadge } from "@/components/arena/badges";
import { EmptyState, ErrorState, PctValue } from "@/components/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { SIM_PASS_LABEL, VERDICT_OPTIONS, fmtRunDate, fmtScore, stageLabel } from "@/lib/arena";

export const RANKING_PAGE_SIZE = 50;

const VERDICTS: readonly string[] = VERDICT_OPTIONS.map((o) => o.value);

function intParam(raw: string | null): number | undefined {
  if (!raw) return undefined;
  const n = Number(raw);
  return Number.isInteger(n) && n > 0 ? n : undefined;
}

function Reasons({ reasons }: { reasons: string[] }) {
  if (reasons.length === 0) return <span className="text-muted-foreground">-</span>;
  return (
    <span className="block max-w-xs truncate text-xs" title={reasons.join("\n")}>
      {reasons.join(" ; ")}
    </span>
  );
}

function RankingRow({ item }: { item: ArenaRankingItemOut }) {
  return (
    <TR>
      <TD className="tabular-nums">{item.rank ?? "-"}</TD>
      <TD>
        <Link to={`/arena/agents/${item.genome_id}`} className="font-medium text-primary underline">
          {item.label}
        </Link>
        <div className="text-xs text-muted-foreground">
          {item.pairs.length > 0 ? item.pairs.join(", ") : item.family}
        </div>
      </TD>
      <TD>
        <VerdictBadge verdict={item.verdict} />
      </TD>
      <TD
        className="text-right tabular-nums"
        title={item.score === null ? SIM_PASS_LABEL[item.sim_pass] : undefined}
      >
        {fmtScore(item.score)}
      </TD>
      <TD className="text-right">
        <PctValue value={item.net_return} />
      </TD>
      <TD className="text-right">
        <PctValue value={item.max_drawdown} />
      </TD>
      <TD className="text-right tabular-nums">{item.n_trades ?? "-"}</TD>
      <TD>
        <StageBadge stage={item.stage} />
      </TD>
      <TD>
        <Reasons reasons={item.reasons} />
      </TD>
    </TR>
  );
}

export function ArenaRankingPage() {
  const [params, setParams] = useSearchParams();
  const stage = intParam(params.get("etage"));
  const rawVerdict = params.get("verdict");
  const verdict =
    rawVerdict && VERDICTS.includes(rawVerdict) ? (rawVerdict as ArenaVerdict) : undefined;
  const generation = intParam(params.get("generation"));
  const page = intParam(params.get("page")) ?? 1;
  const offset = (page - 1) * RANKING_PAGE_SIZE;

  const gens = useArenaGenerations(200, 0);
  const ranking = useArenaRanking({
    stage,
    verdict,
    generation,
    limit: RANKING_PAGE_SIZE,
    offset,
  });

  /** Change un filtre et revient a la premiere page. */
  function setFilter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next, { replace: true });
  }

  const data = ranking.data;
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / RANKING_PAGE_SIZE));

  return (
    <ArenaPage
      pageId="arena-ranking"
      title="Classement"
      description="Les agents d'une génération (par défaut la dernière terminée), classés par rang, avec le verdict du juge (promu, en mutation, tué) et ses motifs."
    >
      <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Filtres">
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Génération
          <Select
            aria-label="Génération"
            value={generation ? String(generation) : ""}
            onChange={(e) => setFilter("generation", e.target.value)}
          >
            <option value="">Dernière terminée</option>
            {(gens.data?.items ?? []).map((g) => (
              <option key={g.id} value={String(g.id)}>
                {`Génération ${g.id} (${fmtRunDate(g.run_date)})`}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Étage
          <Select
            aria-label="Étage"
            value={stage ? String(stage) : ""}
            onChange={(e) => setFilter("etage", e.target.value)}
          >
            <option value="">Tous</option>
            {[1, 2, 3].map((s) => (
              <option key={s} value={String(s)}>
                {stageLabel(s)}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Verdict
          <Select
            aria-label="Verdict"
            value={verdict ?? ""}
            onChange={(e) => setFilter("verdict", e.target.value)}
          >
            <option value="">Tous</option>
            {VERDICT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </label>
        {data?.generation_id && (
          <p className="pb-1 text-xs text-muted-foreground">
            Génération {data.generation_id} : {total} agent{total > 1 ? "s" : ""}
          </p>
        )}
      </div>

      {ranking.isPending && <ArenaLoading>Chargement du classement...</ArenaLoading>}
      {ranking.isError && <ErrorState error={ranking.error} />}
      {data && data.generation_id === null && (
        <ArenaEmpty title="Pas encore de classement">{NO_GENERATION_HINT}</ArenaEmpty>
      )}
      {data && data.generation_id !== null && (
        <Card>
          <CardContent className="pt-4">
            {data.items.length === 0 ? (
              <EmptyState>Aucun agent ne correspond à ces filtres.</EmptyState>
            ) : (
              <Table aria-label="Classement des agents">
                <THead>
                  <TR>
                    <TH>Rang</TH>
                    <TH>Agent</TH>
                    <TH>Verdict</TH>
                    <TH className="text-right">Score</TH>
                    <TH className="text-right">Rendement net</TH>
                    <TH className="text-right">Drawdown</TH>
                    <TH className="text-right">Trades</TH>
                    <TH>Étage</TH>
                    <TH>Motifs principaux</TH>
                  </TR>
                </THead>
                <TBody>
                  {data.items.map((item) => (
                    <RankingRow key={item.genome_id} item={item} />
                  ))}
                </TBody>
              </Table>
            )}
            {pages > 1 && (
              <nav
                aria-label="Pagination"
                className="mt-3 flex items-center justify-end gap-2 text-sm"
              >
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setFilter("page", String(page - 1))}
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
                  onClick={() => setFilter("page", String(page + 1))}
                >
                  Suivant
                </Button>
              </nav>
            )}
          </CardContent>
        </Card>
      )}
    </ArenaPage>
  );
}
