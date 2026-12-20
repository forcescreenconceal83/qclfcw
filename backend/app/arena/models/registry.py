# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Registre du zoo de modeles de l'arene (ADR-031) : metadonnees, dates de fin d'entrainement
sourcees, chargement des adaptateurs, synchronisation de la table arena_models.

Dates de fin d'entrainement (recherche du 2026-11-02) :
  - documented : date ecrite par les auteurs ;
  - upper_bound : aucune date publiee ; la date du commit des poids sur Hugging Face borne les
    donnees d'entrainement par le haut (un modele ne peut pas avoir vu des donnees posterieures
    a sa publication). Plus prudent qu'une date inconnue, et toujours anterieur aux bougies de
    l'arene (a partir de novembre 2025) ;
  - unknown : aucun repere fiable, le modele est limite a l'etage 2 (regle d'ADR-031) ;
  - walk_forward : modele entraine sur nos donnees (LightGBM, lot 10.8), reentraine chaque nuit
    en fenetres glissantes ; la fin d'entrainement est portee par chaque prevision (asof) et la
    table arena_models garde celle du dernier entrainement (`record_training`).
Toute modification d'une date passe par une note dans docs/decisions.md.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.arena.models.base import (
    ForecastModel,
    ModelKind,
    SentimentModel,
    TrainingCutoff,
    utc,
)
from app.arena.models.weights import WeightSpec, is_downloaded, local_path, spec_by_repo
from app.models import ArenaModel

ModelStatus = Literal["candidate", "active", "retired"]


@dataclass(frozen=True)
class ModelInfo:
    key: str
    family: str
    kind: ModelKind
    repo_id: str
    cutoff: TrainingCutoff
    # depots Hugging Face des poids : le modele, puis son tokenizer s'il en a un a part
    weight_repos: tuple[str, ...]
    # barres vues par le modele (bar_min minutes chacune) ; la fenetre lue fait
    # context_len x bar_min bougies 1 minute
    context_len: int = 512
    bar_min: int = 1
    sample_count: int = 1  # echantillons moyennes (Kronos echantillonne ses tokens)
    default_status: ModelStatus = "candidate"
    description: str = ""
    # entraine sur nos donnees (pas de poids telecharges ; previsions ecrites par le run nocturne)
    trained: bool = False
    trained_version: str = ""
    trained_license: str = ""
    trained_url: str = ""

    @property
    def weights(self) -> tuple[WeightSpec, ...]:
        return tuple(spec_by_repo(r) for r in self.weight_repos)

    @property
    def revision(self) -> str:
        return self.trained_version if self.trained else self.weights[0].revision

    @property
    def version(self) -> str:
        """Depot, revision et reglages qui changent les previsions : changer l'un d'eux revient
        a changer de version."""
        if self.trained:
            return f"{self.repo_id}@{self.trained_version}"
        v = f"{self.repo_id}@{self.revision[:12]}"
        if self.bar_min > 1:
            v += f"/bar{self.bar_min}"
        if self.sample_count > 1:
            v += f"/s{self.sample_count}"
        return v

    @property
    def license(self) -> str:
        return self.trained_license if self.trained else self.weights[0].license

    @property
    def url(self) -> str:
        return self.trained_url if self.trained else f"https://huggingface.co/{self.repo_id}"


KRONOS_PAPER = (
    "arXiv 2508.02739v1 (Kronos, 2 août 2025), annexe D « Forecasting Task Setup » : "
    "« The pre-training data for Kronos extends up to June 2024 » ; les auteurs testent à "
    "partir de juillet 2024. Corpus : 12 milliards de bougies de 45 places, dont toutes les "
    "paires spot de Binance depuis le 31/01/2021."
)

