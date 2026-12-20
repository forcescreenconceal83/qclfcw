// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useEffect, useMemo, useState } from "react";
import { useRevolutXExecute, useRevolutXPreview } from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { RevolutXOpportunity } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EXECUTION_PRESETS, clampPct, scaledAmount } from "@/lib/revolutx";
import { cn, fmtUsd } from "@/lib/utils";

type OrderType = "market" | "limit";

const TYPES: { id: OrderType; label: string; hint: string }[] = [
  { id: "market", label: "Au marché", hint: "exécution immédiate, frais 0,09 %" },
  { id: "limit", label: "Limite (maker)", hint: "0 % de frais, peut ne pas s'exécuter" },
];

function newIntentId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/**
 * Ordre manuel sur une opportunite speculative (ADR-026) : la decision est humaine.
 * Achat : montant saisi (pre-rempli avec la taille de la regle). Vente : part de la position.
 * Une fenetre = une intention : un double clic ne peut pas envoyer deux ordres.
 */
export function OpportunityOrderDialog({
  candidate,
  action,
  snapshotId,
  defaultAmountUsd,
  heldValueUsd,
  open,
  onClose,
}: {
  candidate: RevolutXOpportunity;
  action: "buy" | "sell";
  snapshotId: number;
  defaultAmountUsd: number;
  heldValueUsd: number;
  open: boolean;
  onClose: () => void;
}) {
  const asset = candidate.asset;
  const intentId = useMemo(() => newIntentId(), []);
  const [orderType, setOrderType] = useState<OrderType>("market");
  const [amountText, setAmountText] = useState(defaultAmountUsd.toFixed(2));
  const [pct, setPct] = useState(100);
  const [ticker, setTicker] = useState("");
  const amountInput = Number(amountText.replace(",", "."));
  const amount =
    action === "buy" ? Math.round(amountInput * 100) / 100 : scaledAmount(heldValueUsd, pct);
  // previsualisation stabilisee (evite un appel par frappe)
  const [previewKey, setPreviewKey] = useState({ amount, pct });
  useEffect(() => {
    const t = setTimeout(() => setPreviewKey({ amount, pct }), 300);
    return () => clearTimeout(t);
  }, [amount, pct]);

  const preview = useRevolutXPreview();
  const execute = useRevolutXExecute();
  const { mutate: runPreview, reset: resetPreview } = preview;
  const { reset: resetExecute } = execute;

  useEffect(() => {
    if (!open) return;
    resetExecute();
    runPreview({
      snapshot_id: snapshotId,
      action,
      asset,
      order_type: orderType,
      fraction: action === "sell" ? previewKey.pct / 100 : 1,
      source: "manual_opportunity",
      amount_usd: action === "buy" ? previewKey.amount : undefined,
      intent_id: intentId,
    });
  }, [open, orderType, previewKey, snapshotId, action, asset, intentId, runPreview, resetExecute]);

  const close = () => {
    resetPreview();
    onClose();
  };
  const plan = preview.data;
  const upToDate =
    plan !== undefined &&
    (action === "sell" ? Math.round(plan.fraction * 100) === pct : previewKey.amount === amount);
  const tickerOk = ticker.trim().toUpperCase() === asset.toUpperCase();
  const canSend = Boolean(
    upToDate &&
    plan?.allowed &&
    !plan.already_sent &&
    tickerOk &&
    !execute.isSuccess &&
    !preview.isPending,
  );
  const size = plan?.base_size
    ? `${plan.base_size} ${asset}`
    : plan?.quote_size
      ? `${plan.quote_size} ${plan.symbol?.split("/")[1] ?? ""}`
      : "-";
  const verb = action === "sell" ? "Vendre" : "Acheter";

  return (
    <Dialog open={open} onClose={close} title={`${verb} ${fmtUsd(amount)} de ${asset} (manuel)`}>
      <div className="space-y-3 text-sm">
        <p className="rounded-md border border-negative/40 bg-negative/10 px-3 py-2 text-xs">
          Ordre réel sur votre compte Revolut X, décidé par vous hors du conseil des règles.
          {action === "buy" &&
            ` Potentiel ${Math.round(candidate.total_score)} / 100. Non backtesté : uniquement de l'argent que vous acceptez de perdre.`}
        </p>

        {action === "buy" ? (
          <label className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-muted-foreground">Montant (USD)</span>
            <input
              type="number"
              min={0}
              step="0.01"
              inputMode="decimal"
              value={amountText}
              onChange={(e) => setAmountText(e.target.value)}
              aria-label="Montant de l'achat en USD"
              className="w-32 rounded-md border border-border bg-background px-2 py-1 text-right tabular-nums"
            />
            <span className="text-xs text-muted-foreground">
              taille de la règle : {fmtUsd(defaultAmountUsd)} · borné par le cash, le minimum de la
              paire et les plafonds de Configuration
            </span>
          </label>
        ) : (
          <fieldset className="space-y-2">
            <legend className="text-xs text-muted-foreground">
              Part de la position à vendre : <span className="text-foreground">{pct} %</span> soit{" "}
              {fmtUsd(amount)} sur {fmtUsd(heldValueUsd)}
            </legend>
            <div className="flex flex-wrap gap-2">
              {EXECUTION_PRESETS.map((p) => (
                <Button
                  key={p}
                  type="button"
                  size="sm"
                  variant={pct === p ? "default" : "outline"}
                  aria-pressed={pct === p}
                  onClick={() => setPct(clampPct(p))}
                >
                  {p} %
                </Button>
              ))}
            </div>
          </fieldset>
        )}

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
        {plan && plan.symbol && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
            <dt className="text-muted-foreground">Paire</dt>
            <dd>{plan.symbol}</dd>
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
        {plan && plan.warnings.length > 0 && (
          <ul aria-label="Avertissements" className="space-y-1 text-xs text-warning">
            {plan.warnings.map((w) => (
              <li key={w}>! {w}</li>
            ))}
          </ul>
        )}
        {plan && plan.blockers.length > 0 && (
          <ul aria-label="Blocages" className="space-y-1 text-xs text-negative">
            {plan.blockers.map((b) => (
              <li key={b}>✗ {b}</li>
            ))}
          </ul>
        )}
        {plan?.already_sent && <p className="text-xs text-warning">Cet ordre a déjà été envoyé.</p>}

        <label className="block space-y-1">
          <span className="text-xs text-muted-foreground">
            Recopier le ticker <span className="font-mono text-foreground">{asset}</span> pour
            confirmer
          </span>
          <input
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            aria-label="Ticker à recopier"
            autoComplete="off"
            className="w-32 rounded-md border border-border bg-background px-2 py-1 font-mono uppercase"
          />
        </label>

        {execute.isError && (
          <p role="alert" className="text-xs text-negative">
            {apiErrorMessage(execute.error)}
          </p>
        )}
        {execute.data && (
          <p role="status" className="text-xs text-positive">
            Ordre envoyé ({execute.data.state}), identifiant {execute.data.venue_order_id}.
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
                action,
                asset,
                order_type: orderType,
                fraction: action === "sell" ? pct / 100 : 1,
                source: "manual_opportunity",
                amount_usd: action === "buy" ? amount : undefined,
                intent_id: intentId,
                confirm_amount_usd: amount,
                confirm_asset: ticker.trim(),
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
