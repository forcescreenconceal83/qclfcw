// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useEffect, useState } from "react";
import { useRevolutXExecute, useRevolutXPreview } from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { RevolutXRecommendation } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EXECUTION_PRESETS, clampPct, recommendationTitle, scaledAmount } from "@/lib/revolutx";
import { cn, fmtUsd } from "@/lib/utils";

type OrderType = "market" | "limit";

const TYPES: { id: OrderType; label: string; hint: string }[] = [
  { id: "market", label: "Au marché", hint: "exécution immédiate, frais 0,09 %" },
  {
    id: "limit",
    label: "Limite (maker)",
    hint: "au meilleur prix du carnet, 0 % de frais, peut ne pas s'exécuter",
  },
];

/** Previsualisation puis envoi d'un ordre reel Revolut X pour une recommandation (ADR-021). */
export function ExecuteDialog({
  rec,
  snapshotId,
  open,
  onClose,
}: {
  rec: RevolutXRecommendation;
  snapshotId: number;
  open: boolean;
  onClose: () => void;
}) {
  const [orderType, setOrderType] = useState<OrderType>("market");
  const [pct, setPct] = useState(100);
  // previsualisation au pourcentage stabilise (evite un appel par cran du curseur)
  const [previewPct, setPreviewPct] = useState(100);
  useEffect(() => {
    const t = setTimeout(() => setPreviewPct(pct), 250);
    return () => clearTimeout(t);
  }, [pct]);
  const amount = scaledAmount(rec.amount_usd, pct);
  const preview = useRevolutXPreview();
  const execute = useRevolutXExecute();
  const { mutate: runPreview, reset: resetPreview } = preview;
  const { reset: resetExecute } = execute;

  useEffect(() => {
    if (!open) return;
    resetExecute();
    runPreview({
      snapshot_id: snapshotId,
      action: rec.action,
      asset: rec.asset,
      order_type: orderType,
      fraction: previewPct / 100,
    });
  }, [open, orderType, previewPct, snapshotId, rec.action, rec.asset, runPreview, resetExecute]);

  const close = () => {
    resetPreview();
    onClose();
  };
  const plan = preview.data;
  const size = plan?.base_size
    ? `${plan.base_size} ${rec.asset}`
    : plan?.quote_size
      ? `${plan.quote_size} ${plan.symbol?.split("/")[1] ?? ""}`
      : "-";
  const upToDate = plan !== undefined && Math.round(plan.fraction * 100) === pct;
  const canSend = Boolean(
    upToDate && plan?.allowed && !plan.already_sent && !execute.isSuccess && !preview.isPending,
  );

  return (
    <Dialog
      open={open}
      onClose={close}
      title={`Exécuter : ${recommendationTitle({ ...rec, amount_usd: amount })}`}
    >
      <div className="space-y-3 text-sm">
        <p className="rounded-md border border-negative/40 bg-negative/10 px-3 py-2 text-xs">
          Ordre réel sur votre compte Revolut X. La plateforme recalcule l'ordre, vérifie soldes,
          prix et plafonds, puis l'envoie une seule fois.
        </p>

        <fieldset className="space-y-2">
          <legend className="text-xs text-muted-foreground">
            Part de la recommandation à exécuter :{" "}
            <span className="font-medium text-foreground">{pct} %</span> soit {fmtUsd(amount)} sur{" "}
            {fmtUsd(rec.amount_usd)}
          </legend>
          <div className="flex flex-wrap items-center gap-2">
            {EXECUTION_PRESETS.map((p) => (
              <Button
                key={p}
                type="button"
                size="sm"
                variant={pct === p ? "default" : "outline"}
                aria-pressed={pct === p}
                onClick={() => setPct(p)}
              >
                {p} %
              </Button>
            ))}
            <input
              type="range"
              min={1}
              max={100}
              step={1}
              value={pct}
              aria-label="Pourcentage d'exécution"
              onChange={(ev) => setPct(clampPct(Number(ev.target.value)))}
              className="min-w-32 flex-1 accent-primary"
            />
            <input
              type="number"
              min={1}
              max={100}
              value={pct}
              aria-label="Pourcentage d'exécution (valeur)"
              onChange={(ev) => setPct(clampPct(Number(ev.target.value)))}
              className="w-16 rounded-md border border-border bg-background px-2 py-1 text-right text-sm tabular-nums"
            />
          </div>
          {pct < 100 && (
            <p className="text-xs text-muted-foreground">
              Le reste ({fmtUsd(rec.amount_usd - amount)}) sera de nouveau proposé au prochain
              calcul si les règles le demandent toujours.
            </p>
          )}
        </fieldset>

        <div role="radiogroup" aria-label="Type d'ordre" className="grid gap-2 sm:grid-cols-2">
          {TYPES.map((t) => (
            <button
              key={t.id}
              type="button"
              role="radio"
              aria-checked={orderType === t.id}
              onClick={() => setOrderType(t.id)}
              className={cn(
                "rounded-md border px-3 py-2 text-left",
                orderType === t.id ? "border-primary bg-primary/10" : "border-border",
              )}
            >
              <span className="block font-medium">{t.label}</span>
              <span className="block text-xs text-muted-foreground">{t.hint}</span>
            </button>
          ))}
        </div>

        {preview.isPending && <p className="text-muted-foreground">Vérification...</p>}
        {preview.isError && (
          <p role="alert" className="text-negative">
            {apiErrorMessage(preview.error)}
          </p>
        )}
        {plan && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
            <dt className="text-muted-foreground">Paire</dt>
            <dd>{plan.symbol ?? "-"}</dd>
            <dt className="text-muted-foreground">Sens</dt>
            <dd>{plan.side === "sell" ? "vente" : "achat"}</dd>
            <dt className="text-muted-foreground">Taille envoyée</dt>
            <dd className="tabular-nums">{size}</dd>
            {plan.price && (
              <>
                <dt className="text-muted-foreground">Prix limite</dt>
                <dd className="tabular-nums">{plan.price}</dd>
              </>
            )}
            <dt className="text-muted-foreground">Montant estimé</dt>
            <dd className="tabular-nums">{fmtUsd(plan.est_amount_usd)}</dd>
            <dt className="text-muted-foreground">Frais estimés</dt>
            <dd className="tabular-nums">{fmtUsd(plan.est_fee_usd)}</dd>
          </dl>
        )}
        {plan && plan.blockers.length > 0 && (
          <ul aria-label="Blocages" className="space-y-1 text-xs text-negative">
            {plan.blockers.map((b) => (
              <li key={b}>✗ {b}</li>
            ))}
          </ul>
        )}
        {plan?.already_sent && (
          <p className="text-xs text-warning">Cette recommandation a déjà été envoyée.</p>
        )}
        {plan?.allowed && !plan.already_sent && !execute.isSuccess && (
          <p className="text-xs text-positive">✓ Tous les contrôles passent.</p>
        )}
        {execute.isError && (
          <p role="alert" className="text-xs text-negative">
            {apiErrorMessage(execute.error)}
          </p>
        )}
        {execute.data && (
          <p role="status" className="text-xs text-positive">
            Ordre envoyé ({execute.data.state}), identifiant {execute.data.venue_order_id}. Le
            wallet et les conseils se recalculent.
          </p>
        )}

        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <Button variant="outline" size="sm" onClick={close}>
            {execute.isSuccess ? "Fermer" : "Annuler"}
          </Button>
          <Button
            variant="destructive"
            size="sm"
            disabled={!canSend || execute.isPending}
            onClick={() =>
              execute.mutate({
                snapshot_id: snapshotId,
                action: rec.action,
                asset: rec.asset,
                order_type: orderType,
                fraction: pct / 100,
                confirm_amount_usd: amount,
              })
            }
          >
            {execute.isPending ? "Envoi..." : `Confirmer l'ordre réel (${fmtUsd(amount)})`}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
