# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Reglages de l'arene (lot 10.11) : seuils et poids du juge, parametres du run nocturne.

Stockage : `strategy_params`, engine `arena`, une ligne par version. `params_json` porte une cle
`judge` (lue par `judge.load_judge_params`) et une cle `nightly` (lue par le run nocturne) ; les
autres cles eventuelles d'une version sont recopiees telles quelles dans la suivante. Une seule
version active : enregistrer desactive les precedentes et cree la version suivante.

Validation : `JudgeSettings` et `NightlySettings` sont stricts (champs inconnus refuses, types
exacts, bornes). Les bornes sont servies a l'interface par `bounds_of`, pour que la validation
cote client reste alignee. La lecture est tolerante : une valeur hors bornes ou une cle inconnue
en base ne casse pas le run, qui retombe sur les valeurs par defaut (avertissement journalise).

Toute modification est journalisee en evenement risk `arena_settings_changed` (severite `info`)
avec l'ancien et le nouveau jeu complets. Rien ici ne touche au mode live ni a l'etage 3.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import annotated_types
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.arena.judge import PARAMS_ENGINE, PARAMS_KEY, JudgeParams, load_judge_params
from app.core.logging import get_logger
from app.models import StrategyParams
from app.risk.events import emit

if TYPE_CHECKING:
    from app.arena.nightly import NightlyConfig

log = get_logger(__name__)

NIGHTLY_KEY = "nightly"
EVENT_TYPE = "arena_settings_changed"
DEFAULT_NOTE = "valeurs par defaut"

_STRICT = ConfigDict(extra="forbid", strict=True, frozen=True)


