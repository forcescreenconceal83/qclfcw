// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { PositionInputs } from "@/api/types";
import { fmtInputValue } from "@/lib/format";

const HIDDEN_KEYS = new Set(["rule", "reason", "metrics", "params"]);

function KeyValueTable({ entries, label }: { entries: [string, unknown][]; label: string }) {
  if (entries.length === 0) return null;
  return (
    <table className="w-full text-sm" aria-label={label}>
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k} className="border-b border-border last:border-0">
            <th scope="row" className="py-1 pr-3 text-left font-normal text-muted-foreground">
              {k}
            </th>
            <td className="py-1 text-right font-mono tabular-nums">{fmtInputValue(k, v)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Rendu lisible des inputs de decision quand aucune explication LLM n'est disponible. */
export function InputsView({ inputs }: { inputs: PositionInputs }) {
  const metrics = Object.entries(inputs.metrics ?? {});
  const params = inputs.params;
  const extras = Object.entries(inputs).filter(
    ([k, v]) => !HIDDEN_KEYS.has(k) && (typeof v !== "object" || v === null),
  );
  const arrays = Object.entries(inputs).filter(([k, v]) => !HIDDEN_KEYS.has(k) && Array.isArray(v));
  const hasAnything = inputs.rule || inputs.reason || metrics.length > 0 || extras.length > 0;
  if (!hasAnything) {
    return <p className="text-sm text-muted-foreground">Aucun input enregistré.</p>;
  }

  return (
    <div className="space-y-3 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        {inputs.rule && (
          <>
            <dt className="text-muted-foreground">Règle</dt>
            <dd className="font-mono">{inputs.rule}</dd>
          </>
        )}
        {inputs.reason && (
          <>
            <dt className="text-muted-foreground">Raison</dt>
            <dd className="font-mono">{inputs.reason}</dd>
          </>
        )}
      </dl>
      {metrics.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-medium text-muted-foreground uppercase">Métriques</h4>
          <KeyValueTable entries={metrics} label="Métriques de décision" />
        </div>
      )}
      {extras.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-medium text-muted-foreground uppercase">Contexte</h4>
          <KeyValueTable entries={extras} label="Contexte de décision" />
        </div>
      )}
      {params && (
        <details className="rounded-md border border-border bg-muted/40 p-2">
          <summary className="cursor-pointer text-xs text-muted-foreground">
            Paramètres de stratégie
          </summary>
          <pre className="mt-2 overflow-x-auto text-xs">{JSON.stringify(params, null, 2)}</pre>
        </details>
      )}
      {arrays.map(([k, v]) => (
        <details key={k} className="rounded-md border border-border bg-muted/40 p-2">
          <summary className="cursor-pointer text-xs text-muted-foreground">{k}</summary>
          <pre className="mt-2 overflow-x-auto text-xs">{JSON.stringify(v, null, 2)}</pre>
        </details>
      ))}
    </div>
  );
}
