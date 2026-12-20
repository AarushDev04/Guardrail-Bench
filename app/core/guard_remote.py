"""Remote prompt-injection classifier (Groq Prompt Guard 2). Never raises; returns None on any failure."""
from __future__ import annotations

from typing import Optional

import httpx

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def parse_guard_output(content: str) -> Optional[float]:
    """Parse a Prompt-Guard style response into an injection probability."""
    s = content.strip().lower()
    try:
        return max(0.0, min(1.0, float(s)))
    except ValueError:
        pass
    if any(k in s for k in ("malicious", "injection", "jailbreak")):
        return 0.95
    if "benign" in s:
        return 0.02
    return None


class GroqClassifier:
    """Async classifier with ONE shared HTTP client (closed on app shutdown)."""

    def __init__(self, api_key: str, model: str = "meta-llama/llama-prompt-guard-2-86m",
                 timeout_s: float = 1.5, client: Optional[httpx.AsyncClient] = None) -> None:
        self.api_key, self.model = api_key, model
        self._owns = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout_s)

    async def __call__(self, text: str) -> Optional[float]:
        try:
            r = await self._client.post(GROQ_URL, headers={"Authorization": f"Bearer {self.api_key}"},
                                        json={"model": self.model, "messages": [{"role": "user", "content": text[:2000]}]})
            if r.status_code != 200:
                return None
            return parse_guard_output(r.json()["choices"][0]["message"]["content"])
        except Exception:
            return None

    async def aclose(self) -> None:
        """Close the client if this object created it."""
        if self._owns:
            await self._client.aclose()


def make_groq_classifier(api_key: str, model: str = "meta-llama/llama-prompt-guard-2-86m",
                         timeout_s: float = 1.5) -> GroqClassifier:
    """Factory kept for backwards compatibility."""
    return GroqClassifier(api_key, model, timeout_s)
