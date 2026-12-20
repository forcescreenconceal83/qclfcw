# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Sentiment historique des news par CryptoBERT (ADR-031, P10), sans cout LLM.

Chaque article de la table news recoit un score CryptoBERT entre -1 et +1 (titre puis resume,
128 jetons au plus). Il est rattache aux actifs de l'univers qu'il cite (ticker en majuscules
ou nom complet, meme regle que les autres agents news) et a la serie MARKET (tous les
articles). Stockage numpy hors SQLite, un fichier par actif :
<racine>/signals/cryptobert/<ACTIF>.npz avec
  - ts : date de publication en ms (horodatage d'evenement) ;
  - value : score de l'article ;
  - news_id : identifiant dans la table news (cle de dedoublonnage) ;
  - asof : instant du calcul en ms.
Les news sont relevees toutes les heures : en direct, un article n'est connu qu'apres sa
publication, avec jusqu'a une heure de retard.

La table news est lue, jamais ecrite. Le score est calcule par un modele deja charge.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.agents.news_sources import match_assets
from app.arena.models.base import SentimentModel
from app.arena.models.cutoff import exploitable_mask
from app.arena.signals import SignalStore
from app.core.logging import get_logger
from app.models import News

log = get_logger(__name__)

MARKET = "MARKET"
SENTIMENT_KEY = "cryptobert"

# noms complets des actifs de l'univers (le ticker en majuscules suffit aussi)
ASSET_NAMES: dict[str, str] = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "XRP": "Ripple",
    "BNB": "Binance Coin",
    "DOGE": "Dogecoin",
    "ADA": "Cardano",
    "LINK": "Chainlink",
    "AVAX": "Avalanche",
    "DOT": "Polkadot",
    "LTC": "Litecoin",
    "NEAR": "NEAR Protocol",
    "SUI": "Sui",
    "UNI": "Uniswap",
    "AAVE": "Aave",
    "ARB": "Arbitrum",
    "ENA": "Ethena",
    "ONDO": "Ondo",
    "WLD": "Worldcoin",
    "ETHFI": "ether.fi",
}

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class NewsRow:
    id: int
    published_ms: int
    title: str
    summary: str


def article_text(title: str, summary: str | None) -> str:
    """Titre puis resume sans balises HTML, espaces normalises."""
    body = _TAG.sub(" ", summary or "")
    text = f"{title.strip()}. {body}" if body.strip() else title.strip()
    return _SPACE.sub(" ", text).strip()


def article_assets(title: str, summary: str | None) -> set[str]:
    return match_assets(f"{title} {summary or ''}", ASSET_NAMES)


def _ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return int(dt.timestamp() * 1000)


def load_news(session: Session, after_id: int = 0) -> list[NewsRow]:
    rows = session.execute(
        select(News.id, News.published_at, News.title, News.summary)
        .where(News.id > after_id)
        .order_by(News.id)
    ).all()
    return [NewsRow(int(i), _ms(p), t or "", s or "") for i, p, t, s in rows]


def readonly_session(db_file: Path) -> Session:
    """Session SQLAlchemy en lecture seule sur la base (mode=ro) : aucune ecriture possible,
    utilisable sur l'hote pendant que le conteneur ecrit en WAL."""
    engine = create_engine(f"sqlite:///file:{db_file}?mode=ro&uri=true")
    return Session(engine)


@dataclass(frozen=True)
class SentimentSeries:
    ts: NDArray[np.int64]
    value: NDArray[np.float64]
    news_id: NDArray[np.int64]
    asof: NDArray[np.int64]

    def __len__(self) -> int:
        return int(self.ts.shape[0])

    @classmethod
    def empty(cls) -> SentimentSeries:
        i = np.empty(0, dtype=np.int64)
        return cls(i, np.empty(0, dtype=np.float64), i, i)


def merge_sentiment(existing: SentimentSeries, new: SentimentSeries) -> SentimentSeries:
    """Union dedoublonnee par news_id (la valeur deja stockee reste), triee par (ts, news_id)."""
    ts = np.concatenate([existing.ts, new.ts])
    value = np.concatenate([existing.value, new.value])
    nid = np.concatenate([existing.news_id, new.news_id])
    asof = np.concatenate([existing.asof, new.asof])
    if not ts.shape[0]:
        return SentimentSeries.empty()
    _, first = np.unique(nid, return_index=True)
    order = first[np.lexsort((nid[first], ts[first]))]
    return SentimentSeries(ts[order], value[order], nid[order], asof[order])


def sentiment_path(store: SignalStore, asset: str) -> Path:
    return store.model_dir(SENTIMENT_KEY) / f"{asset}.npz"


def read_sentiment(store: SignalStore, asset: str) -> SentimentSeries:
    path = sentiment_path(store, asset)
    if not path.exists():
        return SentimentSeries.empty()
    with np.load(path) as z:
        return SentimentSeries(
            z["ts"].astype(np.int64),
            z["value"].astype(np.float64),
            z["news_id"].astype(np.int64),
            z["asof"].astype(np.int64),
        )


