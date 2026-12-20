// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link, useSearchParams } from "react-router-dom";
import { useArenaGenerations } from "@/api/arena";
import {
  ArenaEmpty,
  ArenaLoading,
  ArenaPage,
  NO_GENERATION_HINT,
} from "@/components/arena/arena-page";
import { GenerationStatusBadge, VerdictBar } from "@/components/arena/badges";
import { ErrorState } from "@/components/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtDuration, fmtRunRound, fmtScore } from "@/lib/arena";

export const GENERATIONS_PAGE_SIZE = 30;

export function ArenaGenerationsPage() {
  const [params, setParams] = useSearchParams();
  const rawPage = Number(params.get("page"));
  const page = Number.isInteger(rawPage) && rawPage > 0 ? rawPage : 1;
  const gens = useArenaGenerations(GENERATIONS_PAGE_SIZE, (page - 1) * GENERATIONS_PAGE_SIZE);
  const data = gens.data;
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / GENERATIONS_PAGE_SIZE));

  function goTo(p: number) {
    const next = new URLSearchParams(params);
    if (p > 1) next.set("page", String(p));
    else next.delete("page");
    setParams(next, { replace: true });
  }

  return (
    <ArenaPage
      pageId="arena-generations"
      title="Générations"
      description="L'historique des runs nocturnes de l'étage 1 : population, répartition des verdicts, promus et durée. Ouvrez une génération pour voir sa composition, les motifs d'élimination, les témoins et ses fenêtres."
    >
      {gens.isPending && <ArenaLoading>Chargement des générations...</ArenaLoading>}
      {gens.isError && <ErrorState error={gens.error} />}
      {data && data.total === 0 && (
        <ArenaEmpty title="Pas encore de génération">{NO_GENERATION_HINT}</ArenaEmpty>
      )}
      {data && data.total > 0 && (
        <Card>
          <CardContent className="pt-4">
            <Table aria-label="Générations">
              <THead>
                <TR>
                  <TH>Génération</TH>
                  <TH>Date</TH>
                  <TH>Statut</TH>
                  <TH className="text-right">Population</TH>
                  <TH>Verdicts</TH>
                  <TH className="text-right">Promus</TH>
                  <TH className="text-right">Meilleur score</TH>
                  <TH className="text-right">Durée</TH>
                </TR>
              </THead>
              <TBody>
                {data.items.map((g) => (
                  <TR key={g.id}>
                    <TD>
                      <Link
                        to={`/arena/generations/${g.id}`}
                        className="font-medium text-primary underline"
                      >
                        Génération {g.id}
                      </Link>
                    </TD>
                    <TD>{fmtRunRound(g.run_date, g.round_no)}</TD>
                    <TD>
                      <GenerationStatusBadge status={g.status} />
                    </TD>
                    <TD className="text-right tabular-nums">{g.population}</TD>
                    <TD>
                      <VerdictBar gen={g} />
                    </TD>
                    <TD className="text-right tabular-nums">
                      {g.promoted}
                      {g.promoted_to_stage2 > 0 && (
                        <span className="ml-1 text-xs text-muted-foreground">
                          ({g.promoted_to_stage2} à l'étage 2)
                        </span>
                      )}
                    </TD>
                    <TD className="text-right tabular-nums">{fmtScore(g.best_score)}</TD>
                    <TD className="text-right tabular-nums">{fmtDuration(g.durations_s.total)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            {pages > 1 && (
              <nav
                aria-label="Pagination"
                className="mt-3 flex items-center justify-end gap-2 text-sm"
              >
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => goTo(page - 1)}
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
                  onClick={() => goTo(page + 1)}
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
