// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState, type ReactNode } from "react";
import { AlertTriangle, Check, CircleHelp, X } from "lucide-react";
import type { RevolutXOpportunities, RevolutXOpportunity, RevolutXWalletRow } from "@/api/types";
import { OpportunityOrderDialog } from "@/components/opportunity-order-dialog";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/format";
import { Badge } from "@/components/ui/badge";
import { QUANT_LABEL, TIER_LABEL } from "@/lib/revolutx";
import { cn, fmtPct } from "@/lib/utils";

function compactUsd(v: number | null) {
  if (v === null) return "-";
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency: "USD",
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(v);
}

function ScoreBar({ label, value }: { label: string; value: number | null }) {
  const pct = value === null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <div className="grid grid-cols-[7rem_1fr_2.5rem] items-center gap-2 text-xs">
      <span className="text-muted-foreground">{label}</span>
      <span className="h-1.5 rounded-full bg-muted" aria-hidden="true">
        <span className="block h-1.5 rounded-full bg-primary" style={{ width: `${pct}%` }} />
      </span>
      <span className="text-right tabular-nums">{value === null ? "-" : Math.round(value)}</span>
    </div>
  );
}

function CheckIcon({ passed }: { passed: boolean | null }): ReactNode {
  if (passed === true) return <Check className="h-3.5 w-3.5 text-positive" aria-label="passé" />;
  if (passed === false) return <X className="h-3.5 w-3.5 text-negative" aria-label="échoué" />;
  return <CircleHelp className="h-3.5 w-3.5 text-warning" aria-label="inconnu" />;
}

interface OrderContext {
  snapshotId: number | null;
  wallet: RevolutXWalletRow[];
  defaultAmountUsd: number;
}

