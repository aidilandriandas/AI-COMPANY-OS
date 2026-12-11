"""Jembatan Settings backend → adapter chat model (key tetap di proses backend)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.services.ai_credentials import Overrides, load_overrides
from integrations.llm.chat import ChatModel, LLMConfig, billed_usage, get_chat_model
from integrations.llm.registry import ProviderStatus, provider_status


def llm_config(settings: Settings, overrides: Overrides | None = None) -> LLMConfig:
    """Nilai dari Settings dashboard (terenkripsi di database) mengalahkan `.env`."""
    o = load_overrides(settings) if overrides is None else overrides
    prices = {**settings.gemini_prices, **o.gemini_prices}
    return LLMConfig(
        anthropic_api_key=o.anthropic_api_key or settings.effective_anthropic_key,
        anthropic_base_url=settings.anthropic_base_url,
        ollama_base_url=o.ollama_base_url or settings.ollama_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        max_output_tokens=settings.llm_max_output_tokens,
        anthropic_effort=settings.anthropic_effort,
        gemini_api_key=o.gemini_api_key or settings.effective_gemini_key,
        gemini_base_url=settings.gemini_base_url,
        gemini_prices=tuple((m, p[0], p[1]) for m, p in sorted(prices.items())),
    )


def chat_model(settings: Settings, provider: str, model: str) -> ChatModel:
    return get_chat_model(provider, model, llm_config(settings))


def ai_status(settings: Settings, provider: str, overrides: Overrides | None = None) -> ProviderStatus:
    name = (provider or "").strip().lower()
    if name in ("anthropic", "gemini"):
        config = llm_config(settings, overrides)
        has_key = bool(config.anthropic_api_key if name == "anthropic" else config.gemini_api_key)
    else:
        has_key = bool(settings.ai_api_key.get_secret_value())
    return provider_status("ai", name, has_key)


def record_billed_failure(db: Session, exc: BaseException, **kwargs: Any) -> None:
    """Catat biaya panggilan yang gagal tapi tetap ditagih (mis. refusal) ke Budget Engine."""
    billed = billed_usage(exc)
    if billed is None:
        return
    from backend.app.services import budget

    budget.record_safely(
        db,
        kind="llm",
        input_tokens=billed.input_tokens,
        output_tokens=billed.output_tokens,
        cost=billed.cost,
        **kwargs,
    )
