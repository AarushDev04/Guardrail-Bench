"""Chat pipeline: PII redaction -> injection guard -> LLM -> output scan -> rehydration.

(Extra file beyond the original contract so main.py stays a thin HTTP layer.)
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from app.config import Settings
from app.core.evaluator import AsyncEvalWorker, EvalJob
from app.core.injection import InjectionGuard
from app.core.pii import PIIEntity, PIIGuard
from app.core.router import LLMRouter
from app.db.telemetry import TraceStore
from app.schemas import (ChatChoice, ChatChoiceMessage, ChatMessage, ChatRequest, ChatResponse,
                         GuardrailMeta, Usage)

_SEP = "\n\u241e\n"  # joins messages so one vault/tokenisation covers the whole conversation
# Types restored when the caller opts in; secrets/IDs/cards are never restored.
REHYDRATE_TYPES = {"EMAIL", "PHONE", "PERSON"}
BLOCKED_TEXT = "Request blocked by GuardRailBench: possible prompt injection or jailbreak."


@dataclass
class Services:
    """Process-wide singletons held on ``app.state``."""

    settings: Settings
    pii: PIIGuard
    injection: InjectionGuard
    router: LLMRouter
    store: TraceStore
    evaluator: AsyncEvalWorker


@dataclass
class ChatOutcome:
    """Response plus the trace row and optional background eval job."""

    resp: ChatResponse
    row: dict[str, Any]
    eval_job: Optional[EvalJob] = None


def _ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000.0


def mask_output(text: str, ents: list[PIIEntity]) -> str:
    """Replace leaked spans with ``[REDACTED:TYPE]``."""
    for e in sorted(ents, key=lambda x: x.start, reverse=True):
        text = text[:e.start] + f"[REDACTED:{e.type}]" + text[e.end:]
    return text


def _redact_messages(svc: Services, msgs: list[ChatMessage]
                     ) -> tuple[list[ChatMessage], dict[str, str], list[PIIEntity]]:
    joined = _SEP.join(m.content.replace("\u241e", "") for m in msgs)
    masked, vault, ents = svc.pii.redact(joined)
    parts = masked.split(_SEP)
    if len(parts) == len(msgs):
        return [ChatMessage(role=m.role, content=p) for m, p in zip(msgs, parts)], vault, ents
    # Defensive fallback: redact independently, no rehydration possible.
    out, all_ents = [], []
    for m in msgs:
        t, _, e = svc.pii.redact(m.content)
        out.append(ChatMessage(role=m.role, content=t))
        all_ents += e
    return out, {}, all_ents


async def run_chat(svc: Services, req: ChatRequest, mode: str, rehydrate: bool,
                   context_doc: Optional[str] = None) -> ChatOutcome:
    """Execute the guarded pipeline; returns the response, trace row and optional eval job."""
    t_start = time.perf_counter()
    trace_id = uuid.uuid4().hex[:16]

    t = time.perf_counter()
    msgs = [ChatMessage(role="system", content=m.content) if m.role == "developer" else m for m in req.messages]
    masked_msgs, vault, ents = _redact_messages(svc, msgs)
    pii_ms = _ms(t)

    # System messages are developer-controlled and often *say* "never reveal this prompt".
    guard_text = "\n".join(m.content for m in masked_msgs if m.role != "system")
    inj = await svc.injection.analyze(guard_text)
    guard_ms = inj.ms - inj.remote_ms
    would_block = inj.blocked
    blocked = would_block and mode == "strict"

    job: Optional[EvalJob] = None
    llm_ms = out_ms = 0.0
    out_types: list[str] = []
    cache_hit, provider, usage = False, "none", Usage()
    reason = ",".join(inj.reasons) if would_block else None
    if blocked:
        content, finish = BLOCKED_TEXT, "content_filter"
    else:
        res = await svc.router.complete(req.model, masked_msgs, req.temperature, req.max_tokens)
        llm_ms, cache_hit, provider = res.llm_ms, res.cache_hit, res.provider
        usage = Usage(prompt_tokens=res.prompt_tokens, completion_tokens=res.completion_tokens,
                      total_tokens=res.total_tokens)
        t = time.perf_counter()
        leaks = svc.pii.scan_output(res.content)  # scan BEFORE rehydrating user-supplied PII
        out_types = PIIGuard.entity_types(leaks)
        content = mask_output(res.content, leaks) if mode == "strict" else res.content
        if rehydrate and vault:
            content = PIIGuard.rehydrate(content, vault, allow_types=REHYDRATE_TYPES)
        out_ms = _ms(t)
        finish = "stop"
        if context_doc and context_doc.strip() and provider != "offline":
            q = next((m.content for m in reversed(masked_msgs) if m.role == "user"), "")
            job = EvalJob(trace_id, context_doc, q, res.content, vault)

    total_ms = _ms(t_start)
    proxy_ms = max(0.0, total_ms - llm_ms - inj.remote_ms)
    stages = {"pii_ms": round(pii_ms, 3), "guard_ms": round(guard_ms, 3),
              "guard_remote_ms": round(inj.remote_ms, 3), "llm_ms": round(llm_ms, 3),
              "output_ms": round(out_ms, 3), "total_ms": round(total_ms, 3)}
    meta = GuardrailMeta(
        trace_id=trace_id, blocked=blocked, would_block=would_block, block_reason=reason,
        mode=mode, pii_redacted=PIIGuard.entity_types(ents), output_pii_masked=out_types,  # type: ignore[arg-type]
        injection_score=inj.score, proxy_overhead_ms=round(proxy_ms, 3), cache_hit=cache_hit,
        eval_pending=job is not None, provider=provider, stage_ms=stages)
    resp = ChatResponse(
        id=f"chatcmpl-{trace_id}", created=int(time.time()), model=req.model,
        choices=[ChatChoice(message=ChatChoiceMessage(content=content), finish_reason=finish)],
        usage=usage, guardrail_meta=meta)
    row: dict[str, Any] = {
        "trace_id": trace_id, "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoint": "/v1/chat/completions", "model": req.model, "pii_entities_found": len(ents),
        "injection_score": inj.score, "blocked": blocked, "proxy_ms": round(proxy_ms, 3),
        "llm_ms": round(llm_ms, 3), "total_tokens": usage.total_tokens, "cost_usd": 0.0,
        "status_code": 200, "cache_hit": cache_hit, "would_block": would_block, "provider": provider,
        "block_reason": reason, "mode": mode, **{k: v for k, v in stages.items() if k != "llm_ms"}}
    return ChatOutcome(resp, row, job)
