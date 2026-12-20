// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState, type ReactNode } from "react";
import { CircleHelp } from "lucide-react";
import { GLOSSARY } from "@/content/glossary";
import { MarkdownView } from "@/components/markdown";
import { Dialog } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

/** Dialogue d'explication d'un terme du glossaire. */
export function TermDialog({
  id,
  open,
  onClose,
}: {
  id: string;
  open: boolean;
  onClose: () => void;
}) {
  const entry = GLOSSARY[id];
  if (!entry) return null;
  return (
    <Dialog open={open} onClose={onClose} title={entry.label}>
      <p className="mb-3 text-sm font-medium">{entry.short}</p>
      <MarkdownView source={entry.full} />
    </Dialog>
  );
}

/** Icone d'information seule (en-tetes de tableau, tuiles). */
export function TermIcon({ id, className }: { id: string; className?: string }) {
  const [open, setOpen] = useState(false);
  const entry = GLOSSARY[id];
  if (!entry) return null;
  return (
    <>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen(true);
        }}
        aria-label={`Explication : ${entry.label}`}
        title={entry.short}
        className={cn(
          "inline-flex shrink-0 items-center rounded p-0.5 align-middle text-muted-foreground hover:bg-muted hover:text-primary",
          className,
        )}
      >
        <CircleHelp className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <TermDialog id={id} open={open} onClose={() => setOpen(false)} />
    </>
  );
}

/** Terme avec son icone d'explication. Sans enfants, affiche le libelle du glossaire. */
export function Term({
  id,
  children,
  className,
}: {
  id: string;
  children?: ReactNode;
  className?: string;
}) {
  const entry = GLOSSARY[id];
  return (
    <span className={cn("inline-flex items-center gap-1", className)}>
      <span>{children ?? entry?.label ?? id}</span>
      <TermIcon id={id} />
    </span>
  );
}
