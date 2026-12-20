"""Tests for app/core/router.py using httpx.MockTransport. Run: pytest tests/test_router.py -v"""
from __future__ import annotations

import asyncio
import json
from typing import Callable

import httpx

from app.core.router import LLMRouter
from app.db.telemetry import TraceStore
from app.schemas import ChatMessage

MSGS = [ChatMessage(role="system", content="Be brief."), ChatMessage(role="user", content="Hi there")]


def groq_ok(text: str = "groq says hi") -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                     "usage": {"prompt_tokens": 10, "completion_tokens": 5}})


def gemini_ok(text: str = "gemini says hi") -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}],
                                     "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 4}})


def run(handler: Callable[[httpx.Request], httpx.Response], store=None, groq="g", gem="m", **kw):
    """Run one completion; returns (result, router, request-log, sleeps)."""
    log: list[httpx.Request] = []
    sleeps: list[float] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        log.append(req)
        return handler(req)

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    async def go():
        client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
        r = LLMRouter(groq, gem, store, client=client, sleep=fake_sleep, **kw)
        res = await r.complete("openai/gpt-oss-20b", MSGS, 0.2, 100)
        return res, r

    res, r = asyncio.run(go())
    return res, r, log, sleeps


def test_groq_success() -> None:
    res, _, log, _ = run(lambda req: groq_ok())
    assert (res.provider, res.content, res.total_tokens) == ("groq", "groq says hi", 15)
    body = json.loads(log[0].content)
    assert body["max_tokens"] == 100 and log[0].headers["authorization"] == "Bearer g"


def test_429_short_retry_after_then_success() -> None:
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(429, headers={"retry-after": "1"}) if calls["n"] == 1 else groq_ok()

    res, _, _, sleeps = run(h)
    assert res.provider == "groq" and sleeps == [1.0]


def test_429_long_retry_after_fails_over_and_sets_cooldown() -> None:
    def h(req):
        return httpx.Response(429, headers={"retry-after": "30"}) if req.url.host == "api.groq.com" else gemini_ok()

    res, r, log, sleeps = run(h)
    assert res.provider == "gemini" and "groq:429" in res.chain and sleeps == []
    assert sum(q.url.host == "api.groq.com" for q in log) == 1  # no pointless retries
    assert r._cooldown["groq"] > 0


def test_cooldown_skips_groq_on_next_call() -> None:
    log: list[str] = []

    def h(req):
        log.append(req.url.host)
        return httpx.Response(429, headers={"retry-after": "30"}) if req.url.host == "api.groq.com" else gemini_ok()

    async def go():
        client = httpx.AsyncClient(transport=httpx.MockTransport(h))
        r = LLMRouter("g", "m", None, client=client)
        await r.complete("m", MSGS)
        return await r.complete("m", MSGS)

    res = asyncio.run(go())
    assert res.chain == ["groq:cooldown"] and log.count("api.groq.com") == 1


def test_5xx_retries_then_fails_over() -> None:
    def h(req):
        return httpx.Response(503) if req.url.host == "api.groq.com" else gemini_ok()

    res, _, log, sleeps = run(h)
    assert res.provider == "gemini" and sum(q.url.host == "api.groq.com" for q in log) == 2
    assert len(sleeps) == 1


def test_network_error_fails_over() -> None:
    def h(req):
        if req.url.host == "api.groq.com":
            raise httpx.ConnectTimeout("slow")
        return gemini_ok()

    res, *_ = run(h)
    assert res.provider == "gemini" and "groq:network" in res.chain


def test_gemini_payload_mapping() -> None:
    def h(req):
        return httpx.Response(500) if req.url.host == "api.groq.com" else gemini_ok()

    res, _, log, _ = run(h)
    g = next(q for q in log if q.url.host != "api.groq.com")
    body = json.loads(g.content)
    assert body["systemInstruction"]["parts"][0]["text"] == "Be brief."
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Hi there"}]}]
    assert body["generationConfig"]["maxOutputTokens"] == 100 and g.headers["x-goog-api-key"] == "m"
    assert res.prompt_tokens == 8


def test_everything_down_returns_offline_not_exception() -> None:
    res, *_ = run(lambda req: httpx.Response(429))
    assert res.provider == "offline" and "Hi there" in res.content


def test_no_keys_is_offline_without_http() -> None:
    res, _, log, _ = run(lambda req: groq_ok(), groq="", gem="")
    assert res.provider == "offline" and log == []


def test_bad_response_shape_fails_over() -> None:
    def h(req):
        return httpx.Response(200, json={"weird": 1}) if req.url.host == "api.groq.com" else gemini_ok()

    res, *_ = run(h)
    assert res.provider == "gemini" and "groq:bad_response" in res.chain


def test_auth_error_not_retried() -> None:
    def h(req):
        return httpx.Response(401) if req.url.host == "api.groq.com" else gemini_ok()

    _, _, log, sleeps = run(h)
    assert sum(q.url.host == "api.groq.com" for q in log) == 1 and sleeps == []


def test_cache_hit_skips_upstream_and_normalizes(tmp_path) -> None:
    store = TraceStore(str(tmp_path / "t.db"))
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return groq_ok()

    async def go():
        client = httpx.AsyncClient(transport=httpx.MockTransport(h))
        r = LLMRouter("g", "", store, client=client)
        first = await r.complete("m", MSGS, 0.2, 100)
        again = await r.complete("m", [ChatMessage(role="system", content="  BE  brief. "),
                                       ChatMessage(role="user", content="hi   THERE")], 0.2, 100)
        return first, again

    first, again = asyncio.run(go())
    assert calls["n"] == 1 and again.cache_hit and not first.cache_hit and again.content == first.content


def test_offline_results_are_not_cached(tmp_path) -> None:
    store = TraceStore(str(tmp_path / "t.db"))
    run(lambda req: httpx.Response(500), store=store)
    assert store.cache_get(LLMRouter.cache_key("openai/gpt-oss-20b", MSGS, 0.2, 100), 60) is None
