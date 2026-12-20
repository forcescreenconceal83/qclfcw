# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Flux RSS et rattachement des news aux actifs (ADR-022). Tests avant implementation."""

from __future__ import annotations

from datetime import UTC, datetime

from app.agents.news_sources import match_assets, parse_feed

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>X</title>
<item>
  <title>Bitcoin Price Analysis: BTC Faces a Make-or-Break Week &#8211; Next?</title>
  <link>https://example.com/a</link>
  <pubDate>Sun, 13 Sep 2026 19:36:50 +0000</pubDate>
  <description><![CDATA[<p>Bitcoin slid <b>3%</b> while Solana rallied.</p>]]></description>
</item>
<item>
  <title>No date item</title>
  <link>https://example.com/b</link>
</item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Y</title>
<entry><title>Ethereum upgrade ships</title><link href="https://example.com/c"/>
<updated>2026-09-12T08:00:00Z</updated><summary>ETH devs</summary></entry>
</feed>"""


def test_parse_rss_and_atom() -> None:
    items = parse_feed(RSS, "coindesk")
    assert len(items) == 1  # sans date : ignore
    it = items[0]
    assert it.title.startswith("Bitcoin Price Analysis: BTC")
    assert it.url == "https://example.com/a"
    assert it.published_at == datetime(2026, 9, 13, 19, 36, 50, tzinfo=UTC)
    assert it.summary == "Bitcoin slid 3% while Solana rallied."
    (atom,) = parse_feed(ATOM, "decrypt")
    assert atom.url == "https://example.com/c" and atom.published_at.day == 12


def test_parse_garbage_returns_empty() -> None:
    assert parse_feed("<html>not a feed", "x") == []


def test_match_assets_by_ticker_and_name() -> None:
    names = {
        "BTC": "Bitcoin",
        "SOL": "Solana",
        "ETH": "Ethereum",
        "OP": "Optimism",
        "TON": "Toncoin",
    }
    text = "Bitcoin slid 3% while SOL rallied; stop the TONE police, optimistic view"
    assert match_assets(text, names) == {"BTC", "SOL"}
    assert match_assets("Optimism (OP) airdrop", names) == {"OP"}
    assert match_assets("ETH/BTC ratio", names) == {"ETH", "BTC"}
