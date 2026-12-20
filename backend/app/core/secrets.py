# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Stockage chiffre (Fernet) des parametres saisis dans l'UI. Jamais en base, jamais en git.

Fichier : <secrets_dir>/secrets.json.enc ; cle : <secrets_dir>/.secret-key (600), generee au
premier usage. Les valeurs du fichier prennent le pas sur l'environnement.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.notify import is_discord_webhook
from app.core.settings_registry import FIELDS

# cles du store qui ne sont pas des champs du registre
EXTRA_KEYS = frozenset({"live_trading"})

log = get_logger(__name__)


class SecretStore:
    def __init__(self, directory: Path) -> None:
        self.dir = directory
        self.key_file = directory / ".secret-key"
        self.data_file = directory / "secrets.json.enc"

    def _fernet(self) -> Fernet:
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.key_file.exists():
            self.key_file.write_bytes(Fernet.generate_key())
            os.chmod(self.key_file, 0o600)
            log.info("secret_key_generated", path=str(self.key_file))
        return Fernet(self.key_file.read_bytes())

    def load(self) -> dict[str, Any]:
        if not self.data_file.exists():
            return {}
        try:
            raw = self._fernet().decrypt(self.data_file.read_bytes())
            data: dict[str, Any] = json.loads(raw)
            return data
        except (InvalidToken, ValueError) as exc:
            log.error("secrets_unreadable", error=str(exc))
            return {}

    def save(self, values: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        token = self._fernet().encrypt(json.dumps(values).encode())
        tmp = self.data_file.with_suffix(".tmp")
        tmp.write_bytes(token)
        os.chmod(tmp, 0o600)
        tmp.replace(self.data_file)

    def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Applique des changements ; une valeur None ou chaine vide supprime la cle."""
        # les cles retirees du registre (ex. telegram_*) disparaissent a la sauvegarde
        current = {k: v for k, v in self.load().items() if k in FIELDS or k in EXTRA_KEYS}
        for key, value in changes.items():
            if value is None or value == "":
                current.pop(key, None)
            else:
                current[key] = value
        self.save(current)
        return current


_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def coerce(key: str, value: Any) -> Any:
    spec = FIELDS[key]
    if spec.kind == "multiselect":
        items = value if isinstance(value, list) else str(value).split(",")
        chosen = [str(x).strip() for x in items if str(x).strip()]
        unknown = [x for x in chosen if x not in spec.options]
        if unknown:
            raise ValueError(f"{key}: valeurs hors options {unknown}")
        return ",".join(x for x in spec.options if x in chosen)
    if key == "discord_webhook_url" and not is_discord_webhook(str(value)):
        raise ValueError(
            "discord_webhook_url : URL de webhook Discord attendue "
            "(https://discord.com/api/webhooks/<id>/<jeton>)"
        )
    if key in {"daily_summary_time", "news_digest_time"} and not _TIME_RE.match(str(value).strip()):
        raise ValueError(f"{key} : format HH:MM attendu")
    if spec.kind == "number":
        return float(value)
    if spec.kind == "bool":
        return value if isinstance(value, bool) else str(value).lower() in {"1", "true", "yes"}
    if spec.kind == "select" and str(value) not in spec.options:
        raise ValueError(f"{key}: valeur {value!r} hors options {spec.options}")
    return str(value)


def apply_overrides(settings: Settings, values: dict[str, Any]) -> list[str]:
    """Ecrit les valeurs du store sur l'objet Settings partage. Retourne les cles appliquees."""
    applied: list[str] = []
    for key, value in values.items():
        if key == "live_trading":
            setattr(settings, key, bool(value))
            applied.append(key)
            continue
        if key not in FIELDS:
            continue
        try:
            setattr(settings, key, coerce(key, value))
            applied.append(key)
        except (ValueError, TypeError) as exc:
            log.warning("override_ignored", key=key, error=str(exc))
    return applied


_store: SecretStore | None = None


def get_store() -> SecretStore:
    global _store
    if _store is None:
        _store = SecretStore(get_settings().secrets_path)
    return _store


def set_store(store: SecretStore | None) -> None:
    global _store
    _store = store


def load_and_apply() -> list[str]:
    """Au demarrage : charge le store et l'applique aux Settings."""
    return apply_overrides(get_settings(), get_store().load())


def reset_singletons() -> None:
    """Invalide les singletons qui ont capture des parametres (LLM, notifier, ccxt)."""
    from app.agents import base as agents_base
    from app.core import notify
    from app.engines import registry

    agents_base.set_llm(None)
    notify.set_notifier(None)
    registry._market_data.cache_clear()
