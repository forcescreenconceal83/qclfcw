// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function PlaceholderPage({
  title,
  notFound = false,
}: {
  title: string;
  notFound?: boolean;
}) {
  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">{title}</h2>
      <Card>
        <CardHeader>
          <CardTitle>{notFound ? "Erreur" : "Section en construction"}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            {notFound ? "Cette page n'existe pas." : "Bientôt disponible."}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
