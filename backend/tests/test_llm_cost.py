# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Cout journalise des appels LLM : noms de modele dates renvoyes par les API."""

from __future__ import annotations

import pytest

from app.agents.base import estimate_cost, model_prices


def test_dated_openai_model_uses_its_own_price() -> None:
    # gpt-4o-mini renvoye avec sa date : pas le tarif de repli (Sonnet), ni celui de gpt-4o
    assert model_prices("gpt-4o-mini-2024-07-18") == (0.15, 0.60)
    assert model_prices("gpt-4o-2024-08-06") == (2.5, 10.0)
    cost = estimate_cost("gpt-4o-mini-2024-07-18", 16_214, 1_378)
    assert cost == pytest.approx(16_214 / 1e6 * 0.15 + 1_378 / 1e6 * 0.60)
    assert cost < 0.004


def test_exact_and_unknown_models() -> None:
    assert model_prices("gpt-4o-mini") == (0.15, 0.60)
    assert model_prices("claude-sonnet-5") == (3.0, 15.0)
    assert model_prices("modele-inconnu") == (3.0, 15.0)
    # un prefixe sans tiret ne suffit pas : gpt-4o ne doit pas capter gpt-4omega
    assert model_prices("gpt-4omega") == (3.0, 15.0)
