from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.core.config import get_settings
from app.core.exceptions import ExternalLlmDeniedError, LlmNotConfiguredError

logger = logging.getLogger(__name__)


@dataclass
class LLMResult:
    text: str
    provider: str


class LLMClient:
    def generate(self, system: str, user: str, *, allow_external: bool) -> LLMResult | None:
        settings = get_settings()
        provider = settings.llm_provider.lower().strip()
        if provider in {"openai", "anthropic"}:
            if not (settings.allow_external_llm and allow_external):
                raise ExternalLlmDeniedError()
        if provider == "ollama":
            return self._ollama(system, user)
        if provider == "openai":
            return self._openai(system, user)
        if provider == "anthropic":
            return self._anthropic(system, user)
        raise LlmNotConfiguredError(provider)

    def _ollama(self, system: str, user: str) -> LLMResult | None:
        settings = get_settings()
        url = settings.ollama_base_url.rstrip("/") + "/api/chat"
        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                response = client.post(
                    url,
                    json={
                        "model": settings.ollama_model,
                        "stream": False,
                        "options": {"temperature": 0},
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                    },
                )
                response.raise_for_status()
                content = response.json().get("message", {}).get("content", "")
                if content.strip():
                    return LLMResult(text=content.strip(), provider="ollama")
        except Exception:
            logger.info("Ollama yanıt vermedi; çıkarımsal yedek kullanılacak.")
        return None

    def _openai(self, system: str, user: str) -> LLMResult:
        settings = get_settings()
        if not settings.openai_api_key:
            raise LlmNotConfiguredError("openai")
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            response = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "temperature": 0,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return LLMResult(text=content.strip(), provider="openai")

    def _anthropic(self, system: str, user: str) -> LLMResult:
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise LlmNotConfiguredError("anthropic")
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            response = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": settings.anthropic_model,
                    "max_tokens": 1200,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            response.raise_for_status()
            blocks = response.json().get("content", [])
            text = "".join(block.get("text", "") for block in blocks if block.get("type") == "text")
            return LLMResult(text=text.strip(), provider="anthropic")


llm_client = LLMClient()
