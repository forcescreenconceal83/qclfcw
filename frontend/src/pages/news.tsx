// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useMemo, useState } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import {
  useNewsArticles,
  useNewsDigest,
  useNewsDigests,
  useNewsRefresh,
  useNewsTerms,
} from "@/api/hooks";
import { apiErrorMessage } from "@/api/client";
import type { NewsArticle, NewsDigest, NewsFact } from "@/api/types";
import { EmptyState, ErrorState } from "@/components/format";
import { PageHeader } from "@/components/page-header";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";
import { cn, fmtDate } from "@/lib/utils";

const NEWS_TABS = ["resume", "actifs", "calendrier", "articles", "historique"] as const;

const TIER_LABEL: Record<string, string> = {
  exchange: "exchange",
  aggregator: "agrégateur",
  data: "données",
  media: "média",
  newsletter: "newsletter",
  social: "social",
};

const TONE: Record<string, { label: string; variant: BadgeProps["variant"] }> = {
  positive: { label: "positive", variant: "positive" },
  neutre: { label: "neutre", variant: "secondary" },
  negative: { label: "négative", variant: "negative" },
};

function Facts({ facts, byId }: { facts: NewsFact[]; byId: Map<number, NewsArticle> }) {
  if (facts.length === 0) return null;
  return (
    <ul className="mt-2 space-y-1 text-xs">
      {facts.map((f) => {
        const a = byId.get(f.article_id);
        return (
          <li key={`${f.article_id}-${f.text}`} className="flex flex-wrap items-baseline gap-1">
            <span>{f.text}</span>
            {a && (
              <a
                href={a.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-0.5 text-muted-foreground underline hover:text-primary"
              >
                {a.source}
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </a>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ArticleRow({ a }: { a: NewsArticle }) {
  return (
    <li className="rounded-md border border-border bg-background/40 p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <a
          href={a.url}
          target="_blank"
          rel="noreferrer"
          className="font-medium hover:text-primary hover:underline"
        >
          {a.title}
        </a>
        <ExternalLink className="h-3 w-3 text-muted-foreground" aria-hidden="true" />
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>{a.source}</span>
        <Badge variant="outline">{TIER_LABEL[a.tier ?? "media"] ?? a.tier}</Badge>
        <span>{fmtDate(a.published_at)}</span>
        {a.assets.map((asset) => (
          <Badge key={asset} variant="secondary">
            {asset}
          </Badge>
        ))}
        {a.score > 0 && (
          <span title={a.reasons.join("\n")} className="tabular-nums">
            pertinence {a.score.toFixed(1)}
          </span>
        )}
      </div>
    </li>
  );
}

function DigestSummary({ digest, byId }: { digest: NewsDigest; byId: Map<number, NewsArticle> }) {
  if (digest.mode !== "llm") {
    return (
      <EmptyState>
        Résumé IA indisponible (clé LLM absente ou budget du jour atteint) : les {digest.n_articles}{" "}
        articles pertinents sont dans l'onglet Articles.
      </EmptyState>
    );
  }
  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-2 pt-4">
          <p className="text-base leading-relaxed">{digest.headline}</p>
          <p className="text-xs text-muted-foreground">
            {fmtDate(digest.ts)} · {digest.model} · {digest.n_articles} articles
          </p>
        </CardContent>
      </Card>
      <div className="grid gap-3 md:grid-cols-2">
        {digest.themes.map((t) => (
          <Card key={t.title}>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2">
                {t.title}
                {t.assets.map((a) => (
                  <Badge key={a} variant="secondary">
                    {a}
                  </Badge>
                ))}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-sm">
              <p>{t.summary}</p>
              <Facts facts={t.facts} byId={byId} />
            </CardContent>
          </Card>
        ))}
      </div>
      {digest.watch.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>À surveiller</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {digest.watch.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function AssetsTab({ digest, byId }: { digest: NewsDigest; byId: Map<number, NewsArticle> }) {
  if (digest.by_asset.length === 0) {
    return <EmptyState>Aucune news sur les actifs détenus ou suivis dans ce résumé.</EmptyState>;
  }
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {digest.by_asset.map((a) => {
        const tone = TONE[a.tone] ?? TONE.neutre;
        const related = [...byId.values()].filter((x) => x.assets.includes(a.asset)).slice(0, 3);
        return (
          <Card key={a.asset}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {a.asset}
                <Badge variant={tone.variant}>tonalité {tone.label}</Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <p>{a.summary}</p>
              <Facts facts={a.facts} byId={byId} />
              {related.length > 0 && (
                <ul className="space-y-1">
                  {related.map((r) => (
                    <ArticleRow key={r.id} a={r} />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

function CalendarTab({ digest, byId }: { digest: NewsDigest; byId: Map<number, NewsArticle> }) {
  if (digest.calendar.length === 0) return <EmptyState>Aucun événement daté cité.</EmptyState>;
  const events = [...digest.calendar].sort((a, b) => a.date.localeCompare(b.date));
  return (
    <Card>
      <CardContent className="pt-4">
        <ul className="space-y-2 text-sm">
          {events.map((e) => {
            const src = byId.get(e.article_id);
            return (
              <li key={`${e.date}-${e.event}`} className="flex flex-wrap items-baseline gap-2">
                <span className="w-24 shrink-0 font-mono text-xs tabular-nums">{e.date}</span>
                <span>{e.event}</span>
                {e.assets.map((a) => (
                  <Badge key={a} variant="secondary">
                    {a}
                  </Badge>
                ))}
                {src && (
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-muted-foreground underline"
                  >
                    {src.source}
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}

function ArticlesTab() {
  const [relevant, setRelevant] = useState(true);
  const [q, setQ] = useState("");
  const [asset, setAsset] = useState("");
  const [tier, setTier] = useState("");
  const articles = useNewsArticles({ hours: 72, relevant, q, asset, tier });
  const terms = useNewsTerms();
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={relevant}
            onChange={(e) => setRelevant(e.target.checked)}
          />
          Pertinents seulement
        </label>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Rechercher dans les titres"
          aria-label="Rechercher dans les titres"
          className="rounded-md border border-border bg-background px-2 py-1"
        />
        <input
          value={asset}
          onChange={(e) => setAsset(e.target.value.toUpperCase())}
          placeholder="Actif (ex. SOL)"
          aria-label="Filtrer par actif"
          className="w-28 rounded-md border border-border bg-background px-2 py-1 uppercase"
        />
        <select
          value={tier}
          onChange={(e) => setTier(e.target.value)}
          aria-label="Niveau de la source"
          className="rounded-md border border-border bg-background px-2 py-1"
        >
          <option value="">Tous les niveaux</option>
          {Object.entries(TIER_LABEL).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </div>
      {articles.isPending && <p className="text-sm text-muted-foreground">Chargement...</p>}
      {articles.isError && <ErrorState error={articles.error} />}
      {articles.data && articles.data.length === 0 && (
        <EmptyState>Aucun article sur 72 h pour ces filtres.</EmptyState>
      )}
      {articles.data && articles.data.length > 0 && (
        <ul className="space-y-2" aria-label="Articles">
          {articles.data.map((a) => (
            <ArticleRow key={a.id} a={a} />
          ))}
        </ul>
      )}
      {terms.data && (
        <details className="rounded-md border border-border p-2 text-xs">
          <summary className="cursor-pointer text-muted-foreground">
            Termes suivis (ceux des recommandations et des opportunités)
          </summary>
          <dl className="mt-2 grid gap-1 sm:grid-cols-[10rem_1fr]">
            {Object.entries(terms.data).map(([group, list]) => (
              <div key={group} className="contents">
                <dt className="font-medium">{group}</dt>
                <dd className="text-muted-foreground">{list.join(", ")}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </div>
  );
}

function HistoryTab() {
  const list = useNewsDigests();
  const [selected, setSelected] = useState<number | undefined>(undefined);
  const detail = useNewsDigest(selected);
  const byId = useMemo(
    () => new Map((detail.data?.articles ?? []).map((a) => [a.id, a])),
    [detail.data],
  );
  if (list.isPending) return <p className="text-sm text-muted-foreground">Chargement...</p>;
  if (list.isError) return <ErrorState error={list.error} />;
  if (list.data.length === 0) return <EmptyState>Aucun résumé pour l'instant.</EmptyState>;
  return (
    <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
      <ul className="space-y-1 self-start" aria-label="Résumés précédents">
        {list.data.map((d) => (
          <li key={d.id}>
            <button
              type="button"
              onClick={() => setSelected(d.id)}
              className={cn(
                "w-full rounded-md px-3 py-2 text-left text-sm hover:bg-muted",
                selected === d.id && "bg-primary/10 text-primary",
              )}
            >
              {fmtDate(d.ts)}
              <span className="block text-xs text-muted-foreground">
                {d.trigger} · {d.mode === "llm" ? "IA" : "sans IA"} · {d.n_articles} articles
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="min-w-0">
        {selected === undefined ? (
          <EmptyState>Choisir un résumé.</EmptyState>
        ) : detail.data?.digest ? (
          <DigestSummary digest={detail.data.digest} byId={byId} />
        ) : (
          <p className="text-sm text-muted-foreground">Chargement...</p>
        )}
      </div>
    </div>
  );
}

export function NewsPage() {
  const [tab, setTab] = useTabParam(NEWS_TABS, "resume");
  const latest = useNewsDigest();
  const refresh = useNewsRefresh();
  const digest = latest.data?.digest ?? null;
  const byId = useMemo(
    () => new Map((latest.data?.articles ?? []).map((a) => [a.id, a])),
    [latest.data],
  );

  const actions = (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      {digest && <span>Résumé du {fmtDate(digest.ts)}</span>}
      <Button size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
        <RefreshCw
          className={cn("h-3.5 w-3.5", refresh.isPending && "animate-spin")}
          aria-hidden="true"
        />
        {refresh.isPending ? "Génération..." : "Régénérer"}
      </Button>
    </div>
  );

  const needsDigest = (node: React.ReactNode) =>
    latest.isPending ? (
      <p className="text-sm text-muted-foreground">Chargement...</p>
    ) : latest.isError ? (
      <ErrorState error={latest.error} />
    ) : digest ? (
      node
    ) : (
      <EmptyState>
        Pas encore de résumé : il est généré toutes les 6 h et chaque matin, ou avec Régénérer.
      </EmptyState>
    );

  return (
    <div className="space-y-4">
      <PageHeader pageId="news" actions={actions} />
      <p
        role="note"
        className="rounded-md border border-border bg-muted/30 px-3 py-2 text-xs text-muted-foreground"
      >
        Résumé généré par IA à partir des sources citées. Information, pas un conseil. N'influence
        aucune règle.
      </p>
      {refresh.isError && (
        <p role="alert" className="text-sm text-negative">
          {apiErrorMessage(refresh.error)}
        </p>
      )}
      <Tabs
        label="Sections des news"
        value={tab}
        onChange={setTab}
        items={[
          { id: "resume", label: "Résumé" },
          { id: "actifs", label: "Mes actifs", count: digest?.by_asset.length || null },
          { id: "calendrier", label: "Calendrier", count: digest?.calendar.length || null },
          { id: "articles", label: "Articles" },
          { id: "historique", label: "Historique" },
        ]}
      >
        {tab === "resume" && needsDigest(digest && <DigestSummary digest={digest} byId={byId} />)}
        {tab === "actifs" && needsDigest(digest && <AssetsTab digest={digest} byId={byId} />)}
        {tab === "calendrier" && needsDigest(digest && <CalendarTab digest={digest} byId={byId} />)}
        {tab === "articles" && <ArticlesTab />}
        {tab === "historique" && <HistoryTab />}
      </Tabs>
    </div>
  );
}
