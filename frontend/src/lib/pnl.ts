// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
const MS_PER_DAY = 86_400_000;
const DAYS_PER_YEAR = 365;

/** Duree de detention en jours (fraction), bornee a un minimum positif. */
export function holdingDays(openedAt: string, closedAt: string | null, now: Date = new Date()) {
  const start = new Date(openedAt).getTime();
  const end = closedAt ? new Date(closedAt).getTime() : now.getTime();
  if (!Number.isFinite(start) || !Number.isFinite(end)) return null;
  return Math.max((end - start) / MS_PER_DAY, 0);
}

/**
 * Rendement net annualise realise : (pnl_net / notional) ramene a l'annee
 * sur la duree de detention. Retourne null si non calculable.
 */
export function realizedAnnualized(
  pnlNet: number,
  notionalUsd: number,
  openedAt: string,
  closedAt: string | null,
  now: Date = new Date(),
): number | null {
  const days = holdingDays(openedAt, closedAt, now);
  if (days === null || days <= 0 || notionalUsd <= 0) return null;
  return (pnlNet / notionalUsd) * (DAYS_PER_YEAR / days);
}

export function fmtDays(days: number | null): string {
  if (days === null) return "-";
  if (days < 1) return `${Math.round(days * 24)} h`;
  return `${days.toFixed(1)} j`;
}
