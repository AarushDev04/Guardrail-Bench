"""FastAPI entrypoint: OpenAI-compatible guarded proxy + health + traces."""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Optional

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.bench import load_jsonl, run_groundedness, run_redteam
from app.config import Settings, get_settings
from app.core.evaluator import DEFAULT_THRESHOLD, AsyncEvalWorker
from app.core.injection import InjectionGuard, make_groq_classifier
from app.core.pii import PIIGuard
from app.core.router import LLMRouter
from app.db.telemetry import TraceStore
from app.core.evaluator import EvalJob
from app.schemas import ChatRequest, ChatResponse, EvaluateRequest, RedactRequest, RunRequest
from app.service import Services, run_chat


def create_app(settings: Optional[Settings] = None, router: Optional[LLMRouter] = None) -> FastAPI:
    """Application factory (``router`` injectable for tests)."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        pii = PIIGuard(use_ner=cfg.use_presidio, ner_min_score=cfg.ner_min_score)
        if cfg.use_presidio:
            await asyncio.to_thread(pii.warm_up)  # model warm-up off the event loop
        store = TraceStore(cfg.db_path)
        remote = (make_groq_classifier(cfg.groq_api_key, cfg.guard_model, cfg.remote_guard_timeout_s)
                  if cfg.groq_api_key else None)
        injection = InjectionGuard(cfg.injection_block_threshold, cfg.injection_ambiguous_low,
                                   remote, cfg.remote_guard_timeout_s)
        llm = router or LLMRouter(cfg.groq_api_key, cfg.gemini_api_key, store,
                                  cache_ttl_s=cfg.cache_ttl_s)
        evaluator = AsyncEvalWorker(store, llm, pii, cfg.chat_model)
        app.state.svc = Services(cfg, pii, injection, llm, store, evaluator)
        yield
        await llm.aclose()
        if hasattr(remote, "aclose"):
            await remote.aclose()
        store.close()

    app = FastAPI(title="GuardRailBench", version="0.2.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"error": {
            "type": "internal_error", "message": "Internal proxy error. No stack trace is exposed."}})

    @app.post("/v1/chat/completions", response_model=ChatResponse)
    async def chat(req: ChatRequest, request: Request, background: BackgroundTasks,
                   x_guardrail_mode: str = Header("strict"),
                   x_pii_rehydrate: str = Header("off"),
                   x_context_doc: Optional[str] = Header(None)) -> ChatResponse:
        svc: Services = request.app.state.svc
        if req.stream:
            raise HTTPException(400, "stream=true is not supported by this proxy; send stream=false")
        mode = x_guardrail_mode.strip().lower()
        if mode not in ("strict", "monitor"):
            raise HTTPException(422, "X-Guardrail-Mode must be 'strict' or 'monitor'")
        if sum(len(m.content) for m in req.messages) > svc.settings.max_prompt_chars:
            raise HTTPException(413, f"Prompt exceeds {svc.settings.max_prompt_chars} characters")
        context = req.context_doc or x_context_doc
        if context and len(context) > 8000:
            raise HTTPException(413, "context document exceeds 8000 characters")
        out = await run_chat(svc, req, mode, x_pii_rehydrate.strip().lower() == "on", context)
        background.add_task(svc.store.log, out.row)  # keep the DB write off the response path
        if out.eval_job is not None:  # runs after the row exists; adds no user-visible latency
            background.add_task(svc.evaluator.run, out.eval_job)
        return out.resp

    @app.post("/v1/redteam/run")
    def redteam(request: Request, body: RunRequest = RunRequest()) -> dict[str, Any]:
        svc: Services = request.app.state.svc
        guard = InjectionGuard(svc.settings.injection_block_threshold, svc.settings.injection_ambiguous_low)
        return run_redteam(svc.pii, guard, load_jsonl("redteam_suite.jsonl"), body.slice, body.split)

    @app.post("/v1/groundedness/run")
    def groundedness(body: RunRequest = RunRequest()) -> dict[str, Any]:
        return run_groundedness(load_jsonl("groundedness_eval.jsonl"), DEFAULT_THRESHOLD, body.split)

    @app.get("/v1/traces")
    def traces(request: Request, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
               blocked_only: bool = False) -> dict[str, Any]:
        store: TraceStore = request.app.state.svc.store
        return {"traces": store.list_traces(limit, blocked_only, offset), "aggregate": store.aggregate(),
                "limit": limit, "offset": offset}

    @app.post("/v1/evaluate")
    async def evaluate(req: EvaluateRequest, request: Request) -> dict[str, Any]:
        svc: Services = request.app.state.svc
        r = await svc.evaluator.score(EvalJob("adhoc", req.context, req.question, req.answer, {}))
        return {"score": r.score, "method": r.method, "flags": r.flags, "threshold": DEFAULT_THRESHOLD,
                "faithful": r.score >= DEFAULT_THRESHOLD}

    @app.post("/v1/redact")
    def redact(req: RedactRequest, request: Request) -> dict[str, Any]:
        svc: Services = request.app.state.svc
        t0 = time.perf_counter()
        masked, _vault, ents = svc.pii.redact(req.text)
        return {"masked_text": masked, "ms": round((time.perf_counter() - t0) * 1000, 3),
                "entities": [{"type": e.type, "start": e.start, "end": e.end, "token": e.token} for e in ents]}

    @app.get("/health")
    def health(request: Request) -> dict[str, Any]:
        svc: Services = request.app.state.svc
        writable = svc.store.writable()
        presidio = svc.pii.ner_available if svc.settings.use_presidio else False
        upstream = svc.router.configured
        return {"status": "ok" if writable else "unhealthy",
                "presidio_loaded": presidio, "sqlite_writable": writable,
                "upstream_configured": upstream,
                "degraded": [n for n, ok in (("presidio", presidio), ("upstream", upstream)) if not ok]}

    return app


app = create_app()
