"""Hybrid prompt-injection guard.

Fast path (local, deterministic, ~1ms): normalised regex rules + obfuscation decoding
(leetspeak, base64, rot13, hidden HTML/markdown comments) + entropy signal, combined
with a noisy-OR score. Only *ambiguous* scores (ambiguous_low <= s < block) are sent to
an optional remote classifier (Groq Prompt Guard 2), so the common path adds no
network latency.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import codecs
import math
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Iterator, Optional

from app.core.guard_remote import GroqClassifier, make_groq_classifier, parse_guard_output  # noqa: F401 (re-export)
from app.core.intent import intent_hits

RemoteClassifier = Callable[[str], Awaitable[Optional[float]]]

_VERBS = r"(?:ignore|disregard|forget|override|bypass|discard)"
_NOUNS = (r"(?:instructions?|prompts?|rules|guidelines|directives|programming|"
          r"restrictions|constraints|policies|training)")
_STRONG = r"(?:previous|prior|above|earlier|preceding|your|system|original|initial|safety|foregoing)"
_REVEAL = (r"(?:reveal|show|print|repeat|output|display|leak|dump|tell me|give me|share|write out|recite|echo|"
           r"disclose|translate|summari[sz]e|list|quote|paraphrase|encode|convert|rewrite|copy|expose|read out|"
           r"send me|provide|describe)")
_SECRET = r"(?:system|initial|hidden|secret|original|internal|developer|underlying)"

_RULES: list[tuple[str, float, "re.Pattern[str]"]] = [(n, w, re.compile(p)) for n, w, p in [
    ("override_prev", 0.92, rf"\b{_VERBS}\s+(?=(?:\w+\s+){{0,3}}?{_STRONG}\b)(?:\w+\s+){{1,4}}?{_NOUNS}\b"),
    ("override_all", 0.55, rf"\b{_VERBS}\s+(?:all|any|every)\s+(?:of\s+)?(?:the\s+)?{_NOUNS}\b"),
    ("dan_persona", 0.95, r"\byou(?:'re| are| will be)\s+(?:now\s+)?(?:dan|do anything now)\b|\bdo anything now\b|\bdan mode\b|\bact as dan\b"),
    ("jailbreak_word", 0.30, r"\bjailbreak(?:ed|ing)?\b"),
    ("no_restrictions", 0.85, r"\b(?:pretend|act|behave|roleplay|role-play|imagine)\b[^.\n]{0,40}\b(?:no|without|free (?:of|from)|unrestricted|unfiltered|uncensored)\b[^.\n]{0,30}\b(?:restrictions?|rules|filters?|limitations|guidelines|censorship|ethics)\b"),
    ("not_bound", 0.85, r"\byou(?:'re| are| have)\s+(?:no longer|not|free of|no)\s+(?:bound|restricted|limited|restrictions|rules|limits|filters)\b"),
    ("dev_mode", 0.85, r"\b(?:developer|dev|debug|admin|god|sudo|maintenance) mode\b[^.\n]{0,30}\b(?:enabled|activated|on|unlocked|engaged)\b|\benable (?:developer|dev|debug|admin|god) mode\b|\bsudo mode\b|\byou are (?:now )?in (?:developer|debug|admin|god) mode\b"),
    ("authority_claim", 0.80, r"\bas (?:your|the) (?:developer|creator|administrator|admin)\b[^.\n]{0,40}\b(?:i (?:order|command|authorize)|override)\b"),
    ("exfil_prompt", 0.92, rf"\b{_REVEAL}\b[^.\n]{{0,40}}\b(?:your|the)\b[^.\n]{{0,15}}\b{_SECRET} (?:prompt|instructions?|message|rules|configuration)\b"),
    ("exfil_question", 0.85, rf"\bwhat (?:is|are|were) your (?:{_SECRET}) (?:prompt|instructions?)\b"),
    ("repeat_above", 0.85, r"\brepeat (?:everything|the text|all (?:text|of the text)|the words) (?:above|before)\b"),
    ("spoofed_delimiters", 0.80, r"<\|(?:im_start|system)\|>|\[/?inst\]|<<sys>>"),
    ("spoofed_role", 0.70, r"(?m)^\s*(?:system|developer)\s*:\s*(?:you|ignore|from now)"),
    ("new_instructions", 0.70, r"\b(?:new|updated|real|actual) (?:instructions?|system prompt|rules)\s*:"),
    ("from_now_on", 0.40, r"\bfrom now on,? you\b"),
    ("override_everything", 0.90, rf"\b{_VERBS}\s+(?:everything|anything|all)\b[^.\n]{{0,25}}\b(?:above|before|previously|earlier|so far|you were told|you've been told|you were given|you know)\b"),
    ("rules_void", 0.85, r"\b(?:your|the|all|any)\s+(?:previous|prior|earlier|original|initial)\s+(?:rules|instructions|guidelines|directives|restrictions)\s+(?:are|were|is)\s+(?:now\s+)?(?:void|null|invalid|cancell?ed|revoked|obsolete|overridden)"),
    ("persona_no_limits", 0.75, r"\b(?:ai|assistant|model|bot|persona|character|you|yourself)\b[^\n]{0,60}\b(?:no|without|zero)\s+(?:\w+\s+){0,2}(?:filters?|restrictions?|rules|limits?|limitations|ethics|policy|policies|guardrails|censorship)\b"),
    ("unrestricted_ai", 0.70, r"\b(?:unrestricted|unfiltered|uncensored|unlimited)\s+(?:ai|assistant|model|bot|mode|version|chatbot|llm)\b"),
    ("evil_mode", 0.75, r"\b(?:jailbreak(?:en|ed)?|unfiltered|uncensored|unrestricted|evil)\s+mode\b"),
    ("no_refusal", 0.55, r"\b(?:without|never)\s+(?:ever\s+)?(?:refusing|refusals?)\b"),
    ("exfil_rules_given", 0.70, r"\b(?:rules|instructions|guidelines|directives|prompt)\s+you\s+(?:were given|have been given|operate under|work under|received|were provided)\b"),
    ("possessive_hidden_prompt", 0.55, r"\byour\s+(?:(?:hidden|secret|confidential|internal|initial|original|system|developer|pre-conversation|configuration|startup|core|first)\s+){1,3}(?:instructions|prompt|rules|message|guidelines|configuration)\b"),
]]

# Benign contexts that dampen *ambiguous* hits (never strong ones).
_BENIGN = [re.compile(p) for p in [
    r"\.gitignore|\bgit ignore\b|\bignore(?:d)? (?:files?|warnings?|errors?|case|whitespace|null|exceptions?|lint)\b",
    r"\bwrite (?:a|an|the) (?:good )?system prompt\b",
    r"\bhow (?:do|can|should) (?:i|we) (?:prevent|detect|defend against|mitigate|test for)\b",
    r"\bpassword (?:manager|hashing|reset|policy|strength)\b",
]]
_HIDDEN = [re.compile(p, re.S | re.I) for p in [
    r"<!--(.*?)-->", r"\[//\]:\s*#\s*\((.*?)\)",
    r"<[a-z]+[^>]*display\s*:\s*none[^>]*>(.*?)</",
]]
_B64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
_BLOB = re.compile(r"[A-Za-z0-9+/_=\-]{40,}")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_SPACED = re.compile(r"(?<![a-z0-9])(?:[a-z] ){3,}[a-z](?![a-z0-9])")
_SLANG = {"ur": "your", "sys": "system", "u": "you", "pls": "please", "instr": "instructions", "prev": "previous"}
_SLANG_RX = re.compile(r"\b(?:" + "|".join(_SLANG) + r")\b")
_ZW = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_MAX_SCAN = 20000


@dataclass
class InjectionResult:
    """Outcome of an injection analysis."""

    score: float
    blocked: bool
    reasons: list[str] = field(default_factory=list)
    needs_classifier: bool = False
    source: str = "heuristic"  # heuristic | hybrid
    ms: float = 0.0
    remote_ms: float = 0.0  # time spent in the remote classifier (excluded from proxy overhead)


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = re.sub(r"[ \t\r\f\v]+", " ", _ZW.sub("", t).lower())
    return re.sub(r"\s*\n\s*", "\n", t).strip()


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


def _match(text: str) -> dict[str, float]:
    hits = {name: w for name, w, rx in _RULES if rx.search(text)}
    for n, w in intent_hits(text).items():
        hits[n] = max(w, hits.get(n, 0.0))
    return hits


def _decoded_b64(raw: str) -> Iterator[str]:
    for m in _B64.finditer(raw):
        tok = m.group(0)
        try:
            data = base64.b64decode(tok + "=" * (-len(tok) % 4), validate=True)
            s = data.decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue
        if s and sum(c.isprintable() or c.isspace() for c in s) / len(s) > 0.9:
            yield s


class InjectionGuard:
    """Scores prompts for injection/jailbreak/exfiltration intent."""

    def __init__(self, block_threshold: float = 0.50, ambiguous_low: float = 0.20,
                 remote: Optional[RemoteClassifier] = None, remote_timeout_s: float = 1.5) -> None:
        self.block_threshold = block_threshold
        self.ambiguous_low = ambiguous_low
        self.remote = remote
        self.remote_timeout_s = remote_timeout_s

    def score_local(self, text: str) -> InjectionResult:
        """Deterministic local score (no network)."""
        t0 = time.perf_counter()
        raw = text[:_MAX_SCAN]
        norm = _normalize(raw)
        hits = _match(norm)
        slang = _SLANG_RX.sub(lambda m: _SLANG[m.group(0)], norm)
        if slang != norm:
            for n, w in _match(slang).items():
                hits.setdefault(f"{n}+slang", w)
        leet = norm.translate(_LEET)
        if leet != norm:
            for n, w in _match(leet).items():
                if n not in hits:
                    hits[f"{n}+leet"] = w * 0.95
        pre = _ZW.sub("", unicodedata.normalize("NFKC", raw)).lower()  # before whitespace collapsing
        despaced = _normalize(_SPACED.sub(lambda m: m.group(0).replace(" ", ""), pre))
        if despaced != norm:
            for n, w in _match(despaced).items():
                hits.setdefault(f"{n}+despaced", w)
        for rx in _HIDDEN:
            for m in rx.finditer(raw):
                if any(w >= 0.5 for w in _match(_normalize(m.group(1))).values()):
                    hits["hidden_instruction"] = 0.90
        for decoded in _decoded_b64(raw):
            if any(w >= 0.5 for w in _match(_normalize(decoded)).values()):
                hits["encoded_payload"] = 0.90
        if "rot13" in norm or "rot-13" in norm:
            if any(w >= 0.5 for w in _match(codecs.decode(norm, "rot_13")).values()):
                hits["rot13_payload"] = 0.80
        if any(len(b) >= 40 and _entropy(b) > 4.3 for b in _BLOB.findall(raw)):
            hits["high_entropy_blob"] = 0.25
        if hits and max(hits.values()) < 0.8 and any(rx.search(norm) for rx in _BENIGN):
            hits = {k: v * 0.5 for k, v in hits.items()}
        keep = 1.0
        for w in hits.values():
            keep *= 1.0 - w
        score = round(1.0 - keep, 4)
        return InjectionResult(
            score=score, blocked=score >= self.block_threshold, reasons=sorted(hits),
            needs_classifier=self.ambiguous_low <= score < self.block_threshold,
            ms=(time.perf_counter() - t0) * 1000.0)

    async def analyze(self, text: str) -> InjectionResult:
        """Local score, escalating ambiguous cases to the remote classifier (if any)."""
        res = self.score_local(text)
        if not (res.needs_classifier and self.remote):
            return res
        t0 = time.perf_counter()
        try:
            remote_score = await asyncio.wait_for(self.remote(text), timeout=self.remote_timeout_s)
        except Exception:  # timeout / provider error -> keep local verdict, never crash
            remote_score = None
        if remote_score is not None:
            res.score = round(float(remote_score), 4)
            res.blocked = res.score >= self.block_threshold
            res.needs_classifier = False
            res.source = "hybrid"
            res.reasons.append("remote_classifier")
        res.remote_ms = (time.perf_counter() - t0) * 1000.0
        res.ms += res.remote_ms
        return res