def write_sentiment(store: SignalStore, asset: str, new: SentimentSeries, version: str) -> int:
    existing = read_sentiment(store, asset)
    merged = merge_sentiment(existing, new)
    added = len(merged) - len(existing)
    if added:
        store.save_npz(
            sentiment_path(store, asset),
            ts=merged.ts,
            value=merged.value,
            news_id=merged.news_id,
            asof=merged.asof,
            version=np.str_(version),
        )
    return added


def window_mean(
    series: SentimentSeries, times: NDArray[np.int64], window_ms: int
) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """Moyenne et nombre des scores publies dans ]t - window, t] pour chaque t (nan si aucun) :
    lecture datee sans fuite (un article publie apres t n'entre jamais)."""
    csum = np.concatenate([[0.0], np.cumsum(series.value)])
    hi = np.searchsorted(series.ts, times, side="right")
    lo = np.searchsorted(series.ts, times - window_ms, side="right")
    count = (hi - lo).astype(np.int64)
    total = csum[hi] - csum[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    return mean.astype(np.float64), count


@dataclass
class SentimentRun:
    articles: int = 0
    scored: int = 0
    seconds: float = 0.0
    written: dict[str, int] = field(default_factory=dict)

    @property
    def per_article_ms(self) -> float:
        return 1000 * self.seconds / self.scored if self.scored else 0.0


def known_ids(store: SignalStore) -> set[int]:
    return {int(i) for i in read_sentiment(store, MARKET).news_id}


def score_news(
    model: SentimentModel,
    news: Iterable[NewsRow],
    store: SignalStore,
    chunk: int = 256,
) -> SentimentRun:
    """Score les articles pas encore stockes (cle news_id dans MARKET) et les range par actif.
    Seuls les articles publies apres la fin d'entrainement du modele sont gardes."""
    rows = list(news)
    run = SentimentRun(articles=len(rows))
    done = known_ids(store)
    todo = [r for r in rows if r.id not in done]
    if todo:
        ts = np.array([r.published_ms for r in todo], dtype=np.int64)
        keep = exploitable_mask(ts, model.cutoff)
        todo = [r for r, k in zip(todo, keep, strict=True) if k]
    for a in range(0, len(todo), chunk):
        part = todo[a : a + chunk]
        t0 = time.perf_counter()
        scores = model.score([article_text(r.title, r.summary) for r in part])
        run.seconds += time.perf_counter() - t0
        run.scored += len(part)
        _store_scores(model.version, store, part, scores, run)
        log.info("arena_sentiment_chunk", done=a + len(part), total=len(todo))
    return run


def _store_scores(
    version: str,
    store: SignalStore,
    rows: Sequence[NewsRow],
    scores: Sequence[float],
    run: SentimentRun,
) -> None:
    asof = int(time.time() * 1000)
    by_asset: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        for asset in (MARKET, *sorted(article_assets(r.title, r.summary))):
            by_asset.setdefault(asset, []).append(i)
    # MARKET en dernier : il sert de reference des articles deja scores (reprise)
    for asset in sorted(by_asset, key=lambda k: k == MARKET):
        idx = by_asset[asset]
        series = SentimentSeries(
            np.array([rows[i].published_ms for i in idx], dtype=np.int64),
            np.array([scores[i] for i in idx], dtype=np.float64),
            np.array([rows[i].id for i in idx], dtype=np.int64),
            np.full(len(idx), asof, dtype=np.int64),
        )
        n = write_sentiment(store, asset, series, version)
        run.written[asset] = run.written.get(asset, 0) + n


def run_sentiment_job(
    db: Session,
    data_dir: Path | None = None,
    loader: Callable[[Path], SentimentModel] | None = None,
) -> dict[str, int | float | str]:
    """Job planifie : score les articles arrives depuis le dernier passage. Ne fait rien si
    CryptoBERT n'est pas actif ou si ses poids manquent. Le modele est charge a chaque passage
    puis libere (il pese environ 500 Mo)."""
    from app.arena.models.registry import load_sentiment_model, model_info, weights_ready
    from app.core.config import get_settings
    from app.models import ArenaModel

    root_dir = data_dir or get_settings().data_dir
    info = model_info(SENTIMENT_KEY)
    row = db.execute(select(ArenaModel).where(ArenaModel.key == info.key)).scalar_one_or_none()
    status = row.status if row is not None else info.default_status
    if status != "active":
        return {"status": status}
    if not weights_ready(info, root_dir):
        return {"status": "poids absents"}
    store = SignalStore(root_dir / "arena")
    known = known_ids(store)
    news = load_news(db, after_id=max(known, default=0))
    if not news:
        return {"scored": 0}
    model = loader(root_dir) if loader else load_sentiment_model(info, root_dir)
    run = score_news(model, news, store)
    return {"scored": run.scored, "per_article_ms": round(run.per_article_ms, 2)}
