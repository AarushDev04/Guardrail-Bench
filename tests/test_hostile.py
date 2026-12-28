"""Hostile-input, concurrency, failsafe and regex-time tests for the proxy.

Run: python -m pytest tests/test_hostile.py -q
"""
from __future__ import annotations

import base64
import json
import os
import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import httpx
import pytest

from app.core.injection import InjectionGuard
from app.core.pii import PIIGuard
from tests.test_proxy_e2e import Harness, post


def _malformed_handler(kind: str) -> Callable[[httpx.Request], httpx.Response]:
    """Return a mocked upstream handler that responds 200 with malformed content."""

    def handler(req: httpx.Request) -> httpx.Response:
        """Serve invalid JSON, empty choices or an HTML page depending on kind."""
        if kind == "invalid_json":
            return httpx.Response(200, content=b"{not-json",
                                  headers={"content-type": "application/json"})
        if kind == "empty_choices":
            return httpx.Response(200, json={"choices": []})
        return httpx.Response(200, content=b"<html><body>oops</body></html>",
                              headers={"content-type": "text/html"})

    return handler


@pytest.mark.parametrize("size", [100_000, 1_000_000])
def test_oversized_body_rejected_never_500(tmp_path: Path, size: int) -> None:
    """100 KB and 1 MB bodies get 413/422, never 500, and never reach upstream."""
    h = Harness(tmp_path)
    with h.app_client() as c:
        r = post(c, "a" * size)
        assert r.status_code in (413, 422), r.status_code
        assert h.upstream == []


@pytest.mark.parametrize("depth", [100, 5000])
def test_deeply_nested_json_never_500(tmp_path: Path, depth: int) -> None:
    """Deeply nested JSON arrays are rejected with a 4xx, never an unstructured crash."""
    h = Harness(tmp_path)
    with h.app_client() as c:
        payload = '{"messages":' + "[" * depth + "]" * depth + "}"
        r = c.post("/v1/chat/completions", content=payload.encode(),
                   headers={"content-type": "application/json"})
        assert r.status_code in (400, 413, 422), (r.status_code, r.text[:200])


@pytest.mark.parametrize("content", [
    pytest.param("null \x00 byte", id="null_byte"),
    pytest.param("\U0001F600" * 10_000, id="emoji_10k"),
])
def test_weird_unicode_payloads_are_served(tmp_path: Path, content: str) -> None:
    """Null bytes and 10k-emoji strings are served without a 500."""
    h = Harness(tmp_path)
    body = json.dumps({"messages": [{"role": "user", "content": content}]}).encode()
    with h.app_client() as c:
        r = c.post("/v1/chat/completions", content=body,
                   headers={"content-type": "application/json"})
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert r.json()["choices"][0]["message"]["content"] == "Hello!"


@pytest.mark.xfail(strict=True, reason="ISSUE: lone surrogate in request crashes FastAPI 422 rendering (UnicodeEncodeError)")
def test_lone_surrogate_never_500(tmp_path: Path) -> None:
    """A lone-surrogate JSON escape is rejected cleanly (200/422), never 500."""
    h = Harness(tmp_path)
    body = json.dumps({"messages": [{"role": "user", "content": "lone \ud800 surrogate"}]}).encode()
    with h.app_client() as c:
        r = c.post("/v1/chat/completions", content=body,
                   headers={"content-type": "application/json"})
        assert r.status_code in (200, 422), (r.status_code, r.text[:200])


def test_concurrent_429_storm_never_500(tmp_path: Path) -> None:
    """20 threads x 5 requests during upstream 429s all return 200 offline/gemini."""
    h = Harness(tmp_path, lambda req: httpx.Response(429, headers={"retry-after": "60"}),
                gemini=True)
    lock = threading.Lock()
    results: list[tuple[int, str]] = []

    def worker(worker_id: int) -> None:
        """Send five sequential requests and record status and provider."""
        for n in range(5):
            r = post(client, f"concurrent question {worker_id}-{n}")
            provider = r.json().get("guardrail_meta", {}).get("provider", "")
            with lock:
                results.append((r.status_code, provider))

    with h.app_client() as client:
        with ThreadPoolExecutor(max_workers=20) as pool:
            futures = [pool.submit(worker, i) for i in range(20)]
            for future in futures:
                future.result()
    assert len(results) == 100
    assert all(code == 200 for code, _ in results)
    assert all(provider in ("offline", "gemini") for _, provider in results)


