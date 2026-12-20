// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { useRevolutXOverview, useRevolutXRefresh } from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { RevolutXPayload } from "@/api/types";
import { EmptyState, ErrorState } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { fmtQty } from "@/lib/revolutx";
import { cn, fmtDate, fmtPct, fmtUsd } from "@/lib/utils";

function fmtCash(qty: number, currency: string) {
  try {
    return new Intl.NumberFormat("fr-FR", { style: "currency", currency }).format(qty);
  } catch {
    // devise hors ISO 4217 (stablecoin) : montant brut suivi du code
    return `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(qty)} ${currency}`;
  }
}

/** Cash par devise (euros, dollars...) avec sa contre-valeur en USD. */
export function CashBalances({ payload }: { payload: RevolutXPayload }) {
  if (payload.cash.length === 0) return <EmptyState>Aucun cash.</EmptyState>;
  return (
    <ul className="grid gap-2 sm:grid-cols-2" aria-label="Cash par devise">
      {payload.cash.map((c) => (
        <li key={c.currency} className="rounded-md border border-border bg-background/40 p-3">
          <div className="text-xs text-muted-foreground">Cash {c.currency}</div>
          <div className="mt-1 text-lg font-semibold tabular-nums">
            {fmtCash(c.qty, c.currency)}
          </div>
          <div className="text-xs text-muted-foreground">soit {fmtUsd(c.value_usd)}</div>
        </li>
      ))}
    </ul>
  );
}

/** Avoirs spot : quantite, prix, valeur et poids. Aucun profit ni avis (ADR-025). */
export function SpotHoldings({ payload }: { payload: RevolutXPayload }) {
  if (payload.wallet.length === 0) return <EmptyState>Aucun avoir crypto.</EmptyState>;
  const total = payload.summary.total_value_usd || 1;
  return (
    <Table>
      <THead>
        <TR>
          <TH>Actif</TH>
          <TH className="text-right">Quantité</TH>
          <TH className="text-right">Prix</TH>
          <TH className="text-right">Valeur</TH>
          <TH className="text-right">Poids</TH>
        </TR>
      </THead>
      <TBody>
        {[...payload.wallet]
          .sort((a, b) => b.value_usd - a.value_usd)
          .map((w) => (
            <TR key={w.asset}>
              <TD className="font-medium">{w.asset}</TD>
              <TD className="text-right tabular-nums">
                {fmtQty(w.qty)}
                {w.staked_qty > 0 && (
                  <span className="block text-xs text-muted-foreground">
                    dont {fmtQty(w.staked_qty)} staké
                  </span>
                )}
              </TD>
              <TD className="text-right tabular-nums">
                {fmtUsd(w.price_usd, w.price_usd < 1 ? 6 : 2)}
              </TD>
              <TD className="text-right tabular-nums">{fmtUsd(w.value_usd)}</TD>
              <TD className="text-right tabular-nums">{fmtPct(w.value_usd / total, 1)}</TD>
            </TR>
          ))}
      </TBody>
    </Table>
  );
}

function WalletContent() {
  const overview = useRevolutXOverview();
  const refresh = useRevolutXRefresh();
  const payload = overview.data?.payload ?? null;

  if (overview.isPending) return <p className="text-sm text-muted-foreground">Chargement...</p>;
  if (overview.isError) return <ErrorState error={overview.error} />;
  if (!overview.data?.configured) {
    return (
      <p className="text-sm">
        Compte Revolut X non configuré. Renseigner la clé dans{" "}
        <Link to="/configuration" className="text-primary underline">
          Configuration
        </Link>
        .
      </p>
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge variant="outline">compte réel</Badge>
        {overview.data.generated_at && (
          <span>Calculé le {fmtDate(overview.data.generated_at)}</span>
        )}
        <Button
          size="sm"
          variant="outline"
          className="ml-auto"
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", refresh.isPending && "animate-spin")}
            aria-hidden="true"
          />
          {refresh.isPending ? "Calcul..." : "Actualiser"}
        </Button>
      </div>
      {refresh.isError && (
        <p role="alert" className="text-sm text-negative">
          Erreur : {apiErrorMessage(refresh.error)}
        </p>
      )}
      {!payload ? (
        <EmptyState>Aucun calcul pour l'instant : cliquer sur Actualiser.</EmptyState>
      ) : (
        <>
          <div className="grid grid-cols-3 gap-3" aria-label="Valeur du wallet">
            <div>
              <div className="text-xs text-muted-foreground">Valeur totale</div>
              <div className="mt-1 text-lg font-semibold tabular-nums">
                {fmtUsd(payload.summary.total_value_usd)}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">Crypto</div>
              <div className="mt-1 text-lg font-semibold tabular-nums">
                {fmtUsd(payload.summary.invested_usd)}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">Cash</div>
              <div className="mt-1 text-lg font-semibold tabular-nums">
                {fmtUsd(payload.summary.cash_total_usd)}
              </div>
            </div>
          </div>
          <section aria-label="Cash" className="space-y-2">
            <h3 className="text-sm font-semibold">Cash</h3>
            <CashBalances payload={payload} />
          </section>
          <section aria-label="Avoirs spot" className="space-y-2">
            <h3 className="text-sm font-semibold">Avoirs spot</h3>
            <div className="overflow-x-auto">
              <SpotHoldings payload={payload} />
            </div>
            {payload.unpriced_balances.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Sans cotation sur Revolut X (non valorisés) : {payload.unpriced_balances.join(", ")}
              </p>
            )}
          </section>
        </>
      )}
    </div>
  );
}

/** Wallet Revolut X ouvert depuis la barre du haut, sur toutes les pages. Lecture seule. */
export function WalletDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Wallet Revolut X" className="max-w-3xl">
      <WalletContent />
    </Dialog>
  );
}