MODELS: tuple[ModelInfo, ...] = (
    ModelInfo(
        key="kronos-mini",
        family="kronos",
        kind="forecast",
        repo_id="NeoQuasar/Kronos-mini",
        cutoff=TrainingCutoff(
            at=utc(2025, 7, 1, 13, 30),
            source=(
                "Borne supérieure. Kronos-mini (4,1 M de paramètres) n'est pas décrit dans "
                "l'article, qui ne couvre que small, base et large (" + KRONOS_PAPER + "). "
                "Aucune date sur la carte Hugging Face ni dans le README. Retenu : commit des "
                "poids model.safetensors sur huggingface.co/NeoQuasar/Kronos-mini, "
                "2025-07-01 13:29:16 UTC (arrondi à 13:30)."
            ),
            kind="upper_bound",
        ),
        weight_repos=("NeoQuasar/Kronos-mini", "NeoQuasar/Kronos-Tokenizer-2k"),
        context_len=512,
        bar_min=15,
        default_status="active",
        description="Kronos-mini, 4,1 M de paramètres, 512 barres de 15 min (5,3 jours)",
    ),
    ModelInfo(
        key="kronos-small",
        family="kronos",
        kind="forecast",
        repo_id="NeoQuasar/Kronos-small",
        cutoff=TrainingCutoff(
            at=utc(2024, 7, 1),
            source="Documentée. " + KRONOS_PAPER + " Fin retenue : 2024-07-01 00:00 UTC.",
            kind="documented",
        ),
        weight_repos=("NeoQuasar/Kronos-small", "NeoQuasar/Kronos-Tokenizer-base"),
        context_len=512,
        bar_min=15,
        description="Kronos-small, 24,7 M de paramètres, 512 barres de 15 min (5,3 jours)",
    ),
    ModelInfo(
        key="chronos-bolt-tiny",
        family="chronos",
        kind="forecast",
        repo_id="amazon/chronos-bolt-tiny",
        cutoff=TrainingCutoff(
            at=utc(2024, 11, 13, 13, 29),
            source=(
                "Borne supérieure. La carte Hugging Face dit seulement « trained on nearly "
                "100 billion time series observations », sans date ; Chronos-Bolt n'a pas "
                "d'article propre (corpus décrit dans arXiv 2403.07815, jeux publics). "
                "Retenu : commit initial des poids sur huggingface.co/amazon/chronos-bolt-tiny, "
                "2024-11-13 13:28:07 UTC (arrondi à 13:29)."
            ),
            kind="upper_bound",
        ),
        weight_repos=("amazon/chronos-bolt-tiny",),
        context_len=512,
        default_status="active",
        description="Chronos-Bolt tiny, 9 M de paramètres, quantiles directs",
    ),
    ModelInfo(
        key="chronos-bolt-base",
        family="chronos",
        kind="forecast",
        repo_id="amazon/chronos-bolt-base",
        cutoff=TrainingCutoff(
            at=utc(2024, 11, 13, 13, 8),
            source=(
                "Borne supérieure. Même carte que Chronos-Bolt tiny, sans date. Retenu : "
                "commit initial des poids sur huggingface.co/amazon/chronos-bolt-base, "
                "2024-11-13 13:07:57 UTC (arrondi à 13:08)."
            ),
            kind="upper_bound",
        ),
        weight_repos=("amazon/chronos-bolt-base",),
        context_len=512,
        description="Chronos-Bolt base, 205 M de paramètres",
    ),
    ModelInfo(
        key="chronos-2",
        family="chronos",
        kind="forecast",
        repo_id="amazon/chronos-2",
        cutoff=TrainingCutoff(
            at=utc(2025, 10, 30, 14, 59),
            source=(
                "Borne supérieure. Rapport technique arXiv 2510.15821v1 (17 octobre 2025), "
                "section 4 et annexe A : sous-ensembles de Chronos Datasets et GIFT-Eval "
                "Pretrain plus données synthétiques, aucune date de fin ni série crypto "
                "listée. Retenu : commit des poids sur huggingface.co/amazon/chronos-2, "
                "2025-10-30 14:58:57 UTC, arrondi à 14:59 (postérieur au rapport, donc plus "
                "prudent)."
            ),
            kind="upper_bound",
        ),
        weight_repos=("amazon/chronos-2",),
        context_len=512,
        description="Chronos-2, 120 M de paramètres",
    ),
    ModelInfo(
        key="tirex",
        family="tirex",
        kind="forecast",
        repo_id="NX-AI/TiRex",
        cutoff=TrainingCutoff(
            at=utc(2025, 5, 26, 7, 16),
            source=(
                "Borne supérieure. Article arXiv 2505.23719 (TiRex, mai 2025) : Chronos "
                "Datasets, GiftEvalPretrain et séries synthétiques, aucune date de fin "
                "publiée. Retenu : commit initial des poids model.ckpt sur "
                "huggingface.co/NX-AI/TiRex, 2025-05-26 07:15:46 UTC, arrondi à 07:16 ; les "
                "commits suivants ne touchent que la documentation et un fichier ONNX (ADR-039)."
            ),
            kind="upper_bound",
        ),
        weight_repos=("NX-AI/TiRex",),
        context_len=512,
        description="TiRex v1, 35 M de paramètres, xLSTM (NX-AI)",
    ),
    ModelInfo(
        key="cryptobert",
        family="cryptobert",
        kind="sentiment",
        repo_id="ElKulako/cryptobert",
        cutoff=TrainingCutoff(
            at=utc(2022, 6, 17),
            source=(
                "Documentée. Carte huggingface.co/ElKulako/cryptobert, « Training Corpus » : "
                "le plus récent des corpus (StockTwits, 1,875 M de messages, aussi utilisé "
                "pour la tête de classification) va du 1er novembre 2021 au 16 juin 2022. "
                "Fin retenue : 2022-06-17 00:00 UTC. Poids publiés le 2022-06-26 "
                "(safetensors ajoutés le 2025-05-26, même modèle)."
            ),
            kind="documented",
        ),
        weight_repos=("ElKulako/cryptobert",),
        context_len=128,
        default_status="active",
        description="CryptoBERT, sentiment baissier, neutre, haussier de textes crypto",
    ),
    ModelInfo(
        key="lgbm",
        family="lgbm",
        kind="forecast",
        repo_id="microsoft/LightGBM",
        cutoff=TrainingCutoff(
            at=None,
            source=(
                "Entraîné sur nos bougies minute, un modèle par paire et par fold du juge, sur la "
                "fenêtre de sélection seulement (validation glissante, lot 10.8). Chaque "
                "prévision porte la fin d'entraînement du modèle qui l'a produite et n'est "
                "exploitable qu'après elle ; la table arena_models garde celle du dernier "
                "entraînement."
            ),
            kind="walk_forward",
        ),
        weight_repos=(),
        context_len=1440,
        default_status="active",
        description=(
            "LightGBM par paire, rendement à 15 min ; rendements, volatilités, volumes "
            "relatifs, distances aux moyennes (intelligent-trading-bot), séries externes"
        ),
        trained=True,
        trained_version="f1-h15",
        trained_license="MIT",
        trained_url="https://github.com/microsoft/LightGBM",
    ),
)


