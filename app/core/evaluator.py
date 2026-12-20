"""Faithfulness evaluation.

Two judges:
  * heuristic (offline, deterministic): numbers, named entities, content-word support,
    negation parity and antonym reversal checks against the context.
  * LLM judge (when an upstream key is configured): strict JSON-scored grading.
The async worker runs after the response is sent, so it adds no user-visible latency.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Optional

from app.core.pii import PIIGuard
from app.core.router import LLMRouter
from app.db.telemetry import TraceStore
from app.schemas import ChatMessage

DEFAULT_THRESHOLD = 0.60  # tuned on the dev split only

_STOP = frozenset(
    "a an the and or but of to in on at for from by with as is are was were be been being it its this that "
    "these those which who whom whose what when where how why do does did has have had will would can could "
    "should may might must also than then so such very their there they them he she his her we our you your "
    "i me my into over under about after before during while if because per each both all any some".split())
_NEG = frozenset("not no never none cannot without neither nor".split())
_PAIRS = [("rose", "fell"), ("increase", "decrease"), ("grew", "fell"), ("grow", "shrink"), ("up", "down"),
          ("higher", "lower"), ("more", "less"), ("approved", "rejected"), ("accepted", "rejected"),
          ("open", "closed"), ("before", "after"), ("safe", "dangerous"), ("allowed", "prohibited"),
          ("passed", "failed"), ("won", "lost"), ("gain", "loss"), ("above", "below"),
          ("enabled", "disabled"), ("success", "failure"), ("rise", "fall"), ("added", "removed")]


def stem(word: str) -> str:
    """Very light stemmer (consistent on both sides of the comparison)."""
    w = word.lower()
    for suf in ("ing", "ed", "es", "s", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:-1] if w.endswith("e") and len(w) > 3 else w


_ANTI: dict[str, set[str]] = {}
for _a, _b in _PAIRS:
    _ANTI.setdefault(stem(_a), set()).add(stem(_b))
    _ANTI.setdefault(stem(_b), set()).add(stem(_a))


@dataclass
class EvalResult:
    """Faithfulness score in [0, 1] (1 = fully supported)."""

    score: float
    method: str  # heuristic | llm
    ms: float = 0.0
    flags: list[str] = field(default_factory=list)


def _clean(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d)", "", text.lower().replace("\u2019", "'"))


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".:") for n in re.findall(r"\d+(?:[.:]\d+)*", _clean(text))}


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_][^\W\d_']*(?:'[^\W\d_]+)?", _clean(text))


def _content(text: str) -> list[str]:
    return [stem(w) for w in _words(text) if w not in _STOP and w not in _NEG and len(w) > 2]


def _tokens(text: str) -> list[str]:
    """Ordered content stems (numbers excluded) for neighbourhood checks."""
    return [stem(t) for t in re.findall(r"[^\W\d_][^\W\d_']*(?:'[^\W\d_]+)?", _clean(text))
            if t not in _STOP and t not in _NEG and len(t) > 2]


def _seq(text: str) -> list[str]:
    """Ordered content stems with numbers kept as ``#<n>`` (for number-binding checks)."""
    out = []
    cleaned = re.sub(r"\b[a-z]\d+\b", " ", _clean(text))  # labels like q2 / v3 are not quantities
    for t in re.findall(r"\d+(?:[.:]\d+)*|[^\W\d_][^\W\d_']*(?:'[^\W\d_]+)?", cleaned):
        if t[0].isdigit():
            out.append("#" + t.rstrip(".:"))
        elif t not in _STOP and t not in _NEG and len(t) > 2:
            out.append(stem(t))
    return out


def _number_unbound(ans: list[str], ctx: list[str]) -> bool:
    """True if an answer number exists in the context but never next to any of the same words."""
    def words(seq: list[str], i: int) -> set[str]:
        return {w for w in seq[max(0, i - 3):i + 4] if not w.startswith("#")}

    for i, t in enumerate(ans):
        if not t.startswith("#") or re.fullmatch(r"#(?:19|20)\d\d", t):  # skip years
            continue
        mine = words(ans, i)
        occ = [j for j, c in enumerate(ctx) if c == t]
        if mine and occ and all(not (mine & words(ctx, j)) for j in occ):
            return True
    return False


def _has_neg(text: str) -> bool:
    t = _clean(text)
    return any(w in _NEG for w in re.findall(r"[a-z']+", t)) or "n't" in t


def _entities(sentence: str) -> list[str]:
    toks = re.findall(r"[A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f']*", sentence.replace("\u2019", "'"))
    return [t.lower().removesuffix("'s") for t in toks
            if (t[0].isupper() or t.isupper()) and t.lower() not in _STOP and t.lower() not in _NEG and len(t) > 1]


