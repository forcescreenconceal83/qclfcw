// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { usePnlDaily, usePortfolio } from "@/api/hooks";
import { Term } from "@/components/term";
import { PageHeader } from "@/components/page-header";
import { EnginesTable } from "@/components/engines-table";
import { EquityChart } from "@/components/equity-chart";
import { ErrorState, KpiTile, PctValue, PnlValue } from "@/components/format";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { fmtPct, fmtUsd } from "@/lib/utils";

const DASHBOARD_TABS = ["equity", "moteurs"] as const;

export function DashboardPage() {
  const portfolio = usePortfolio();
  const pnl = usePnlDaily({ days: 365 });
  const [tab, setTab] = useTabParam(DASHBOARD_TABS, "equity");

  if (portfolio.isPending) {
    return <p className="text-sm text-muted-foreground">Chargement du portefeuille...</p>;
  }
  if (portfolio.isError) return <ErrorState error={portfolio.error} />;
  const p = portfolio.data;
  const pnlTotalPct = p.total_initial_usd > 0 ? p.pnl_total / p.total_initial_usd : null;
  const exposurePct = p.total_equity_usd > 0 ? p.exposure_usd / p.total_equity_usd : null;

  return (
    <div className="space-y-4">
      <PageHeader pageId="dashboard" />

      <section
        aria-label="Indicateurs"
        className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"
      >
        <KpiTile
          label={<Term id="equity">Equity totale</Term>}
          value={fmtUsd(p.total_equity_usd)}
          sub={`Capital initial ${fmtUsd(p.total_initial_usd)}`}
        />
        <KpiTile
          label={<Term id="pnl">PnL total</Term>}
          value={<PnlValue value={p.pnl_total} />}
          sub={<PctValue value={pnlTotalPct} />}
        />
        <KpiTile label="PnL jour" value={<PnlValue value={p.pnl_day} />} />
        <KpiTile label="PnL semaine" value={<PnlValue value={p.pnl_week} />} />
        <KpiTile label="PnL mois" value={<PnlValue value={p.pnl_month} />} />
        <KpiTile
          label={<Term id="exposure">Exposition</Term>}
          value={fmtUsd(p.exposure_usd)}
          sub={exposurePct !== null ? `${fmtPct(exposurePct, 1)} de l'equity` : undefined}
        />
        <KpiTile
          label={<Term id="liq_distance">Distance de liquidation min</Term>}
          value={
            <span
              className={
                p.min_liq_distance !== null && p.min_liq_distance < 0.15 ? "text-warning" : ""
              }
            >
              {fmtPct(p.min_liq_distance, 1)}
            </span>
          }
        />
        <KpiTile
          label={<Term id="btc_hold">BTC hold PnL</Term>}
          value={<PnlValue value={p.btc_hold_pnl} />}
          sub="Référence buy and hold"
        />
      </section>

      <Tabs
        label="Sections du dashboard"
        value={tab}
        onChange={setTab}
        items={[
          { id: "equity", label: "Equity" },
          { id: "moteurs", label: "Moteurs", count: p.engines.length },
        ]}
      >
        {tab === "equity" && (
          <Card>
            <CardHeader>
              <CardTitle>Equity par moteur vs BTC hold</CardTitle>
            </CardHeader>
            <CardContent>
              {pnl.isPending && <p className="text-sm text-muted-foreground">Chargement...</p>}
              {pnl.isError && <ErrorState error={pnl.error} />}
              {pnl.data && <EquityChart rows={pnl.data} />}
            </CardContent>
          </Card>
        )}
        {tab === "moteurs" && (
          <Card>
            <CardHeader>
              <CardTitle>Moteurs</CardTitle>
            </CardHeader>
            <CardContent className="px-0">
              <EnginesTable engines={p.engines} />
            </CardContent>
          </Card>
        )}
      </Tabs>
    </div>
  );
}