def model_info(key: str) -> ModelInfo:
    for info in MODELS:
        if info.key == key:
            return info
    raise KeyError(key)


def forecast_models() -> list[ModelInfo]:
    """Modeles de prevision pre-entraines (poids telecharges, inference du zoo)."""
    return [m for m in MODELS if m.kind == "forecast" and not m.trained]


def zoo_forecast_keys() -> list[str]:
    """Toutes les cles de prevision lisibles par `model_forecast`, LightGBM compris."""
    return [m.key for m in MODELS if m.kind == "forecast"]


def weights_ready(info: ModelInfo, data_dir: Path) -> bool:
    return all(is_downloaded(data_dir, spec) for spec in info.weights)


def load_forecast_model(info: ModelInfo, data_dir: Path) -> ForecastModel:
    """Charge l'adaptateur (importe torch). Leve FileNotFoundError si les poids manquent."""
    if info.kind != "forecast" or info.trained:
        raise ValueError(f"{info.key} n'est pas un modele de prevision pre-entraine")
    if not weights_ready(info, data_dir):
        raise FileNotFoundError(f"poids absents pour {info.key} : scripts/arena_models_pull.py")
    paths = [local_path(data_dir, spec) for spec in info.weights]
    if info.family == "kronos":
        from app.arena.models.kronos import KronosModel

        return KronosModel(
            info.key,
            paths[0],
            paths[1],
            info.version,
            info.cutoff,
            info.context_len,
            bar_min=info.bar_min,
            sample_count=info.sample_count,
        )
    if info.family == "chronos":
        from app.arena.models.chronos import ChronosModel

        return ChronosModel(info.key, paths[0], info.version, info.cutoff, info.context_len)
    if info.family == "tirex":
        from app.arena.models.tirex import TirexModel

        return TirexModel(info.key, paths[0], info.version, info.cutoff, info.context_len)
    raise ValueError(f"famille inconnue : {info.family}")


