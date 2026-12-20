// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, screen, within } from "@testing-library/react";
import { NewsPage } from "./news";
import { mockApi, renderWithProviders } from "@/test/mock-api";

const ARTICLES = [
  {
    id: 1,
    title: "Solana validators ship network upgrade",
    summary: "",
    url: "https://news.example/sol",
    source: "coindesk",
    tier: "media",
    published_at: "2026-09-14T03:00:00Z",
    score: 4.2,
    assets: ["SOL"],
    reasons: ["detenu : SOL"],
  },
  {
    id: 2,
    title: "Binance will list FET perpetuals",
    summary: "",
    url: "https://news.example/fet",
    source: "binance",
    tier: "exchange",
    published_at: "2026-09-14T02:00:00Z",
    score: 6.1,
    assets: ["FET"],
    reasons: ["suivi : FET", "catalyseurs : binance, will list"],
  },
];

const DIGEST = {
  digest: {
    id: 5,
    ts: "2026-09-14T05:00:00Z",
    mode: "llm",
    model: "claude-sonnet-5",
    trigger: "matin",
    n_articles: 2,
    headline: "Mise a jour Solana et listing FET.",
    themes: [
      {
        title: "Listings",
        summary: "FET arrive sur Binance.",
        assets: ["FET"],
        facts: [{ text: "perpetuels FET listes", article_id: 2 }],
      },
    ],
    by_asset: [{ asset: "SOL", summary: "Mise a jour reseau.", tone: "positive", facts: [] }],
    calendar: [{ date: "2026-09-20", event: "Listing FET", assets: ["FET"], article_id: 2 }],
    watch: ["Le volume FET suit-il ?"],
  },
  articles: ARTICLES,
};

describe("NewsPage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("affiche le resume, les faits relies aux articles et l'avertissement", async () => {
    mockApi({ "/news/digest/latest": DIGEST });
    renderWithProviders(<NewsPage />, { route: "/news" });
    expect(await screen.findByText("Mise a jour Solana et listing FET.")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("N'influence aucune règle");
    const fact = screen.getByText("perpetuels FET listes").closest("li") as HTMLElement;
    expect(within(fact).getByRole("link", { name: /binance/ })).toHaveAttribute(
      "href",
      "https://news.example/fet",
    );
    fireEvent.click(screen.getByRole("tab", { name: /Mes actifs/ }));
    expect(screen.getByText("tonalité positive")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Calendrier/ }));
    expect(screen.getByText("Listing FET")).toBeInTheDocument();
  });

  it("liste les articles filtres par pertinence", async () => {
    mockApi({
      "/news/digest/latest": DIGEST,
      "/news": ARTICLES,
      "/news/terms": { catalyseurs: ["listing"] },
    });
    renderWithProviders(<NewsPage />, { route: "/news?onglet=articles" });
    const list = await screen.findByRole("list", { name: "Articles" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(await screen.findByText(/Termes suivis/)).toBeInTheDocument();
  });

  it("explique l'absence de resume", async () => {
    mockApi({ "/news/digest/latest": { digest: null, articles: [] } });
    renderWithProviders(<NewsPage />, { route: "/news" });
    expect(await screen.findByText(/Pas encore de résumé/)).toBeInTheDocument();
  });
});
