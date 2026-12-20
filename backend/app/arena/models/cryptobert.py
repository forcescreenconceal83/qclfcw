# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Adaptateur CryptoBERT (ElKulako/cryptobert) : sentiment de textes crypto.

Classes du modele : 0 baissier, 1 neutre, 2 haussier (carte du modele). Score = P(haussier) -
P(baissier), dans [-1, 1]. Textes tronques a 128 jetons, longueur d'entrainement recommandee.

torch et transformers sont importes a la construction seulement.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from app.arena.models.base import SentimentModel, TrainingCutoff

MAX_TOKENS = 128
BEARISH, NEUTRAL, BULLISH = 0, 1, 2


def polarity(probs: NDArray[np.float64]) -> list[float]:
    """Probabilites (n, 3) -> scores P(haussier) - P(baissier)."""
    return [float(v) for v in np.clip(probs[:, BULLISH] - probs[:, BEARISH], -1.0, 1.0)]


class CryptoBertModel(SentimentModel):
    family = "cryptobert"

    def __init__(
        self,
        key: str,
        model_dir: Path,
        version: str,
        cutoff: TrainingCutoff,
        batch_size: int = 32,
    ) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.key = key
        self.version = version
        self.cutoff = cutoff
        self.batch_size = batch_size
        self._torch = torch
        self._tokenizer = AutoTokenizer.from_pretrained(str(model_dir), use_fast=True)
        self._model = AutoModelForSequenceClassification.from_pretrained(str(model_dir)).eval()

    def score(self, texts: Sequence[str]) -> list[float]:
        torch = self._torch
        out: list[float] = []
        for start in range(0, len(texts), self.batch_size):
            chunk = [t if t.strip() else "." for t in texts[start : start + self.batch_size]]
            enc = self._tokenizer(
                chunk,
                padding=True,
                truncation=True,
                max_length=MAX_TOKENS,
                return_tensors="pt",
            )
            with torch.inference_mode():
                logits = self._model(**enc).logits
            probs = torch.softmax(logits, dim=-1).cpu().numpy().astype(np.float64)
            out.extend(polarity(probs))
        return out
