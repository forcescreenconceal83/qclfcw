# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Collectes lourdes lancees hors du processus de l'API."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from app.research import cli


def test_run_in_subprocess_uses_module_and_reports_code(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout: float, check: bool) -> Any:
        calls.append(args)
        return subprocess.CompletedProcess(args, 3)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert cli.run_in_subprocess("assets", timeout_s=5) == 3
    assert calls == [[sys.executable, "-m", "app.research.cli", "assets"]]
    with pytest.raises(ValueError):
        cli.run_in_subprocess("rm -rf")


def test_timeout_returns_minus_one(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(args: list[str], timeout: float, check: bool) -> Any:
        raise subprocess.TimeoutExpired(args, timeout)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert cli.run_in_subprocess("news", timeout_s=1) == -1


def test_cli_rejects_unknown_command() -> None:
    assert cli.main(["nope"]) == 2
