// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState, type ReactNode } from "react";
import { Info } from "lucide-react";
import { PAGES } from "@/content/pages";
import { MarkdownView } from "@/components/markdown";
import { Dialog } from "@/components/ui/dialog";

/** Titre de page avec icone "a quoi sert cette page" ouvrant l'explication complete. */
export function PageHeader({
  pageId,
  title,
  actions,
}: {
  pageId: string;
  title?: string;
  actions?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const info = PAGES[pageId];
  const label = title ?? info?.title ?? pageId;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2">
        <h2 className="text-lg font-semibold">{label}</h2>
        {info && (
          <button
            type="button"
            onClick={() => setOpen(true)}
            aria-label="À quoi sert cette page"
            title={info.summary}
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-primary"
          >
            <Info className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>
      {actions}
      {info && (
        <Dialog open={open} onClose={() => setOpen(false)} title={info.title}>
          <p className="mb-3 text-sm font-medium">{info.summary}</p>
          <MarkdownView source={info.body} />
        </Dialog>
      )}
    </div>
  );
}
