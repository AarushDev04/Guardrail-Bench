"""OpenAI-compatible request/response models plus GuardRailBench telemetry metadata."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class ChatMessage(BaseModel):
    """One chat message."""

    role: Literal["system", "developer", "user", "assistant"]
    content: str = Field(..., max_length=20000)


class ChatRequest(BaseModel):
    """POST /v1/chat/completions body."""

    model: str = Field("openai/gpt-oss-20b", min_length=1, max_length=100)
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=50)
    temperature: float = Field(0.2, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(None, ge=1, le=2048)
    stream: bool = False
    context_doc: Optional[str] = Field(None, max_length=8000)  # grounding text for the async faithfulness eval

    @model_validator(mode="after")
    def _needs_real_input(self) -> "ChatRequest":
        if not any(m.role == "user" and m.content.strip() for m in self.messages):
            raise ValueError("at least one non-empty user message is required")
        return self


class GuardrailMeta(BaseModel):
    """Per-request guardrail decisions and timings."""

    trace_id: str
    blocked: bool
    would_block: bool = False
    block_reason: Optional[str] = None
    mode: Literal["strict", "monitor"] = "strict"
    pii_redacted: list[str] = Field(default_factory=list)
    output_pii_masked: list[str] = Field(default_factory=list)
    injection_score: float = 0.0
    proxy_overhead_ms: float = 0.0
    cache_hit: bool = False
    eval_pending: bool = False
    provider: str = "none"
    stage_ms: dict[str, float] = Field(default_factory=dict)


class ChatChoiceMessage(BaseModel):
    """Assistant message in a choice."""

    role: Literal["assistant"] = "assistant"
    content: str


class ChatChoice(BaseModel):
    """A single completion choice."""

    index: int = 0
    message: ChatChoiceMessage
    finish_reason: str = "stop"


class Usage(BaseModel):
    """Token accounting."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatResponse(BaseModel):
    """Standard OpenAI chat completion JSON + ``guardrail_meta``."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatChoice]
    usage: Usage
    guardrail_meta: GuardrailMeta


class RunRequest(BaseModel):
    """Body for /v1/redteam/run and /v1/groundedness/run."""

    slice: Literal["all", "injection", "pii", "benign"] = "all"
    split: Literal["dev", "test", "all"] = "test"


class EvaluateRequest(BaseModel):
    """Body for POST /v1/evaluate (synchronous faithfulness check)."""

    context: str = Field(..., min_length=1, max_length=8000)
    answer: str = Field(..., min_length=1, max_length=4000)
    question: str = Field("", max_length=1000)


class RedactRequest(BaseModel):
    """Body for POST /v1/redact (preview of what the model would see)."""

    text: str = Field(..., min_length=1, max_length=20000)
