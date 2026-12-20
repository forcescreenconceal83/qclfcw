// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
/** Couleurs du theme Maz CryptoBot pour les graphiques SVG (Recharts n'interprete pas var()).
 * Doit rester aligne avec les tokens de src/index.css. */
export const THEME = {
  background: "#0a1122",
  card: "#111a2e",
  muted: "#18233a",
  border: "#22304a",
  mutedForeground: "#94a3b8",
  primary: "#2ee59d",
  accent: "#f7931a",
  info: "#60a5fa",
  positive: "#4ade80",
  negative: "#f87171",
} as const;

/** Series categorielles : vert du logo, bleu, orange Bitcoin, violet. */
export const SERIES_COLORS = [THEME.primary, THEME.info, THEME.accent, "#a78bfa"] as const;