/** Boutons d'ordre manuel (ADR-026) : achat si tous les filtres passent, vente si detenu. */
function CandidateActions({ o, ctx }: { o: RevolutXOpportunity; ctx: OrderContext }) {
  const [action, setAction] = useState<"buy" | "sell" | null>(null);
  const held = ctx.wallet.find((w) => w.asset === o.asset && w.qty > 0);
  if (ctx.snapshotId === null) return null;
  if (!o.filters_passed && !held) {
    return (
      <p className="text-xs text-muted-foreground">
        Rejetée par un filtre dur : aucun achat possible.
      </p>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      {o.filters_passed && (
        <Button
          size="sm"
          variant="outline"
          onClick={() => setAction("buy")}
          aria-label={`Acheter ${o.asset}`}
        >
          {o.recommended ? "Acheter" : "Acheter quand même"}
        </Button>
      )}
      {held && (
        <Button
          size="sm"
          variant="outline"
          onClick={() => setAction("sell")}
          aria-label={`Vendre ${o.asset}`}
        >
          Vendre ({fmtUsdCompact(held.value_usd)})
        </Button>
      )}
      {action && (
        <OpportunityOrderDialog
          candidate={o}
          action={action}
          snapshotId={ctx.snapshotId}
          defaultAmountUsd={ctx.defaultAmountUsd}
          heldValueUsd={Math.round((held?.value_usd ?? 0) * 100) / 100}
          open
          onClose={() => setAction(null)}
        />
      )}
    </div>
  );
}

function fmtUsdCompact(v: number) {
  return new Intl.NumberFormat("fr-FR", { style: "currency", currency: "USD" }).format(v);
}

function Candidate({ o, ctx }: { o: RevolutXOpportunity; ctx: OrderContext }) {
  return (
    <details
      className="rounded-md border border-border bg-background/40 p-2 text-sm"
      open={o.recommended}
    >
      <summary className="flex cursor-pointer flex-wrap items-center gap-2">
        <span className="font-medium">{o.asset}</span>
        <span className="text-xs text-muted-foreground">{o.name}</span>
        <Badge variant={o.recommended ? "warning" : o.filters_passed ? "secondary" : "outline"}>
          {o.recommended ? "conseillée" : o.filters_passed ? "filtres OK" : "rejetée"}
        </Badge>
        <span className="ml-auto text-xs tabular-nums text-muted-foreground">
          potentiel{" "}
          <span className="font-semibold text-foreground">{Math.round(o.total_score)}</span>/100
          {" · "}cap. {compactUsd(o.market_cap_usd)}
          {o.market_cap_rank !== null && ` (rang ${o.market_cap_rank})`}
          {" · "}vol. 24 h {compactUsd(o.volume_24h_usd)}
        </span>
      </summary>
      <div className="mt-2">
        <CandidateActions o={o} ctx={ctx} />
      </div>
      <div className="mt-2 grid gap-3 md:grid-cols-2">
        <div className="space-y-1">
          <ScoreBar label="Étude de marché" value={o.quant_score} />
          <ScoreBar label="Étude IA des news" value={o.ai_score} />
          <ul className="mt-2 space-y-0.5 text-xs text-muted-foreground">
            {Object.entries(o.quant_components).map(([k, v]) => (
              <li key={k} className="flex justify-between gap-2">
                <span>{QUANT_LABEL[k] ?? k}</span>
                <span className="tabular-nums">{fmtPct(v, 0)}</span>
              </li>
            ))}
          </ul>
          <ul aria-label={`Filtres ${o.asset}`} className="mt-2 space-y-0.5 text-xs">
            {o.checks.map((c) => (
              <li key={c.name} className="flex items-center gap-1.5">
                <CheckIcon passed={c.passed} />
                <span>{c.label}</span>
                <span className="ml-auto text-muted-foreground">{c.value}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-2 text-xs">
          {o.thesis && <p>{o.thesis}</p>}
          {o.catalysts.length > 0 && (
            <div>
              <p className="font-medium">Catalyseurs cités (sources vérifiées)</p>
              <ul className="mt-1 space-y-0.5">
                {o.catalysts.map((c) => (
                  <li key={`${c.source}-${c.fact}`}>
                    {c.fact}{" "}
                    <span className="text-muted-foreground">
                      ({c.source}, {TIER_LABEL[c.tier] ?? c.tier})
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {o.risks.length > 0 && (
            <p>
              <span className="font-medium">Risques : </span>
              {o.risks.join(" ; ")}
            </p>
          )}
          {o.reasons.length > 0 && (
            <ul className="list-disc pl-4 text-muted-foreground">
              {o.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          {o.warnings.map((w) => (
            <p key={w} className="text-warning">
              {w}
            </p>
          ))}
          {o.studied_at === null && (
            <p className="text-muted-foreground">Pas encore d'étude IA pour cet actif.</p>
          )}
        </div>
      </div>
    </details>
  );
}

/** Opportunites speculatives : avertissement, conseils et candidats etudies (ADR-023). */
export function OpportunitiesSection({
  data,
  children,
  snapshotId = null,
  wallet = [],
  walletTotalUsd = 0,
}: {
  data: RevolutXOpportunities | null | undefined;
  children?: ReactNode;
  snapshotId?: number | null;
  wallet?: RevolutXWalletRow[];
  walletTotalUsd?: number;
}) {
  const pocket = data?.pocket;
  return (
    <section
      aria-label="Opportunités spéculatives"
      className="space-y-2 border-t border-border pt-3"
    >
      <h3 className="text-sm font-semibold">Opportunités spéculatives</h3>
      <div
        role="note"
        className="flex gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs"
      >
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
        <p>
          Cryptos peu connues sélectionnées par une étude de marché (momentum, volume, DefiLlama,
          listings, GitHub) et une étude IA des news hiérarchisées par fiabilité. Non backtesté :
          aucune espérance de gain démontrée. Taille réduite ({fmtPct(pocket?.weight ?? 0.02, 0)}{" "}
          chacune, poche totale {fmtPct(pocket?.pocket_max ?? 0.06, 0)}), uniquement de l'argent que
          vous acceptez de perdre.
        </p>
      </div>
      {children}
      {!data ? (
        <EmptyState>
          Étude de marché pas encore disponible (sources en cours de collecte).
        </EmptyState>
      ) : data.candidates.length === 0 ? (
        <EmptyState>Aucun candidat : pas assez de données sur les actifs peu connus.</EmptyState>
      ) : (
        <div className="space-y-2">
          <p className="text-xs text-muted-foreground">
            {data.candidates.filter((c) => c.recommended).length} conseillée(s) sur{" "}
            {data.candidates.length} candidats étudiés · poche occupée{" "}
            {fmtPct(pocket?.held_alt_weight ?? 0, 1)}
          </p>
          {[...data.candidates]
            .sort(
              (a, b) =>
                Number(b.recommended) - Number(a.recommended) ||
                Number(b.filters_passed) - Number(a.filters_passed) ||
                b.total_score - a.total_score,
            )
            .map((o) => (
              <Candidate
                key={o.asset}
                o={o}
                ctx={{
                  snapshotId,
                  wallet,
                  defaultAmountUsd:
                    Math.round((pocket?.weight ?? 0.02) * walletTotalUsd * 100) / 100,
                }}
              />
            ))}
        </div>
      )}
    </section>
  );
}

const SOURCE_VARIANT = {
  ok: "positive",
  info: "secondary",
  warning: "warning",
  missing_key: "warning",
  unavailable: "negative",
} as const;

/** Sources de recherche par ordre de fiabilite, avec leur etat. */
export function SourcesList({ sources }: { sources: RevolutXOpportunities["sources"] }) {
  return (
    <ul className="space-y-1.5 text-sm">
      {sources.map((s) => (
        <li key={s.id} className="flex flex-wrap items-center gap-2">
          <Badge variant={SOURCE_VARIANT[s.status]}>
            {s.status === "missing_key" ? "clé absente" : s.status}
          </Badge>
          <span className="font-medium">{s.label}</span>
          <span className={cn("text-xs text-muted-foreground")}>
            {TIER_LABEL[s.tier] ?? s.tier} · {s.detail}
          </span>
        </li>
      ))}
    </ul>
  );
}
