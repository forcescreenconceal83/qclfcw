// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { Health } from "@/api/types";
import { Badge } from "@/components/ui/badge";

export function BackendStatus({
  health,
  error,
  loading,
}: {
  health?: Health;
  error: boolean;
  loading: boolean;
}) {
  if (loading) return <Badge variant="secondary">backend : ...</Badge>;
  if (error || !health) return <Badge variant="negative">backend : hors ligne</Badge>;
  return (
    <div className="flex gap-2">
      <Badge variant={health.status === "ok" ? "positive" : "warning"}>
        backend : {health.status}
      </Badge>
      <Badge variant={health.mode === "live" ? "negative" : "outline"}>{health.mode}</Badge>
    </div>
  );
}
