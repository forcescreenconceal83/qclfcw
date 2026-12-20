# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.logging import get_logger
from app.core.secrets import apply_overrides, get_store, reset_singletons
from app.core.settings_registry import FIELDS, GROUPS, LIVE_CONFIRM_PHRASE
from app.risk.events import emit

router = APIRouter(prefix="/settings", tags=["settings"])
log = get_logger(__name__)


class FieldOut(BaseModel):
    key: str
    label: str
    group: str
    kind: str
    options: list[str] | None = None
    value: str | float | bool | None
    set: bool
    source: str
    description: str
    restart_required: bool
    multiline: bool = False


class GroupOut(BaseModel):
    id: str
    label: str
    description: str
    test_target: str | None


class SettingsOut(BaseModel):
    groups: list[GroupOut]
    fields: list[FieldOut]


class SettingsIn(BaseModel):
    values: dict[str, str | float | bool | None]


class TestOut(BaseModel):
    ok: bool
    message: str
    details: dict[str, Any] | None = None


class Requirement(BaseModel):
    label: str
    ok: bool


class ModeOut(BaseModel):
    mode: str
    live_trading_flag: bool
    confirm_phrase: str
    requirements: list[Requirement]


class ModeIn(BaseModel):
    mode: str
    confirm: str | None = None


def _mask(value: str) -> str:
    return "••••" + value[-4:] if len(value) >= 4 else "••••"


def _default(key: str) -> Any:
    return Settings.model_fields[key].default


def build_settings_out(settings: Settings) -> SettingsOut:
    stored = get_store().load()
    fields: list[FieldOut] = []
    for spec in FIELDS.values():
        current = getattr(settings, spec.key)
        is_set = current not in ("", None)
        if spec.key in stored:
            source = "panel"
        elif is_set and current != _default(spec.key):
            source = "env"
        else:
            source = "default"
        value: str | float | bool | None
        if spec.kind == "secret":
            value = _mask(str(current)) if is_set else None
        elif spec.kind == "number":
            value = float(current)
        elif spec.kind == "bool":
            value = bool(current)
        else:
            value = str(current)
        fields.append(
            FieldOut(
                key=spec.key,
                label=spec.label,
                group=spec.group,
                kind=spec.kind,
                options=list(spec.options) or None,
                value=value,
                set=is_set,
                source=source,
                description=spec.description,
                restart_required=spec.restart_required,
                multiline=spec.multiline,
            )
        )
    groups = [
        GroupOut(id=g.id, label=g.label, description=g.description, test_target=g.test_target)
        for g in GROUPS
    ]
    return SettingsOut(groups=groups, fields=fields)


@router.get("", response_model=SettingsOut)
def get_all(settings: Settings = Depends(get_settings)) -> SettingsOut:
    return build_settings_out(settings)


@router.put("", response_model=SettingsOut)
def update(body: SettingsIn, settings: Settings = Depends(get_settings)) -> SettingsOut:
    unknown = [k for k in body.values if k not in FIELDS]
    if unknown:
        raise HTTPException(400, f"parametres inconnus : {', '.join(unknown)}")
    changes: dict[str, Any] = {}
    for key, value in body.values.items():
        if value is None or value == "":
            changes[key] = None
            continue
        try:
            from app.core.secrets import coerce

            changes[key] = coerce(key, value)
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, str(exc)) from exc
    stored = get_store().update(changes)
    # cles supprimees : retour a la valeur env / defaut
    for key, value in changes.items():
        if value is None:
            setattr(settings, key, _env_or_default(key))
    apply_overrides(settings, stored)
    reset_singletons()
    log.info("settings_updated", keys=sorted(changes))
    return build_settings_out(settings)


def _env_or_default(key: str) -> Any:
    fresh = Settings()
    return getattr(fresh, key)


@router.post("/test/{target}", response_model=TestOut)
def test_target(target: str, settings: Settings = Depends(get_settings)) -> TestOut:
    from app.core.settings_tests import run_test

    if target == "llm":
        target = settings.llm_provider
    try:
        return TestOut(**run_test(target, settings))
    except KeyError as exc:
        raise HTTPException(404, f"cible inconnue : {target}") from exc


def mode_out(settings: Settings) -> ModeOut:
    reqs = [
        Requirement(label="Cle API exchange renseignee", ok=bool(settings.exchange_api_key)),
        Requirement(
            label="Notifications Discord configurees",
            ok=settings.discord_enabled and bool(settings.discord_webhook_url),
        ),
    ]
    return ModeOut(
        mode=settings.mode,
        live_trading_flag=settings.live_trading,
        confirm_phrase=LIVE_CONFIRM_PHRASE,
        requirements=reqs,
    )


@router.get("/mode", response_model=ModeOut)
def get_mode(settings: Settings = Depends(get_settings)) -> ModeOut:
    return mode_out(settings)


@router.post("/mode", response_model=ModeOut)
def set_mode(
    body: ModeIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> ModeOut:
    if body.mode not in {"paper", "live"}:
        raise HTTPException(400, "mode : paper ou live")
    # ADR-029 : interrupteur + phrase, plus de fichier de confirmation
    if body.mode == "live" and (body.confirm or "").strip() != LIVE_CONFIRM_PHRASE:
        raise HTTPException(409, f"phrase de confirmation attendue : {LIVE_CONFIRM_PHRASE}")
    stored = get_store().update({"live_trading": body.mode == "live"})
    apply_overrides(settings, stored)
    emit(
        db,
        "mode_changed",
        "critical" if body.mode == "live" else "warning",
        {"mode": body.mode, "by": "human"},
        action="mode_" + body.mode,
    )
    db.commit()
    log.info("mode_changed", mode=settings.mode)
    return mode_out(settings)
