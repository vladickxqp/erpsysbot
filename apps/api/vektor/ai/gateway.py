"""The only door to AI models: configuration, budgets, validation, caching, fallback and the usage log."""

import hashlib
import json
import time
import uuid
from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vektor.ai.models import AiCache, AiUsageLog
from vektor.ai.providers.base import TRANSIENT, Provider, ProviderError
from vektor.ai.roles import Role, system_prompt
from vektor.core.config import Settings, get_settings
from vektor.core.db import new_session, utcnow
from vektor.core.errors import AppError

Tier = Literal["smart", "fast"]

# Tests replace provider construction here.
_override: dict[str, Provider] = {}


def set_provider_override(name: str, provider: Provider | None) -> None:
    if provider is None:
        _override.pop(name, None)
    else:
        _override[name] = provider


def build_provider(name: str, settings: Settings) -> Provider | None:
    if name in _override:
        return _override[name]
    if name == "anthropic" and settings.anthropic_api_key:
        from vektor.ai.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            settings.anthropic_api_key, settings.anthropic_model_smart, settings.anthropic_model_fast
        )
    if name == "gemini" and settings.gemini_api_key:
        from vektor.ai.providers.gemini_provider import GeminiProvider

        return GeminiProvider(
            settings.gemini_api_key, settings.gemini_model_smart, settings.gemini_model_fast
        )
    return None


def _month_start():
    now = utcnow()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_spent_micros(db: Session) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(AiUsageLog.cost_micros), 0)).where(
                AiUsageLog.created_at >= _month_start()
            )
        )
        or 0
    )


def user_requests_today(db: Session, owner_id: uuid.UUID) -> int:
    since = utcnow() - timedelta(hours=24)
    return int(
        db.scalar(
            select(func.count()).where(
                AiUsageLog.owner_id == owner_id,
                AiUsageLog.created_at >= since,
                AiUsageLog.cache_hit.is_(False),
            )
        )
        or 0
    )


def status(db: Session, owner_id: uuid.UUID | None) -> dict:
    settings = get_settings()
    primary = build_provider(settings.ai_provider, settings)
    fallback = (
        build_provider(settings.ai_fallback_provider, settings) if settings.ai_fallback_provider else None
    )
    return {
        "configured": primary is not None,
        "provider": settings.ai_provider,
        "models": primary.models() if primary else None,
        "fallback": settings.ai_fallback_provider if fallback else None,
        "currency": settings.ai_currency,
        "month_spent": month_spent_micros(db) / 1_000_000,
        "month_budget": settings.ai_monthly_budget,
        "today_used": user_requests_today(db, owner_id) if owner_id else 0,
        "today_limit": settings.ai_user_daily_requests,
    }


def cost_micros(settings: Settings, model: str, input_tokens: int, output_tokens: int) -> int | None:
    price = settings.prices().get(model)
    if price is None:
        return None
    return round(input_tokens * price[0] + output_tokens * price[1])  # per-million price x tokens = micros


def _log(db: Session, **fields) -> None:
    """Usage is committed on its own connection: a call that cost money stays counted even when the
    request that made it fails and rolls back."""
    del db
    with new_session() as own:
        own.add(AiUsageLog(**fields))
        own.commit()


def complete_json[T: BaseModel](
    db: Session,
    *,
    task: str,
    role: Role,
    user: str,
    schema: type[T],
    owner_id: uuid.UUID | None,
    tier: Tier = "smart",
    instructions: str | None = None,
    max_tokens: int = 4000,
    cache_days: int | None = None,
) -> T:
    """Ask the configured model for JSON matching `schema` and return it validated.

    Raises AppError: ai_not_configured, ai_budget_exhausted, ai_daily_limit, ai_failed.
    """
    settings = get_settings()
    primary = build_provider(settings.ai_provider, settings)
    if primary is None:
        raise AppError("ai_not_configured", 503)
    if settings.ai_monthly_budget > 0 and month_spent_micros(db) >= settings.ai_monthly_budget * 1_000_000:
        raise AppError("ai_budget_exhausted", 503)
    if owner_id and user_requests_today(db, owner_id) >= settings.ai_user_daily_requests:
        raise AppError("ai_daily_limit", 429)

    system = system_prompt(role, instructions)
    providers = [primary]
    if settings.ai_fallback_provider and settings.ai_fallback_provider != settings.ai_provider:
        fallback = build_provider(settings.ai_fallback_provider, settings)
        if fallback:
            providers.append(fallback)

    schema_text = json.dumps(schema.model_json_schema(), sort_keys=True)
    last_error = "ai_failed"
    for provider in providers:
        model = provider.models()[tier]
        key = hashlib.sha256(
            "\x1f".join([task, provider.name, model, system, user, schema_text]).encode()
        ).hexdigest()
        if cache_days:
            cached = db.get(AiCache, key)
            if cached and cached.expires_at > utcnow():
                try:
                    result = schema.model_validate(cached.response)
                    _log(
                        db,
                        owner_id=owner_id,
                        provider=provider.name,
                        model=model,
                        task=task,
                        cost_micros=0,
                        status="ok",
                        cache_hit=True,
                    )
                    return result
                except ValidationError:
                    db.delete(cached)

        prompt = user
        for attempt in range(2):
            started = time.monotonic()
            try:
                out = provider.generate(
                    model=model,
                    system=system,
                    user=prompt,
                    schema=schema,
                    max_tokens=max_tokens,
                    timeout=settings.ai_timeout_seconds,
                )
            except ProviderError as exc:
                _log(
                    db,
                    owner_id=owner_id,
                    provider=provider.name,
                    model=model,
                    task=task,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    status="error",
                    error_code=exc.kind,
                )
                last_error = "ai_failed" if exc.kind != "auth" else "ai_auth"
                if exc.kind in TRANSIENT:
                    break  # next provider, if any
                raise AppError(last_error, 502, extra={"reason": exc.kind}) from exc
            duration = int((time.monotonic() - started) * 1000)
            cost = cost_micros(settings, model, out.input_tokens, out.output_tokens)
            try:
                result = schema.model_validate_json(out.text)
            except ValidationError as exc:
                _log(
                    db,
                    owner_id=owner_id,
                    provider=provider.name,
                    model=model,
                    task=task,
                    input_tokens=out.input_tokens,
                    output_tokens=out.output_tokens,
                    cost_micros=cost,
                    duration_ms=duration,
                    status="invalid",
                    error_code="schema",
                )
                if attempt == 0:
                    prompt = (
                        f"{user}\n\nYour previous answer did not match the schema. Errors:\n"
                        f"{exc.errors(include_url=False)[:10]}\nAnswer again with valid JSON only."
                    )
                    continue
                last_error = "ai_failed"
                break
            _log(
                db,
                owner_id=owner_id,
                provider=provider.name,
                model=model,
                task=task,
                input_tokens=out.input_tokens,
                output_tokens=out.output_tokens,
                cost_micros=cost,
                duration_ms=duration,
                status="ok",
            )
            if cache_days:
                db.merge(
                    AiCache(
                        key=key,
                        task=task,
                        model=model,
                        response=result.model_dump(mode="json"),
                        expires_at=utcnow() + timedelta(days=cache_days),
                    )
                )
            return result
    raise AppError(last_error, 502)
