# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Notifications Discord par webhook (ADR-024). Sans webhook ou desactive : no-op journalise.

Les appelants publient une `Notification` via `publish()` : aucune I/O dans l'appelant, l'envoi
se fait dans un thread dedie quand le dispatcher tourne (application), sinon immediatement
(scripts, tests). Les notifications sont une sortie : elles ne pilotent jamais une decision.
"""

from __future__ import annotations

import contextlib
import queue
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.settings_registry import NOTIFY_CATEGORIES

log = get_logger(__name__)

BOT_NAME = "Maz CryptoBot"
SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}
SEVERITY_COLOR = {"info": 0x2EE59D, "warning": 0xF7931A, "critical": 0xF87171}
CATEGORIES = NOTIFY_CATEGORIES
# categories dont les messages rapproches ne sont jamais regroupes (ordres manuels)
NEVER_GROUPED = frozenset({"ordres"})
GROUP_WINDOW_S = 120.0
DEDUP_WINDOW_S = 900.0

_WEBHOOK_RE = re.compile(
    r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+$"
)


def is_discord_webhook(url: str) -> bool:
    """Seuls les webhooks Discord en https sont acceptes (pas d'envoi vers un autre hote)."""
    return bool(_WEBHOOK_RE.match(url.strip()))


def parse_list(raw: str) -> set[str]:
    return {x.strip() for x in raw.split(",") if x.strip()}


@dataclass(frozen=True)
class Notification:
    category: str
    severity: str
    title: str
    body: str
    fields: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    dedup_key: str | None = None
    dedup_window_s: float = DEDUP_WINDOW_S

    def text(self) -> str:
        parts = [f"[{self.severity.upper()}] {self.title}", self.body]
        parts += [f"{k} : {v}" for k, v in self.fields.items()]
        return "\n".join(p for p in parts if p)


class Notifier(Protocol):
    def send(self, n: Notification) -> bool: ...


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_discord_payload(n: Notification, mention_user_id: str, mention: bool) -> dict[str, Any]:
    """Message webhook : un embed colore par severite, mention limitee a l'utilisateur configure."""
    title = _cut(n.title, 256)
    description = _cut(n.body, 4096)
    budget = 6000 - len(title) - len(description)
    fields: list[dict[str, Any]] = []
    for name, value in list(n.fields.items())[:25]:
        item: dict[str, Any] = {
            "name": _cut(str(name), 256),
            "value": _cut(str(value) or "-", 1024),
            "inline": True,
        }
        cost = len(item["name"]) + len(item["value"])
        if cost > budget:
            break
        budget -= cost
        fields.append(item)
    embed: dict[str, Any] = {
        "title": title,
        "description": description,
        "color": SEVERITY_COLOR.get(n.severity, SEVERITY_COLOR["info"]),
        "fields": fields,
    }
    if n.url:
        embed["url"] = n.url
    payload: dict[str, Any] = {"username": BOT_NAME, "embeds": [embed]}
    if mention and mention_user_id:
        payload["content"] = f"<@{mention_user_id}>"
        payload["allowed_mentions"] = {"parse": [], "users": [mention_user_id]}
    else:
        payload["allowed_mentions"] = {"parse": []}
    return payload


class DiscordNotifier:
    def __init__(
        self,
        webhook_url: str,
        mention_user_id: str,
        mention_categories: set[str],
        client: httpx.Client | None = None,
    ) -> None:
        self._url = webhook_url.strip()
        self.mention_user_id = mention_user_id.strip()
        self.mention_categories = mention_categories
        self._client = client or httpx.Client(timeout=5.0)

    def __repr__(self) -> str:  # jamais le jeton du webhook
        return f"DiscordNotifier(webhook_id={self.webhook_id})"

    @property
    def webhook_id(self) -> str:
        m = re.search(r"/webhooks/(\d+)/", self._url)
        return m.group(1) if m else "?"

    def send(self, n: Notification) -> bool:
        payload = build_discord_payload(
            n, self.mention_user_id, n.category in self.mention_categories
        )
        for attempt in (1, 2):
            try:
                r = self._client.post(self._url, params={"wait": "true"}, json=payload)
            except httpx.HTTPError as exc:
                log.warning(
                    "discord_network_error",
                    webhook_id=self.webhook_id,
                    error=type(exc).__name__,
                    attempt=attempt,
                )
                continue
            if r.status_code < 300:
                return True
            if r.status_code == 429:
                retry = _retry_after(r)
                if attempt == 1 and retry is not None and retry < 10:
                    time.sleep(retry)
                    continue
                log.warning("discord_rate_limited", webhook_id=self.webhook_id, retry_after=retry)
                return False
            if r.status_code >= 500 and attempt == 1:
                continue
            log.warning("discord_rejected", webhook_id=self.webhook_id, status=r.status_code)
            return False
        return False


def _retry_after(r: httpx.Response) -> float | None:
    try:
        return float(r.json().get("retry_after"))
    except (ValueError, TypeError, AttributeError):
        return None


class NullNotifier:
    """Canal absent : garde les messages en memoire (tests) et journalise."""

    def __init__(self) -> None:
        self.notifications: list[Notification] = []
        self.sent: list[str] = []

    def send(self, n: Notification) -> bool:
        self.notifications.append(n)
        self.sent.append(n.text())
        log.info("notify_noop", category=n.category, title=n.title[:200])
        return False


_notifier: Notifier | None = None


def get_notifier() -> Notifier:
    global _notifier
    if _notifier is None:
        s = get_settings()
        if (
            s.discord_enabled
            and s.discord_webhook_url
            and is_discord_webhook(s.discord_webhook_url)
        ):
            _notifier = DiscordNotifier(
                s.discord_webhook_url,
                s.discord_mention_user_id,
                parse_list(s.notify_mention_categories),
            )
        else:
            _notifier = NullNotifier()
    return _notifier


def set_notifier(n: Notifier | None) -> None:
    global _notifier
    _notifier = n


class NotificationDispatcher:
    """File bornee et thread unique : filtres, deduplication et regroupement, puis envoi."""

    def __init__(
        self,
        notifier: Callable[[], Notifier] = get_notifier,
        clock: Callable[[], float] = time.monotonic,
        maxsize: int = 200,
    ) -> None:
        self._notifier = notifier
        self._clock = clock
        self._queue: queue.Queue[Notification | None] = queue.Queue(maxsize=maxsize)
        self._seen: dict[str, float] = {}
        self._last_sent: dict[str, float] = {}
        self._pending: dict[str, list[Notification]] = {}
        self._thread: threading.Thread | None = None

    # -- filtres ---------------------------------------------------------------------------
    def accepts(self, n: Notification) -> bool:
        s = get_settings()
        min_rank = SEVERITY_RANK.get(s.notify_min_severity, 0)
        if SEVERITY_RANK.get(n.severity, 0) < min_rank:
            return False
        return n.category in parse_list(s.notify_categories)

    # -- traitement (thread d'envoi ou appel direct) ---------------------------------------
    def handle(self, n: Notification) -> None:
        if not self.accepts(n):
            return
        now = self._clock()
        critical = n.severity == "critical"
        if n.dedup_key and not critical:
            last = self._seen.get(n.dedup_key)
            if last is not None and now - last < n.dedup_window_s:
                return
            self._seen[n.dedup_key] = now
        groupable = not critical and n.category not in NEVER_GROUPED
        last_cat = self._last_sent.get(n.category)
        if groupable and last_cat is not None and now - last_cat < GROUP_WINDOW_S:
            self._pending.setdefault(n.category, []).append(n)
            return
        self._send(n, now)

    def flush_due(self, force: bool = False) -> None:
        now = self._clock()
        for category in list(self._pending):
            items = self._pending[category]
            last = self._last_sent.get(category, 0.0)
            if items and (force or now - last >= GROUP_WINDOW_S):
                del self._pending[category]
                self._send(_merge(items), now)

    def _send(self, n: Notification, now: float) -> None:
        self._last_sent[n.category] = now
        try:
            self._notifier().send(n)
        except Exception as exc:  # noqa: BLE001 - une notification ne casse jamais l'appelant
            log.warning("notify_failed", category=n.category, error=type(exc).__name__)

    # -- file et thread --------------------------------------------------------------------
    def publish(self, n: Notification) -> None:
        if self._thread is None:
            # sans thread (scripts, tests) : envoi direct, sans deduplication ni regroupement
            if self.accepts(n):
                self._send(n, self._clock())
            return
        try:
            self._queue.put_nowait(n)
        except queue.Full:
            log.warning("notify_queue_full", category=n.category, title=n.title[:100])

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="notify", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        thread = self._thread
        if thread is None:
            return
        with contextlib.suppress(queue.Full):
            self._queue.put_nowait(None)
        thread.join(timeout)
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=1.0)
            except queue.Empty:
                self.flush_due()
                continue
            if item is None:
                self.flush_due(force=True)
                return
            self.handle(item)
            self.flush_due()


def _merge(items: list[Notification]) -> Notification:
    if len(items) == 1:
        return items[0]
    worst = max(items, key=lambda n: SEVERITY_RANK.get(n.severity, 0))
    lines = [f"**{n.title}**" + (f" : {n.body}" if n.body else "") for n in items]
    return Notification(
        category=items[0].category,
        severity=worst.severity,
        title=f"{len(items)} notifications {items[0].category}",
        body="\n".join(lines),
        url=items[-1].url,
    )


_dispatcher = NotificationDispatcher()


def get_dispatcher() -> NotificationDispatcher:
    return _dispatcher


def publish(n: Notification) -> None:
    """Point d'entree des appelants : ne fait aucune I/O quand le dispatcher tourne."""
    _dispatcher.publish(n)


def page_url(path: str) -> str:
    return get_settings().public_base_url.rstrip("/") + path
