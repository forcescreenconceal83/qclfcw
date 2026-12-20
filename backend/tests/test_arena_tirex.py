# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""TiRex dans le zoo (ADR-039) : registre, poids, mediane a l'horizon (sans torch)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.arena.models.base import utc
from app.arena.models.registry import model_info
from app.arena.models.tirex import MEDIAN_INDEX, median_at_horizon
from app.arena.models.weights import is_downloaded, local_path, spec_by_repo


def test_registry_entry_and_cutoff() -> None:
    info = model_info("tirex")
    assert info.family == "tirex" and info.kind == "forecast"
    assert info.cutoff.kind == "upper_bound" and info.cutoff.at == utc(2025, 5, 26, 7, 16)
    assert info.version.startswith("NX-AI/TiRex@63c740922493")
    assert info.license == "NXAI-Community-License"


def test_checkpoint_marker_proves_download(tmp_path: Path) -> None:
    spec = spec_by_repo("NX-AI/TiRex")
    assert not is_downloaded(tmp_path, spec)
    d = local_path(tmp_path, spec)
    d.mkdir(parents=True)
    (d / "README.md").write_text("x")
    assert not is_downloaded(tmp_path, spec)
    (d / "model.ckpt").write_bytes(b"0")
    assert is_downloaded(tmp_path, spec)


def test_median_is_the_fifth_of_nine_quantiles_at_horizon() -> None:
    q = np.zeros((2, 15, 9))
    q[0, 14, MEDIAN_INDEX] = 101.0
    q[1, 14, MEDIAN_INDEX] = 99.5
    q[:, 13, MEDIAN_INDEX] = 7.0  # autre pas : ignore
    assert median_at_horizon(q, 15) == [101.0, 99.5]
