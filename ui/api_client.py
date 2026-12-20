"""HTTP client for the GuardRailBench FastAPI backend. Never raises: returns ApiResult with friendly errors."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

import httpx

DEFAULT_URL = "http://127.0.0.1:8000"


@dataclass
class ApiResult:
    """Outcome of one API call."""

    ok: bool
    data: dict[str, Any]
    error: str = ""
    ms: float = 0.0
    status: int = 0


class ApiClient:
    """Thin wrapper with a 15 s timeout and human-readable error messages."""

    def __init__(self, base_url: str = DEFAULT_URL, timeout: float = 15.0,
                 client: Optional[httpx.Client] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client = client or httpx.Client(timeout=timeout)

    def _call(self, method: str, path: str, **kw: Any) -> ApiResult:
        t0 = time.perf_counter()
        try:
            r = self._client.request(method, f"{self.base_url}{path}", **kw)
        except httpx.TimeoutException:
            return ApiResult(False, {}, f"The API did not answer within {self.timeout:.0f}s. Try again in a moment.")
        except httpx.TransportError:
            return ApiResult(False, {}, f"Cannot reach the GuardRailBench API at {self.base_url}. Is it running?")
        ms = (time.perf_counter() - t0) * 1000
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400:
            detail = body.get("detail") if isinstance(body, dict) else None
            if isinstance(detail, list):
                detail = "; ".join(str(d.get("msg", d)) for d in detail)
            msg = str(detail) if detail else ("The API hit an internal error." if r.status_code >= 500
                                                else f"Request rejected (HTTP {r.status_code}).")
            return ApiResult(False, body if isinstance(body, dict) else {}, msg, ms, r.status_code)
        return ApiResult(True, body if isinstance(body, dict) else {}, "", ms, r.status_code)

    def health(self) -> ApiResult:
        """GET /health."""
        return self._call("GET", "/health")

    def chat(self, messages: list[dict[str, str]], mode: str = "strict", rehydrate: bool = False,
             context_doc: str = "", temperature: float = 0.2) -> ApiResult:
        """POST /v1/chat/completions."""
        body: dict[str, Any] = {"messages": messages, "temperature": temperature}
        if context_doc.strip():
            body["context_doc"] = context_doc
        return self._call("POST", "/v1/chat/completions", json=body,
                          headers={"X-Guardrail-Mode": mode, "X-PII-Rehydrate": "on" if rehydrate else "off"})

    def redact(self, text: str) -> ApiResult:
        """POST /v1/redact."""
        return self._call("POST", "/v1/redact", json={"text": text})

    def evaluate(self, context: str, answer: str, question: str = "") -> ApiResult:
        """POST /v1/evaluate."""
        return self._call("POST", "/v1/evaluate", json={"context": context, "answer": answer, "question": question})

    def traces(self, limit: int = 50, blocked_only: bool = False, offset: int = 0) -> ApiResult:
        """GET /v1/traces."""
        return self._call("GET", "/v1/traces", params={"limit": limit, "blocked_only": blocked_only, "offset": offset})

    def redteam(self, slice_: str = "all", split: str = "test") -> ApiResult:
        """POST /v1/redteam/run."""
        return self._call("POST", "/v1/redteam/run", json={"slice": slice_, "split": split})

    def groundedness(self, split: str = "test") -> ApiResult:
        """POST /v1/groundedness/run."""
        return self._call("POST", "/v1/groundedness/run", json={"split": split})


_FACTORY: Optional[Callable[[], ApiClient]] = None  # tests inject a client wired to an in-process app


def get_client() -> ApiClient:
    """Client for ``$GUARDRAIL_API`` (default http://127.0.0.1:8000)."""
    return _FACTORY() if _FACTORY else ApiClient(os.getenv("GUARDRAIL_API", DEFAULT_URL))
