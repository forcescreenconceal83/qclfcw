// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import type { ReactNode } from "react";
import { Hourglass } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";

/** Gabarit commun des pages de l'arene : titre, role de la page, contenu. */
export function ArenaPage({
  pageId,
  title,
  description,
  actions,
  children,
}: {
  pageId: string;
  title: string;
  description: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <PageHeader pageId={pageId} title={title} actions={actions} />
        <p className="max-w-3xl text-sm text-muted-foreground">{description}</p>
      </div>
      {children}
    </div>
  );
}

/** Etat vide d'une page (contenu a venir ou aucune generation). */
export function ArenaEmpty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="border-dashed">
      <CardContent className="flex flex-col items-center gap-2 px-6 py-10 text-center">
        <Hourglass className="h-6 w-6 text-muted-foreground" aria-hidden="true" />
        <p className="text-sm font-medium">{title}</p>
        <p className="max-w-md text-sm text-muted-foreground">{children}</p>
      </CardContent>
    </Card>
  );
}

/** Etat de chargement commun des pages de l'arene. */
export function ArenaLoading({ children }: { children: ReactNode }) {
  return (
    <p role="status" className="py-6 text-center text-sm text-muted-foreground">
      {children}
    </p>
  );
}

/** Message commun quand aucune generation n'existe encore. */
export const NO_GENERATION_HINT =
  "Aucune génération pour l'instant : lancez la génération du jour depuis la vue d'ensemble ou attendez le run nocturne. Si rien n'apparaît, le backend du conteneur n'a peut-être pas encore numpy ou vectorbt (image à reconstruire).";