class WeightsSettings(BaseModel):
    """Poids des composantes du score (normalises par leur somme, au moins un poids non nul)."""

    model_config = _STRICT

    dsr: float = Field(0.30, ge=0.0, le=1.0)
    sharpe: float = Field(0.15, ge=0.0, le=1.0)
    loo: float = Field(0.20, ge=0.0, le=1.0)
    robustness: float = Field(0.15, ge=0.0, le=1.0)
    regimes: float = Field(0.10, ge=0.0, le=1.0)
    windows: float = Field(0.10, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _not_all_zero(self) -> WeightsSettings:
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("au moins un poids du score doit etre non nul")
        return self


class JudgeSettings(BaseModel):
    """Seuils et poids du juge, bornes pour l'edition (memes champs que `JudgeParams`)."""

    model_config = _STRICT

    # eliminatoires
    min_trades: int = Field(50, ge=1, le=5000)
    max_drawdown: float = Field(0.15, ge=0.01, le=0.9)
    max_pbo: float = Field(0.10, ge=0.01, le=0.5)
    # poids du score
    sharpe_target: float = Field(2.0, ge=0.5, le=10.0)
    weights: WeightsSettings = Field(default_factory=WeightsSettings)
    # verdicts et coffre-fort
    promote_score: float = Field(0.5, ge=0.0, le=1.0)
    mutate_score: float = Field(0.3, ge=0.0, le=1.0)
    vault_near_miss: float = Field(0.01, ge=0.0, le=0.1)
    vault_days: int = Field(30, ge=7, le=90)
    vault_cooldown_days: int = Field(15, ge=1, le=90)
    relative_to_market: bool = True
    # anti-surapprentissage
    max_promotions_per_lineage: int = Field(2, ge=1, le=50)
    loo_sharpe_min: float = Field(0.5, ge=-2.0, le=5.0)
    robustness_min: float = Field(0.5, ge=0.0, le=1.0)
    neighbors_k: int = Field(6, ge=1, le=20)
    require_multi_regime: bool = True
    regime_min_trades: int = Field(5, ge=1, le=100)
    regime_ma_minutes: int = Field(1440, ge=60, le=10080)
    regime_vol_mult: float = Field(0.5, ge=0.1, le=3.0)
    pbo_blocks: int = Field(16, ge=4, le=16)
    period_minutes: int = Field(60, ge=5, le=1440)
    selection_days: int = Field(60, ge=7, le=180)
    test_days: int = Field(15, ge=3, le=60)

    @model_validator(mode="after")
    def _consistent(self) -> JudgeSettings:
        if self.pbo_blocks % 2:
            raise ValueError("pbo_blocks doit etre pair")
        if self.mutate_score > self.promote_score:
            raise ValueError("le score de mutation doit etre au plus egal au score de promotion")
        if self.vault_cooldown_days > self.vault_days:
            raise ValueError("l'attente avant un nouveau coffre-fort ne peut pas depasser sa duree")
        return self

    def to_params(self) -> JudgeParams:
        return JudgeParams.model_validate(self.model_dump(mode="python"))


class NightlySettings(BaseModel):
    """Parametres reglables du run nocturne (le reste de `NightlyConfig` garde son defaut)."""

    model_config = _STRICT

    size: int = Field(5000, ge=50, le=10000)
    top_n: int = Field(500, ge=10, le=10000)
    max_promoted: int = Field(50, ge=0, le=200)
    fallback_top: int = Field(10, ge=1, le=100)
    offspring_share: float = Field(0.3, ge=0.0, le=0.9)
    crossover_share: float = Field(0.3, ge=0.0, le=1.0)
    mutations_per_mutate: int = Field(5, ge=1, le=20)
    external_share: float = Field(0.2, ge=0.0, le=1.0)
    rounds_per_day: int = Field(10, ge=1, le=10)
    extra_round_offspring_share: float = Field(0.1, ge=0.0, le=0.9)
    hour_utc: int = Field(2, ge=0, le=23)
    minute: int = Field(15, ge=0, le=59)

    @model_validator(mode="after")
    def _consistent(self) -> NightlySettings:
        if self.top_n > self.size:
            raise ValueError("le top de la passe fine ne peut pas depasser la population")
        return self


# champs de NightlySettings qui ne sont pas dans NightlyConfig (horaire du job)
SCHEDULE_FIELDS = ("hour_utc", "minute")


def apply_to_config(cfg: NightlyConfig, settings: NightlySettings) -> NightlyConfig:
    """Config du run avec les parametres reglables remplaces (horaire exclu)."""
    values = settings.model_dump(exclude=set(SCHEDULE_FIELDS))
    return replace(cfg, **values)


# --- bornes servies a l'interface ----------------------------------------------------------------


def bounds_of(model: type[BaseModel], prefix: str = "") -> dict[str, dict[str, Any]]:
    """Bornes de chaque champ numerique ou booleen (`weights.dsr` pour un champ imbrique)."""
    out: dict[str, dict[str, Any]] = {}
    for name, info in model.model_fields.items():
        key = f"{prefix}{name}"
        ann = info.annotation
        if isinstance(ann, type) and issubclass(ann, BaseModel):
            out |= bounds_of(ann, f"{key}.")
            continue
        entry: dict[str, Any] = {
            "type": "bool" if ann is bool else "int" if ann is int else "float",
            "min": None,
            "max": None,
        }
        for meta in info.metadata:
            if isinstance(meta, annotated_types.Ge):
                entry["min"] = meta.ge
            elif isinstance(meta, annotated_types.Le):
                entry["max"] = meta.le
        out[key] = entry
    return out


def judge_bounds() -> dict[str, dict[str, Any]]:
    return bounds_of(JudgeSettings)


def nightly_bounds() -> dict[str, dict[str, Any]]:
    return bounds_of(NightlySettings)


# --- lecture ------------------------------------------------------------------------------------


def active_row(session: Session) -> StrategyParams | None:
    return session.execute(
        select(StrategyParams)
        .where(StrategyParams.engine == PARAMS_ENGINE, StrategyParams.active.is_(True))
        .order_by(StrategyParams.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def _data_of(row: StrategyParams | None) -> dict[str, Any]:
    if row is None:
        return {}
    try:
        data = json.loads(row.params_json or "{}")
    except json.JSONDecodeError:
        log.warning("arena_settings_bad_json", version=row.version)
        return {}
    return data if isinstance(data, dict) else {}


def nightly_from_data(data: dict[str, Any]) -> NightlySettings:
    """Parametres du run nocturne d'une version ; defauts si absents ou invalides."""
    raw = data.get(NIGHTLY_KEY)
    if not isinstance(raw, dict):
        return NightlySettings()
    known = {k: v for k, v in raw.items() if k in NightlySettings.model_fields}
    try:
        return NightlySettings.model_validate(known, strict=False)
    except ValidationError as exc:
        log.warning("arena_nightly_settings_invalid", error=str(exc)[:300])
        return NightlySettings()


def load_nightly_settings(session: Session) -> tuple[NightlySettings, int]:
    """Version active des parametres du run nocturne (lecture seule) ; version 0 sans ligne."""
    row = active_row(session)
    return nightly_from_data(_data_of(row)), int(row.version) if row is not None else 0


def judge_values(params: JudgeParams) -> dict[str, Any]:
    """Valeurs du juge exposees a l'interface (celles de `JudgeSettings`, dans son ordre)."""
    dumped = params.model_dump(mode="json")
    return {k: dumped[k] for k in JudgeSettings.model_fields if k in dumped}


def current_values(session: Session) -> dict[str, Any]:
    """Jeu actif : juge (via `load_judge_params`), run nocturne, version, date et note."""
    row = active_row(session)
    params, version = load_judge_params(session)
    return {
        "version": version,
        "created_at": row.created_at if row is not None else None,
        "note": row.note if row is not None else "",
        "judge": judge_values(params),
        NIGHTLY_KEY: nightly_from_data(_data_of(row)).model_dump(mode="json"),
    }


def default_values() -> dict[str, Any]:
    return {
        "judge": JudgeSettings().model_dump(mode="json"),
        NIGHTLY_KEY: NightlySettings().model_dump(mode="json"),
    }


# --- ecriture -----------------------------------------------------------------------------------


def _merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def validate_update(
    current: dict[str, Any], judge: dict[str, Any] | None, nightly: dict[str, Any] | None
) -> tuple[JudgeSettings, NightlySettings]:
    """Jeu complet apres modification partielle (champs absents : valeur active), valide
    strictement. Leve `ValidationError` (ou `ValueError`) sur un champ inconnu ou hors bornes."""
    j = JudgeSettings.model_validate(_merge(current["judge"], judge or {}))
    n = NightlySettings.model_validate(_merge(current[NIGHTLY_KEY], nightly or {}))
    return j, n


def _flatten(d: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out |= _flatten(v, f"{prefix}{k}.")
        else:
            out[f"{prefix}{k}"] = v
    return out


def changes(old: dict[str, Any], new: dict[str, Any]) -> dict[str, list[Any]]:
    """Champs modifies : `judge.weights.dsr` -> [ancien, nouveau]."""
    a, b = _flatten(old), _flatten(new)
    return {k: [a.get(k), b[k]] for k in b if a.get(k) != b[k]}


def save_settings(
    session: Session,
    judge: JudgeSettings,
    nightly: NightlySettings,
    note: str = "",
    action: str = "update",
) -> StrategyParams | None:
    """Nouvelle version active (engine arena) et evenement risk `info`. Renvoie None si le jeu
    est identique au jeu actif (aucune version creee). L'appelant fait le commit."""
    row = active_row(session)
    current = current_values(session)
    old = {"judge": current["judge"], NIGHTLY_KEY: current[NIGHTLY_KEY]}
    new = {"judge": judge.model_dump(mode="json"), NIGHTLY_KEY: nightly.model_dump(mode="json")}
    diff = changes(old, new)
    if not diff:
        return None
    data = _data_of(row) | {PARAMS_KEY: new["judge"], NIGHTLY_KEY: new[NIGHTLY_KEY]}
    last = session.execute(
        select(func.max(StrategyParams.version)).where(StrategyParams.engine == PARAMS_ENGINE)
    ).scalar()
    version = int(last or 0) + 1
    session.execute(
        update(StrategyParams)
        .where(StrategyParams.engine == PARAMS_ENGINE, StrategyParams.active.is_(True))
        .values(active=False)
    )
    created = StrategyParams(
        engine=PARAMS_ENGINE,
        version=version,
        params_json=json.dumps(data),
        active=True,
        note=note.strip() or (DEFAULT_NOTE if action == "reset" else "reglages de l'arene"),
    )
    session.add(created)
    session.flush()
    emit(
        session,
        EVENT_TYPE,
        "info",
        {
            "action": action,
            "version": version,
            "previous_version": current["version"],
            "note": created.note,
            "changes": diff,
            "old": old,
            "new": new,
        },
        engine=PARAMS_ENGINE,
    )
    log.info("arena_settings_saved", version=version, action=action, changed=sorted(diff))
    return created
