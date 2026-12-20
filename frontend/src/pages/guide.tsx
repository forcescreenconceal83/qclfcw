// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useState } from "react";
import { NavLink, useParams } from "react-router-dom";
import overview from "@/content/guide/01-overview.md?raw";
import gettingStarted from "@/content/guide/02-getting-started.md?raw";
import core from "@/content/guide/03-core.md?raw";
import satellite from "@/content/guide/04-satellite.md?raw";
import lab from "@/content/guide/05-lab.md?raw";
import risk from "@/content/guide/06-risk.md?raw";
import agents from "@/content/guide/07-agents.md?raw";
import accounts from "@/content/guide/08-accounts.md?raw";
import goingLive from "@/content/guide/09-going-live.md?raw";
import faq from "@/content/guide/10-faq.md?raw";
import revolutx from "@/content/guide/11-revolut-x.md?raw";
import aiArena from "@/content/guide/12-ai-arena.md?raw";
import { GLOSSARY } from "@/content/glossary";
import { MarkdownView } from "@/components/markdown";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export interface Chapter {
  slug: string;
  title: string;
  source: string;
}

function titleOf(md: string, fallback: string): string {
  const line = md.split("\n").find((l) => l.startsWith("# "));
  return line ? line.slice(2).trim() : fallback;
}

export const CHAPTERS: Chapter[] = [
  ["overview", overview],
  ["demarrage", gettingStarted],
  ["core", core],
  ["satellite", satellite],
  ["labo", lab],
  ["risk", risk],
  ["agents", agents],
  ["comptes", accounts],
  ["passage-en-reel", goingLive],
  ["revolut-x", revolutx],
  ["ai-arena", aiArena],
  ["faq", faq],
].map(([slug, source]) => ({ slug, source, title: titleOf(source, slug) }));

const GLOSSARY_SLUG = "glossaire";

function GlossaryChapter() {
  const [openId, setOpenId] = useState<string | null>(null);
  const entries = Object.values(GLOSSARY).sort((a, b) => a.label.localeCompare(b.label, "fr"));
  return (
    <div className="space-y-2">
      <h3 className="text-xl font-semibold">Glossaire</h3>
      <p className="text-sm text-muted-foreground">
        {entries.length} termes. Cliquer pour l'explication complète.
      </p>
      <ul className="divide-y divide-border" aria-label="Termes">
        {entries.map((e) => {
          const open = openId === e.id;
          return (
            <li key={e.id} className="py-2">
              <button
                type="button"
                aria-expanded={open}
                onClick={() => setOpenId(open ? null : e.id)}
                className="w-full text-left"
              >
                <span className="font-medium">{e.label}</span>
                <span className="ml-2 text-sm text-muted-foreground">{e.short}</span>
              </button>
              {open && (
                <div className="mt-2 rounded-md border border-border bg-muted/30 p-3">
                  <MarkdownView source={e.full} />
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function GuidePage() {
  const { slug } = useParams();
  const current = slug ?? CHAPTERS[0].slug;
  const chapter = CHAPTERS.find((c) => c.slug === current);
  return (
    <div className="space-y-4">
      <PageHeader pageId="guide" title="Guide" />
      <div className="grid gap-4 md:grid-cols-[220px_1fr]">
        <nav aria-label="Chapitres" className="md:sticky md:top-4 md:self-start">
          <ul className="flex gap-1 overflow-x-auto md:flex-col">
            {[
              ...CHAPTERS.map((c) => ({ slug: c.slug, title: c.title })),
              { slug: GLOSSARY_SLUG, title: "Glossaire" },
            ].map((c) => (
              <li key={c.slug} className="shrink-0">
                <NavLink
                  to={`/guide/${c.slug}`}
                  className={({ isActive }) =>
                    cn(
                      "block rounded-md px-3 py-1.5 text-sm whitespace-nowrap",
                      isActive || (c.slug === current && !slug)
                        ? "bg-primary/15 text-primary"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground",
                    )
                  }
                >
                  {c.title}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <Card>
          <CardContent className="pt-4">
            {current === GLOSSARY_SLUG ? (
              <GlossaryChapter />
            ) : chapter ? (
              <MarkdownView source={chapter.source} />
            ) : (
              <p className="text-sm text-muted-foreground">Chapitre introuvable.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