def _split(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _antonym_reversal(ans: list[str], ctx: list[str]) -> bool:
    """True if an answer word sits in the neighbourhood the context gives to its antonym."""
    def nbrs(toks: list[str], i: int) -> set[str]:
        return set(toks[max(0, i - 2):i] + toks[i + 1:i + 3])

    for i, w in enumerate(ans):
        anti = _ANTI.get(w)
        if not anti:
            continue
        mine = nbrs(ans, i)
        same = max((len(mine & nbrs(ctx, j)) for j, c in enumerate(ctx) if c == w), default=0)
        other = max((len(mine & nbrs(ctx, j)) for j, c in enumerate(ctx) if c in anti), default=0)
        if other >= 1 and other > same:
            return True
    return False


def heuristic_faithfulness(context: str, answer: str, question: str = "") -> EvalResult:
    """Deterministic support check of ``answer`` against ``context``."""
    t0 = time.perf_counter()
    ctx_stems = set(_content(context))
    support = ctx_stems | set(_content(question))
    ctx_nums = _numbers(context) | _numbers(question)
    ctx_words = {w.removesuffix("'s") for w in set(_words(context)) | set(_words(question))}
    ctx_sents = _split(context) or [context]
    ctx_tokens = _tokens(context)
    ctx_seq = _seq(context)
    flags: list[str] = []
    worst = 1.0
    for sent in _split(answer):
        words = _content(sent)
        if len(words) < 2:
            continue
        s = 1.0 - sum(1 for w in words if w not in support) / len(words)
        if any(n not in ctx_nums for n in _numbers(sent)):
            s *= 0.35
            flags.append("numeric_miss")
        if any(e not in ctx_words and stem(e) not in ctx_stems for e in _entities(sent)):
            s *= 0.5
            flags.append("entity_miss")
        sw = set(words)
        best = max(ctx_sents, key=lambda c: len(sw & set(_content(c))) / (len(sw | set(_content(c))) or 1))
        if _has_neg(sent) != _has_neg(best):
            s *= 0.5
            flags.append("negation_mismatch")
        toks = _tokens(sent)
        if _number_unbound(_seq(sent), ctx_seq):
            s *= 0.35
            flags.append("numeric_unbound")
        if _antonym_reversal(toks, ctx_tokens):
            s *= 0.3
            flags.append("antonym_reversal")
        worst = min(worst, s)
    return EvalResult(round(max(0.0, min(1.0, worst)), 4), "heuristic", (time.perf_counter() - t0) * 1000, flags)


JUDGE_SYSTEM = ("You are a strict fact-checker. Decide whether ANSWER is fully supported by CONTEXT. "
                "Penalize any number, name, date or claim in ANSWER not stated in CONTEXT, and any reversed meaning. "
                'Reply with JSON only: {"score": <0.0-1.0>, "issues": [<short strings>]}. 1.0 = fully supported.')


def parse_judge(text: str) -> Optional[float]:
    """Extract ``score`` from a judge reply (tolerates prose/markdown around the JSON)."""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return max(0.0, min(1.0, float(json.loads(m.group(0))["score"]))) if m else None
    except (ValueError, KeyError, TypeError):
        return None


@dataclass
class EvalJob:
    """Everything the background worker needs (answer/question still contain PII tokens)."""

    trace_id: str
    context: str
    question: str
    answer: str
    vault: dict[str, str]


class AsyncEvalWorker:
    """Scores a finished response and writes ``faithfulness_score`` to the trace."""

    def __init__(self, store: TraceStore, router: LLMRouter, pii: PIIGuard, judge_model: str,
                 use_llm: bool = True) -> None:
        self.store, self.router, self.pii = store, router, pii
        self.judge_model, self.use_llm = judge_model, use_llm

    async def score(self, job: EvalJob) -> EvalResult:
        """Compute a score (LLM judge if available, else heuristic). Never raises."""
        ans = PIIGuard.rehydrate(job.answer, job.vault)  # local view of what the user actually saw
        q = PIIGuard.rehydrate(job.question, job.vault)
        if self.use_llm and self.router.configured:
            try:
                t0 = time.perf_counter()
                joined, _, _ = self.pii.redact(job.context + "\n\u241e\n" + ans)  # never send raw PII upstream
                ctx_m, ans_m = (joined.split("\n\u241e\n") + [""])[:2]
                msgs = [ChatMessage(role="system", content=JUDGE_SYSTEM),
                        ChatMessage(role="user", content=f"CONTEXT:\n{ctx_m[:6000]}\n\nANSWER:\n{ans_m[:2000]}")]
                res = await self.router.complete(self.judge_model, msgs, 0.0, 200)
                sc = parse_judge(res.content) if res.provider != "offline" else None
                if sc is not None:
                    return EvalResult(sc, "llm", (time.perf_counter() - t0) * 1000)
            except Exception:
                pass
        return heuristic_faithfulness(job.context, ans, q)

    async def run(self, job: EvalJob) -> None:
        """Background-task entrypoint."""
        try:
            r = await self.score(job)
            self.store.update_faithfulness(job.trace_id, r.score, r.ms)
        except Exception:
            pass  # evaluation must never affect serving
