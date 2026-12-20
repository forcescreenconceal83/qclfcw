// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fmtPct } from "@/lib/utils";

export function signClass(v: number | null | undefined): string {
  if (v === null || v === undefined || v === 0) return "text-foreground";
  return v > 0 ? "text-positive" : "text-negative";
}

export function fmtNum(v: number | null | undefined, digits = 4): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits }).format(v);
}

const PCT_KEY = /annualized|threshold|drag|rate|pct|fraction/i;

/** Formate une valeur scalaire d'input : pourcentages pour les cles de taux, nombres sinon. */
export function fmtInputValue(key: string, value: unknown): string {
  if (value === null || value === undefined) return "-";
  if (typeof value === "number") {
    return PCT_KEY.test(key) && Math.abs(value) < 10 ? fmtPct(value) : fmtNum(value, 6);
  }
  if (typeof value === "boolean") return value ? "oui" : "non";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}