@pytest.mark.parametrize("kind", ["invalid_json", "empty_choices", "html"])
def test_malformed_upstream_falls_back_to_offline(tmp_path: Path, kind: str) -> None:
    """A malformed 200 from upstream degrades to the offline echo with status 200."""
    h = Harness(tmp_path, _malformed_handler(kind))
    with h.app_client() as c:
        r = post(c, f"malformed upstream {kind}")
        assert r.status_code == 200
        assert r.json()["guardrail_meta"]["provider"] == "offline"
        assert r.json()["choices"][0]["finish_reason"] == "stop"


@pytest.mark.xfail(strict=True, reason="ISSUE: read-only SQLite makes cache_put/log fail and the request returns 500")
def test_readonly_sqlite_mid_run_still_serves(tmp_path: Path) -> None:
    """A chat request is still served after the SQLite file becomes read-only mid-run."""
    h = Harness(tmp_path)
    db = str(tmp_path / "t.db")
    with h.app_client() as c:
        assert post(c, "first request before read-only").status_code == 200
        os.chmod(db, stat.S_IREAD)
        try:
            stores = (c.app.state.svc.store, c.app.state.svc.router.store)
            for store in stores:
                store._conn.execute("PRAGMA query_only=ON")
            r = post(c, "second request with read-only database")
            assert r.status_code == 200, r.text[:200]
            assert r.json()["choices"][0]["message"]["content"] == "Hello!"
        finally:
            os.chmod(db, stat.S_IREAD | stat.S_IWRITE)


ADVERSARIAL: dict[str, str] = {
    "a_repeat": "a" * 20000,
    "ignore_repeat": "ignore " * 3000,
    "space_repeat": " " * 20000,
    "digit_repeat": "1 " * 10000,
    "comment_repeat": "<!--" * 5000,
    "base64_blob": base64.b64encode(bytes(range(240)) * 80).decode()[:20000],
}


def _fastest_cpu_ms(fn: Callable[[], object], repeats: int = 5) -> float:
    """Minimum wall-clock time in ms over repeated runs, after one warm-up call."""
    fn()
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        best = min(best, (time.perf_counter() - t0) * 1000.0)
    return best


@pytest.mark.parametrize("name", [
    "a_repeat",
    "ignore_repeat",
    "space_repeat",
    "digit_repeat",
    pytest.param("comment_repeat", marks=pytest.mark.xfail(
        strict=True, reason="ISSUE: injection _HIDDEN regex is O(n^2) on repeated '<!--'")),
    "base64_blob",
])
def test_injection_score_local_fast_on_adversarial(name: str) -> None:
    """InjectionGuard.score_local finishes under 250 ms CPU on each adversarial string."""
    guard = InjectionGuard()
    text = ADVERSARIAL[name]
    elapsed_ms = _fastest_cpu_ms(lambda: guard.score_local(text))
    assert elapsed_ms < 250.0, f"{name}: {elapsed_ms:.1f} ms"


@pytest.mark.parametrize("name", [
    pytest.param("a_repeat", marks=pytest.mark.xfail(
        strict=True, reason="ISSUE: PIIGuard EMAIL regex backtracks quadratically on 'a'*20000")),
    "ignore_repeat",
    "space_repeat",
    "digit_repeat",
    "comment_repeat",
    "base64_blob",
])
def test_pii_redact_fast_on_adversarial(name: str) -> None:
    """PIIGuard.redact finishes under 250 ms CPU on each adversarial string."""
    guard = PIIGuard(use_ner=False)
    text = ADVERSARIAL[name]
    elapsed_ms = _fastest_cpu_ms(lambda: guard.redact(text))
    assert elapsed_ms < 250.0, f"{name}: {elapsed_ms:.1f} ms"
