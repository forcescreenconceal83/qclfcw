# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Poids des modeles du zoo (ADR-031) : depots Hugging Face, revisions figees, dossiers locaux.

Les poids vivent dans <data_dir>/arena/models/<dossier>/, hors git (data/ est ignore). La
revision (commit Hugging Face) est figee pour que les previsions stockees restent
reproductibles : changer de revision revient a changer de version de modele.

Ce module ne depend ni de torch ni de huggingface_hub : il est importable partout.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WeightSpec:
    repo_id: str
    revision: str  # commit Hugging Face fige
    local_name: str  # dossier sous <data_dir>/arena/models/
    license: str
    # fichiers a telecharger (motifs glob) ; vide = tout le depot
    allow_patterns: tuple[str, ...] = ()
    # fichier de poids qui prouve le telechargement quand le depot n'a pas de config.json
    # (checkpoint Lightning de TiRex) ; vide = config.json et safetensors ou bin
    marker: str = ""


# Revisions relevees sur Hugging Face le 2026-11-02.
WEIGHTS: tuple[WeightSpec, ...] = (
    WeightSpec(
        "NeoQuasar/Kronos-mini",
        "f4e68697d9d5aed55cef5c96aabc3376bcad9f81",
        "kronos-mini",
        "MIT",
    ),
    WeightSpec(
        "NeoQuasar/Kronos-small",
        "901c26c1332695a2a8f243eb2f37243a37bea320",
        "kronos-small",
        "MIT",
    ),
    # tokenizer de Kronos-mini (contexte 2048), d'apres le README du depot officiel
    WeightSpec(
        "NeoQuasar/Kronos-Tokenizer-2k",
        "26966d0035065a0cae0ebad7af8ece35bc1fb51c",
        "kronos-tokenizer-2k",
        "MIT",
    ),
    # tokenizer de Kronos-small et Kronos-base (contexte 512)
    WeightSpec(
        "NeoQuasar/Kronos-Tokenizer-base",
        "0e0117387f39004a9016484a186a908917e22426",
        "kronos-tokenizer-base",
        "MIT",
    ),
    WeightSpec(
        "amazon/chronos-bolt-tiny",
        "a0e552de83495b5c28c14c71c374f3e33280b340",
        "chronos-bolt-tiny",
        "Apache-2.0",
    ),
    WeightSpec(
        "amazon/chronos-bolt-base",
        "5d9f166d69f47aef3401367a7b842e78fe97b121",
        "chronos-bolt-base",
        "Apache-2.0",
    ),
    WeightSpec(
        "amazon/chronos-2",
        "29ec3766d36d6f73f0696f85560a422f50e8498c",
        "chronos-2",
        "Apache-2.0",
    ),
    # le depot contient les memes poids en safetensors et en pytorch_model.bin : un seul suffit
    WeightSpec(
        "ElKulako/cryptobert",
        "9e37c910fe87727cb842a9ac55c6388256fe0f15",
        "cryptobert",
        "unknown",
        allow_patterns=("*.json", "*.txt", "*.safetensors", "README.md"),
    ),
    # TiRex v1 (ADR-039) : checkpoint Lightning seul ; le fichier ONNX du depot n'est pas utile
    WeightSpec(
        "NX-AI/TiRex",
        "63c740922493f5fbe60b277609ec62babfba2762",
        "tirex",
        "NXAI-Community-License",
        allow_patterns=("model.ckpt", "LICENSE", "README.md"),
        marker="model.ckpt",
    ),
)


def models_root(data_dir: Path) -> Path:
    return data_dir / "arena" / "models"


def spec_by_repo(repo_id: str) -> WeightSpec:
    for spec in WEIGHTS:
        if spec.repo_id == repo_id:
            return spec
    raise KeyError(repo_id)


def local_path(data_dir: Path, spec: WeightSpec) -> Path:
    return models_root(data_dir) / spec.local_name


def is_downloaded(data_dir: Path, spec: WeightSpec) -> bool:
    """Vrai si le dossier local contient une configuration et des poids."""
    d = local_path(data_dir, spec)
    if spec.marker:
        return (d / spec.marker).exists()
    if not (d / "config.json").exists():
        return False
    return any(d.glob("*.safetensors")) or any(d.glob("*.bin"))
