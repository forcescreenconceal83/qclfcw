// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { BadgeProps } from "@/components/ui/badge";
import type { CandidateStatus, FilterCheck, LlmSubscoreKey } from "@/api/types";
import { fmtNum } from "@/lib/format";

export const STATUS_LABEL: Record<CandidateStatus, string> = {
  sourced: "sourcé",
  rejected: "rejeté",
  filtered: "filtré",
  scored: "scoré",
  pending_approval: "en attente",
  approved: "approuvé",
  expired: "expiré",
  entered: "en position",
  closed: "clôturé",
};

export const STATUS_VARIANT: Record<CandidateStatus, BadgeProps["variant"]> = {
  sourced: "outline",
  rejected: "negative",
  filtered: "secondary",
  scored: "secondary",
  pending_approval: "warning",
  approved: "positive",
  expired: "secondary",
  entered: "positive",
  closed: "outline",
};

/** Etapes principales du pipeline, dans l'ordre d'affichage. */
export const PIPELINE_STAGES: { status: CandidateStatus; label: string }[] = [
  { status: "sourced", label: "Sourcés" },
  { status: "filtered", label: "Filtrés" },
  { status: "scored", label: "Scorés" },
  { status: "pending_approval", label: "En attente d'approbation" },
  { status: "approved", label: "Approuvés" },
  { status: "entered", label: "En position" },
];

export const SIDE_STAGES: { status: CandidateStatus; label: string }[] = [
  { status: "rejected", label: "Rejetés" },
  { status: "expired", label: "Expirés" },
  { status: "closed", label: "Clôturés" },
];

export const ALL_STATUSES = [...PIPELINE_STAGES, ...SIDE_STAGES];

export const SUBSCORES: { key: LlmSubscoreKey; label: string }[] = [
  { key: "team", label: "Équipe" },
  { key: "backers", label: "Soutiens" },
  { key: "utility", label: "Utilité" },
  { key: "traction", label: "Traction" },
  { key: "news_coherence", label: "Cohérence des news" },
  { key: "shill_signals", label: "Signaux de shill" },
];

export function fmtCheckValue(v: number | boolean | null, unit: string): string {
  if (v === null || v === undefined) return "-";
  if (typeof v === "boolean") return v ? "oui" : "non";
  const n = unit === "%" ? `${fmtNum(v, 2)} %` : fmtNum(v, 2);
  return unit && unit !== "%" ? `${n} ${unit}` : n;
}

export function checkTitle(c: FilterCheck): string {
  return `${c.label} : ${fmtCheckValue(c.value, c.unit)} (seuil ${fmtCheckValue(c.threshold, c.unit)})`;
}

/** Duree en heures -> "3 h", "2 j 4 h". */
export function fmtHours(h: number | null | undefined): string {
  if (h === null || h === undefined || !Number.isFinite(h)) return "-";
  if (h < 1) return `${Math.round(h * 60)} min`;
  if (h < 48) return `${Math.floor(h)} h`;
  const days = Math.floor(h / 24);
  const rest = Math.floor(h - days * 24);
  return rest > 0 ? `${days} j ${rest} h` : `${days} j`;
}

/** Compte a rebours jusqu'a une date ISO ; "expiré" si depassee. */
export function fmtCountdown(iso: string | null, now: number): string {
  if (!iso) return "-";
  const ms = new Date(iso).getTime() - now;
  if (!Number.isFinite(ms)) return "-";
  if (ms <= 0) return "expiré";
  const totalMin = Math.floor(ms / 60_000);
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  if (h >= 48) return fmtHours(h);
  return h > 0 ? `${h} h ${m.toString().padStart(2, "0")} min` : `${m} min`;
}

export function fmtCompactUsd(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "-";
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency: "USD",
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(v);
}
