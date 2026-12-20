"""LLM router: Groq primary -> Gemini fallback -> offline echo. Never raises to callers.

Handles HTTP 429 (``retry-after`` aware), 5xx and network errors with bounded exponential
backoff, a per-provider cooldown after long rate-limit waits, and a normalized-prompt
response cache so repeated demo clicks cost zero quota.
"""
from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

import httpx

from app.db.telemetry import TraceStore
from app.schemas import ChatMessage

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_INLINE_WAIT_S = 3.0  # longer retry-after -> fail over immediately instead of sleeping


@dataclass
class LLMResult:
    """Normalized upstream result."""

    content: str
    model: str
    provider: str  # groq | gemini | offline
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit: bool = False
    llm_ms: float = 0.0  # upstream network time only (0 on cache hit / offline)
    chain: list[str] = field(default_factory=list)  # failure notes, e.g. ["groq:429"]

    @property
    def total_tokens(self) -> int:
        """Prompt + completion tokens."""
        return self.prompt_tokens + self.completion_tokens


def _retry_after(resp: httpx.Response) -> Optional[float]:
    try:
        return max(0.0, float(resp.headers.get("retry-after", "")))
    except ValueError:
        return None


class LLMRouter:
    """Routes chat requests across providers with retry, cooldown and caching."""

    def __init__(self, groq_key: str = "", gemini_key: str = "", store: Optional[TraceStore] = None,
                 gemini_model: str = "gemini-2.5-flash", timeout_s: float = 8.0, max_retries: int = 1,
                 cache_ttl_s: float = 3600.0, client: Optional[httpx.AsyncClient] = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.keys = {"groq": groq_key, "gemini": gemini_key}
        self.store = store
        self.gemini_model = gemini_model
        self.max_retries = max_retries
        self.cache_ttl_s = cache_ttl_s
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_s)
        self._sleep = sleep
        self._clock = clock
        self._cooldown: dict[str, float] = {}

    async def aclose(self) -> None:
        """Close the HTTP client if this router created it."""
        if self._owns_client:
            await self._client.aclose()

    @property
    def configured(self) -> bool:
        """True if at least one upstream key is set."""
        return any(self.keys.values())

    @staticmethod
    def cache_key(model: str, messages: list[ChatMessage], temperature: float,
                  max_tokens: Optional[int]) -> str:
        """SHA-256 over model + whitespace/case-normalized messages + params."""
        norm = "\x1f".join(f"{m.role}:{' '.join(m.content.lower().split())}" for m in messages)
        return hashlib.sha256(f"{model}|{temperature}|{max_tokens}|{norm}".encode()).hexdigest()

    # ---- public API -----------------------------------------------------
    async def complete(self, model: str, messages: list[ChatMessage], temperature: float = 0.2,
                       max_tokens: Optional[int] = None) -> LLMResult:
        """Return a completion from cache, Groq, Gemini or the offline fallback."""
        key = self.cache_key(model, messages, temperature, max_tokens)
        if self.store is not None:
            hit = self.store.cache_get(key, self.cache_ttl_s)
            if hit:
                return LLMResult(**hit, cache_hit=True)
        chain: list[str] = []
        for provider in ("groq", "gemini"):
            if not self.keys[provider]:
                continue
            if self._clock() < self._cooldown.get(provider, 0.0):
                chain.append(f"{provider}:cooldown")
                continue
            t0 = time.perf_counter()
            res = await self._try(provider, model, messages, temperature, max_tokens, chain)
            if res is not None:
                res.llm_ms = (time.perf_counter() - t0) * 1000.0
                res.chain = chain
                if self.store is not None:
                    self.store.cache_put(key, {"content": res.content, "model": res.model,
                                               "provider": res.provider,
                                               "prompt_tokens": res.prompt_tokens,
                                               "completion_tokens": res.completion_tokens})
                return res
        last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        return LLMResult(content=f"[offline demo mode: no upstream LLM reachable] Echo: {last_user[:200]}",
                         model=model, provider="offline", chain=chain)

    # ---- internals ------------------------------------------------------
    def _build(self, provider: str, model: str, messages: list[ChatMessage], temperature: float,
               max_tokens: Optional[int]) -> tuple[str, dict[str, str], dict[str, Any]]:
        if provider == "groq":
            body: dict[str, Any] = {"model": model, "temperature": temperature,
                                    "messages": [m.model_dump() for m in messages]}
            if max_tokens:
                body["max_tokens"] = max_tokens
            return GROQ_URL, {"Authorization": f"Bearer {self.keys['groq']}"}, body
        system = "\n".join(m.content for m in messages if m.role == "system")
        body = {"contents": [{"role": "model" if m.role == "assistant" else "user",
                              "parts": [{"text": m.content}]} for m in messages if m.role != "system"],
                "generationConfig": {"temperature": temperature}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if max_tokens:
            body["generationConfig"]["maxOutputTokens"] = max_tokens
        return (GEMINI_URL.format(model=self.gemini_model),
                {"x-goog-api-key": self.keys["gemini"]}, body)

    def _parse(self, provider: str, model: str, data: dict[str, Any]) -> LLMResult:
        if provider == "groq":
            u = data.get("usage") or {}
            return LLMResult(content=data["choices"][0]["message"]["content"] or "", model=model,
                             provider="groq", prompt_tokens=int(u.get("prompt_tokens", 0)),
                             completion_tokens=int(u.get("completion_tokens", 0)))
        u = data.get("usageMetadata") or {}
        text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        return LLMResult(content=text, model=self.gemini_model, provider="gemini",
                         prompt_tokens=int(u.get("promptTokenCount", 0)),
                         completion_tokens=int(u.get("candidatesTokenCount", 0)))

    def _backoff(self, attempt: int) -> float:
        return min(0.4 * (2 ** attempt), 2.0)

    async def _try(self, provider: str, model: str, messages: list[ChatMessage], temperature: float,
                   max_tokens: Optional[int], chain: list[str]) -> Optional[LLMResult]:
        url, headers, body = self._build(provider, model, messages, temperature, max_tokens)
        wait, last_429 = 0.0, False
        for attempt in range(self.max_retries + 1):
            last_429 = False
            try:
                resp = await self._client.post(url, headers=headers, json=body)
            except (httpx.TimeoutException, httpx.TransportError):
                chain.append(f"{provider}:network")
                wait = self._backoff(attempt)
            else:
                if resp.status_code == 200:
                    try:
                        return self._parse(provider, model, resp.json())
                    except (KeyError, IndexError, ValueError, TypeError, AttributeError):
                        chain.append(f"{provider}:bad_response")
                        return None
                chain.append(f"{provider}:{resp.status_code}")
                if resp.status_code == 429:
                    last_429 = True
                    ra = _retry_after(resp)
                    if ra is not None and ra > MAX_INLINE_WAIT_S:
                        self._cooldown[provider] = self._clock() + ra
                        return None
                    wait = ra if ra is not None else self._backoff(attempt)
                elif resp.status_code >= 500:
                    wait = self._backoff(attempt)
                else:  # 400/401/403/404...: retrying won't help
                    return None
            if attempt < self.max_retries:
                await self._sleep(wait)
        if last_429:
            self._cooldown[provider] = self._clock() + 5.0
        return None