def load_sentiment_model(info: ModelInfo, data_dir: Path) -> SentimentModel:
    if info.kind != "sentiment":
        raise ValueError(f"{info.key} n'est pas un modele de sentiment")
    if not weights_ready(info, data_dir):
        raise FileNotFoundError(f"poids absents pour {info.key} : scripts/arena_models_pull.py")
    from app.arena.models.cryptobert import CryptoBertModel

    path = local_path(data_dir, info.weights[0])
    return CryptoBertModel(info.key, path, info.version, info.cutoff)


def _params(info: ModelInfo) -> str:
    return json.dumps(
        {
            "kind": info.kind,
            "context_len": info.context_len,
            "bar_min": info.bar_min,
            "sample_count": info.sample_count,
            "cutoff_kind": info.cutoff.kind,
            "weights": [f"{s.repo_id}@{s.revision}" for s in info.weights],
            "description": info.description,
        },
        ensure_ascii=False,
    )


def sync_registry(db: Session) -> int:
    """Aligne arena_models sur le registre. Les metadonnees viennent du code ; le statut et
    l'apport mesure, une fois en base, restent ceux de la base. Renvoie le nombre de lignes
    creees."""
    rows = {m.key: m for m in db.execute(select(ArenaModel)).scalars()}
    created = 0
    for info in MODELS:
        row = rows.get(info.key)
        if row is None:
            row = ArenaModel(key=info.key, status=info.default_status)
            db.add(row)
            created += 1
        row.family = info.family
        row.source = info.url
        row.version = info.version
        row.license = info.license
        if info.cutoff.kind == "walk_forward":
            # date du dernier entrainement, ecrite par record_training
            if row.training_cutoff is None:
                row.training_cutoff_source = info.cutoff.source
            row.params_json = json.dumps(
                _loads(row.params_json) | json.loads(_params(info)), ensure_ascii=False
            )
        else:
            row.training_cutoff = info.cutoff.at
            row.training_cutoff_source = info.cutoff.source
            row.params_json = _params(info)
    db.commit()
    return created


def _loads(raw: str | None) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def ensure_model_row(db: Session, key: str) -> ArenaModel | None:
    """Ligne arena_models d'un modele du registre, creee avec ses metadonnees si absente (base
    neuve sans `sync_registry`) ; None pour une cle inconnue. Sans commit."""
    row = db.execute(select(ArenaModel).where(ArenaModel.key == key)).scalar_one_or_none()
    if row is not None:
        return row
    try:
        info = model_info(key)
    except KeyError:
        return None
    row = ArenaModel(
        key=key, status=info.default_status, family=info.family, source=info.url,
        version=info.version, license=info.license, training_cutoff=info.cutoff.at,
        training_cutoff_source=info.cutoff.source, params_json=_params(info),
        contribution_json="{}",
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row


def record_training(db: Session, key: str, cutoff: datetime, summary: dict[str, Any]) -> None:
    """Fin du dernier entrainement d'un modele entraine sur nos donnees et compte rendu
    (`params_json.last_training`). Session de l'appelant, sans commit."""
    info = model_info(key)
    row = ensure_model_row(db, key)
    assert row is not None
    row.training_cutoff = cutoff
    row.training_cutoff_source = (
        f"{info.cutoff.source} Dernier entraînement : fenêtre close le "
        f"{cutoff.strftime('%Y-%m-%d %H:%M')} UTC."
    )
    row.params_json = json.dumps(
        _loads(row.params_json) | json.loads(_params(info)) | {"last_training": summary},
        ensure_ascii=False,
    )
