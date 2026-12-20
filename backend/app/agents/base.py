# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Wrapper Anthropic : sortie JSON validee par Pydantic, journal llm_calls, budget quotidien."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models import LlmCall

log = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

# Prix indicatifs USD par million de tokens (entree, sortie), pour le journal de cout.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-sonnet-5": (3.0, 15.0),
    "claude-opus-5": (15.0, 75.0),
    "claude-fable-5-1": (15.0, 75.0),
    "claude-haiku-4-5-20251001": (1.0, 5.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.5, 10.0),
    "gpt-4.1": (2.0, 8.0),
    "gpt-4.1-mini": (0.4, 1.6),
    "gpt-4.1-nano": (0.1, 0.4),
}


class LlmUnavailableError(RuntimeError):
    """Cle API absente ou budget epuise : l'appelant doit degrader proprement."""


class RawResponse(BaseModel):
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class LlmTransport(Protocol):
    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse: ...


class AnthropicTransport:
    def __init__(self, api_key: str) -> None:
        import anthropic

        self._client = anthropic.Anthropic(api_key=api_key)

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        msg = self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(getattr(b, "text", "") for b in msg.content)
        return RawResponse(
            text=text,
            input_tokens=int(msg.usage.input_tokens),
            output_tokens=int(msg.usage.output_tokens),
            model=msg.model,
        )


class OpenAITransport:
    def __init__(self, api_key: str) -> None:
        import openai

        self._client = openai.OpenAI(api_key=api_key)

    def complete(self, model: str, system: str, user: str, max_tokens: int) -> RawResponse:
        resp = self._client.chat.completions.create(
            model=model,
            max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
        )
        text = resp.choices[0].message.content or ""
        usage = resp.usage
        return RawResponse(
            text=text,
            input_tokens=int(usage.prompt_tokens) if usage else 0,
            output_tokens=int(usage.completion_tokens) if usage else 0,
            model=resp.model or model,
        )


def model_prices(model: str) -> tuple[float, float]:
    """Prix (entree, sortie) d'un modele. Les API renvoient souvent un nom date
    (`gpt-4o-mini-2024-07-18`) : on retient la cle connue la plus longue dont le nom commence.
    Modele inconnu : tarif prudent de Sonnet."""
    if model in PRICES_PER_MTOK:
        return PRICES_PER_MTOK[model]
    keys = [k for k in PRICES_PER_MTOK if model.startswith(f"{k}-")]
    return PRICES_PER_MTOK[max(keys, key=len)] if keys else (3.0, 15.0)


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = model_prices(model)
    return input_tokens / 1e6 * pin + output_tokens / 1e6 * pout


def spent_today(session: Session, now: datetime | None = None) -> float:
    now = now or datetime.now(UTC)
    start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    total = session.execute(
        select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(
            LlmCall.ts >= start, LlmCall.ts < start + timedelta(days=1)
        )
    ).scalar()
    return float(total or 0.0)


def extract_json(text: str) -> Any:
    """Tolere un bloc ```json ... ``` ou du texte autour de l'objet."""
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s[3:]
        if s.endswith("```"):
            s = s[:-3]
        s = s.strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start = s.find("{")
        end = s.rfind("}")
        if start >= 0 and end > start:
            return json.loads(s[start : end + 1])
        raise


class LlmClient:
    def __init__(
        self,
        settings: Settings | None = None,
        transport: LlmTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._transport = transport
        self.provider = self.settings.llm_provider
        self.model = self.settings.active_llm_model
        self.budget = self.settings.llm_daily_budget_usd

    @property
    def available(self) -> bool:
        return self._transport is not None or bool(self.settings.active_llm_key)

    def _get_transport(self) -> LlmTransport:
        if self._transport is None:
            key = self.settings.active_llm_key
            if not key:
                raise LlmUnavailableError(f"cle API {self.provider} absente")
            if self.provider == "openai":
                self._transport = OpenAITransport(key)
            else:
                self._transport = AnthropicTransport(key)
        return self._transport

    def call_json(
        self,
        session: Session,
        agent: str,
        system: str,
        user: str,
        schema: type[T],
        max_tokens: int = 2000,
    ) -> T:
        """Appel structure : la reponse doit etre un JSON conforme a `schema`. Journalise."""
        if spent_today(session) >= self.budget:
            from app.core.notify import Notification, page_url, publish

            publish(
                Notification(
                    category="ops",
                    severity="warning",
                    title="Budget quotidien LLM atteint",
                    body=f"{self.budget} USD depenses aujourd'hui : agents en mode degrade "
                    "jusqu'a demain.",
                    url=page_url("/journal?onglet=agents"),
                    dedup_key="llm_budget",
                    dedup_window_s=12 * 3600,
                )
            )
            raise LlmUnavailableError(f"budget quotidien LLM atteint ({self.budget} USD)")
        transport = self._get_transport()
        prompt_hash = hashlib.sha256((system + "\n" + user).encode()).hexdigest()[:16]
        system_full = (
            system
            + "\n\nReponds uniquement avec un objet JSON valide, sans texte autour, conforme a ce "
            + "schema JSON :\n"
            + json.dumps(schema.model_json_schema(), ensure_ascii=False)
        )
        row = LlmCall(agent=agent, model=self.model, prompt_hash=prompt_hash, response_json="")
        try:
            raw = transport.complete(self.model, system_full, user, max_tokens)
            row.input_tokens = raw.input_tokens
            row.output_tokens = raw.output_tokens
            row.model = raw.model or self.model
            row.cost_usd = estimate_cost(row.model, raw.input_tokens, raw.output_tokens)
            row.response_json = raw.text
            parsed = schema.model_validate(extract_json(raw.text))
            row.ok = True
            return parsed
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            row.ok = False
            row.error = f"reponse invalide: {exc}"[:2000]
            raise
        except Exception as exc:  # noqa: BLE001
            row.ok = False
            row.error = str(exc)[:2000]
            raise
        finally:
            session.add(row)
            session.flush()
            log.info(
                "llm_call", agent=agent, model=row.model, ok=row.ok, cost_usd=round(row.cost_usd, 5)
            )


_client: LlmClient | None = None


def get_llm() -> LlmClient:
    global _client
    if _client is None:
        _client = LlmClient()
    return _client


def set_llm(client: LlmClient | None) -> None:
    global _client
    _client = client
