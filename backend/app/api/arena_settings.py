# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""AI Arena, reglages (lot 10.11) : seuils et poids du juge, parametres et horaire du run nocturne.

Routes sous /arena/settings, dans un routeur a part de `api/arena.py`. Chaque enregistrement cree
une version de `strategy_params` (engine `arena`) et un evenement risk `info` ; le detail du
stockage et de la validation est dans `arena/settings.py`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.arena import settings as arena_settings
from app.core import scheduler
from app.core.db import get_db

router = APIRouter(prefix="/arena", tags=["arena"])


class BoundOut(BaseModel):
    type: str  # int | float | bool
    min: float | None
    max: float | None


class SettingsSetOut(BaseModel):
    judge: dict[str, Any]
    nightly: dict[str, Any]


class SettingsBoundsOut(BaseModel):
    judge: dict[str, BoundOut]
    nightly: dict[str, BoundOut]


class ArenaSettingsOut(BaseModel):
    version: int  # 0 : aucune version en base, valeurs par defaut
    created_at: datetime | None
    note: str
    is_default: bool
    judge: dict[str, Any]
    nightly: dict[str, Any]
    defaults: SettingsSetOut
    bounds: SettingsBoundsOut
    nightly_next_run: datetime | None


class ArenaSettingsIn(BaseModel):
    """Modification partielle : les champs absents gardent leur valeur active."""

    model_config = ConfigDict(extra="forbid")

    judge: dict[str, Any] | None = None
    nightly: dict[str, Any] | None = None
    note: str = Field("", max_length=200)


class ArenaSettingsResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field("", max_length=200)


def _out(db: Session) -> ArenaSettingsOut:
    cur = arena_settings.current_values(db)
    defaults = arena_settings.default_values()
    return ArenaSettingsOut(
        version=cur["version"],
        created_at=cur["created_at"],
        note=cur["note"],
        is_default=cur["judge"] == defaults["judge"] and cur["nightly"] == defaults["nightly"],
        judge=cur["judge"],
        nightly=cur["nightly"],
        defaults=SettingsSetOut(**defaults),
        bounds=SettingsBoundsOut(
            judge={k: BoundOut(**v) for k, v in arena_settings.judge_bounds().items()},
            nightly={k: BoundOut(**v) for k, v in arena_settings.nightly_bounds().items()},
        ),
        nightly_next_run=scheduler.arena_nightly_next_run(),
    )


def _errors(exc: ValidationError) -> list[dict[str, Any]]:
    return [
        {"field": ".".join(str(p) for p in e["loc"]) or None, "message": e["msg"]}
        for e in exc.errors()
    ]


@router.get("/settings", response_model=ArenaSettingsOut)
def get_settings(db: Session = Depends(get_db)) -> ArenaSettingsOut:
    return _out(db)


def _save(
    db: Session,
    judge: arena_settings.JudgeSettings,
    nightly: arena_settings.NightlySettings,
    note: str,
    action: str,
) -> ArenaSettingsOut:
    row = arena_settings.save_settings(db, judge, nightly, note=note, action=action)
    db.commit()
    if row is not None:
        scheduler.reschedule_arena_nightly(nightly.hour_utc, nightly.minute)
    return _out(db)


@router.put("/settings", response_model=ArenaSettingsOut)
def put_settings(body: ArenaSettingsIn, db: Session = Depends(get_db)) -> ArenaSettingsOut:
    """Nouvelle version des reglages ; 422 avec le champ fautif si une valeur sort des bornes.
    Un jeu identique au jeu actif ne cree pas de version."""
    current = arena_settings.current_values(db)
    try:
        judge, nightly = arena_settings.validate_update(current, body.judge, body.nightly)
    except ValidationError as exc:
        raise HTTPException(422, _errors(exc)) from exc
    return _save(db, judge, nightly, body.note, "update")


@router.post("/settings/reset", response_model=ArenaSettingsOut)
def reset_settings(
    body: ArenaSettingsResetIn | None = None, db: Session = Depends(get_db)
) -> ArenaSettingsOut:
    """Revient aux valeurs par defaut en creant une nouvelle version (aucune si deja par defaut)."""
    note = body.note if body is not None else ""
    return _save(
        db, arena_settings.JudgeSettings(), arena_settings.NightlySettings(), note, "reset"
    )
