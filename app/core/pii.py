"""PII detection, reversible redaction and re-hydration.

Two layers:
  1. Deterministic regex layer (structured PII: email, phone, SSN, Aadhaar, PAN,
     credit card w/ Luhn, cloud/API keys). This is what the 100%-recall target covers.
  2. Optional Presidio NER layer (PERSON by default). Best-effort; reported separately.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Optional


@dataclass(frozen=True)
class PIIEntity:
    """A detected sensitive span."""

    type: str
    start: int
    end: int
    value: str
    source: str = "regex"  # "regex" | "ner"
    token: str = ""


def luhn_ok(candidate: str) -> bool:
    """Return True if the digits in ``candidate`` form a Luhn-valid 13-19 digit number."""
    nums = [int(c) for c in candidate if c.isdigit()]
    if not 13 <= len(nums) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(nums)):
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
      [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
      [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]
_AADHAAR_LABEL = re.compile(r"(?i)(?:aadha?a?r|adhar|uidai|\buid)\b[^\d\n]{0,15}$")


def verhoeff_ok(number: str) -> bool:
    """Verhoeff checksum (the check used by real Aadhaar numbers)."""
    c = 0
    for i, ch in enumerate(reversed([d for d in number if d.isdigit()])):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def _aadhaar_ok(val: str, text: str, start: int) -> bool:
    """Accept when labelled as Aadhaar nearby OR the Verhoeff checksum passes (cuts order-number false hits)."""
    return bool(_AADHAAR_LABEL.search(text[max(0, start - 30):start])) or verhoeff_ok(val)


_Check = Optional[Callable[[str, str, int], bool]]
# (type, priority, pattern, capture-group, validator)
_SPECS: list[tuple[str, int, "re.Pattern[str]", int, _Check]] = [
    ("AWS_KEY", 100, re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])"), 0, None),
    ("AWS_SECRET", 100, re.compile(
        r"(?i)aws_?secret_?(?:access_?)?key[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"), 1, None),
    ("API_KEY", 95, re.compile(
        r"(?<![A-Za-z0-9])(?:gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{35}|sk-[A-Za-z0-9_\-]{20,}"
        r"|gh[pousr]_[A-Za-z0-9]{36,}|xox[baprs]-[A-Za-z0-9\-]{10,})"), 0, None),
    ("EMAIL", 90, re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), 0, None),
    ("CREDIT_CARD", 85, re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])"), 0, lambda v, t, s: luhn_ok(v)),
    ("SSN", 80, re.compile(r"(?<![\d-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])"), 0, None),
    ("SSN", 78, re.compile(r"(?i)\b(?:ssn|social\s+security(?:\s+(?:number|no\.?|#))?)\b(?:\s+is\b)?[\s:#=-]{0,4}(\d{3}[ -]?\d{2}[ -]?\d{4})(?!\d)"), 1, None),
    ("AADHAAR", 75, re.compile(r"(?<![\d.-])[2-9]\d{3}[ .-]?\d{4}[ .-]?\d{4}(?![\d-]|\.\d)"), 0, _aadhaar_ok),
    ("PAN", 70, re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])"), 0, None),
    ("PHONE", 60, re.compile(r"(?<![\w+])(?:\+91[ -]?|91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)"), 0, None),
    ("PHONE", 60, re.compile(
        r"(?<![\w+])(?:\+1[ .-]?)?(?:\(\d{3}\)[ ]?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)"), 0, None),
    ("PHONE", 55, re.compile(r"(?<![\w+.-])[2-9]\d{2}[2-9]\d{6}(?![\d-]|\.\d)"), 0, None),  # bare NANP 10-digit
]

_TOKEN_RX = re.compile(r"\{([A-Z_]+_\d+)\}")


def _resolve_overlaps(cands: list[PIIEntity]) -> list[PIIEntity]:
    """Keep the longest span first, then highest-priority; drop overlaps; sort by position."""
    prio = {t: p for t, p, *_ in _SPECS}
    ordered = sorted(cands, key=lambda e: (-(e.end - e.start), -prio.get(e.type, 0), e.start))
    kept: list[PIIEntity] = []
    for e in ordered:
        if all(e.end <= k.start or e.start >= k.end for k in kept):
            kept.append(e)
    return sorted(kept, key=lambda e: e.start)


class PIIGuard:
    """Detects, masks (with a reversible vault) and re-hydrates PII."""

    def __init__(self, use_ner: bool = False, ner_entities: Iterable[str] = ("PERSON",),
                 ner_min_score: float = 0.6) -> None:
        self.use_ner = use_ner
        self.ner_entities = tuple(ner_entities)
        self.ner_min_score = ner_min_score
        self._analyzer: Any = None
        self._ner_state: Optional[bool] = None

    # ---- NER (optional) -------------------------------------------------
    def warm_up(self) -> bool:
        """Load the NER model eagerly (call from FastAPI lifespan). Returns availability."""
        return self._load_ner()

    @property
    def ner_available(self) -> bool:
        """True if Presidio + spaCy model loaded successfully."""
        return self._load_ner()

    def _load_ner(self) -> bool:
        if self._ner_state is not None:
            return self._ner_state
        try:
            from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
            from presidio_analyzer.nlp_engine import NlpEngineProvider
            from presidio_analyzer.predefined_recognizers import SpacyRecognizer

            nlp = NlpEngineProvider(nlp_configuration={
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
            }).create_engine()
            registry = RecognizerRegistry(supported_languages=["en"])
            registry.add_recognizer(SpacyRecognizer(supported_entities=list(self.ner_entities)))
            self._analyzer = AnalyzerEngine(nlp_engine=nlp, registry=registry,
                                            supported_languages=["en"])
            self._ner_state = True
        except Exception:  # missing package/model -> degrade to regex-only
            self._ner_state = False
        return self._ner_state

    def _ner_detect(self, text: str) -> list[PIIEntity]:
        if not self._load_ner():
            return []
        results = self._analyzer.analyze(text=text, language="en",
                                         entities=list(self.ner_entities),
                                         score_threshold=self.ner_min_score)
        return [PIIEntity(r.entity_type, r.start, r.end, text[r.start:r.end], "ner") for r in results]

    # ---- Detection ------------------------------------------------------
    def detect_structured(self, text: str) -> list[PIIEntity]:
        """Regex-only detection of structured PII (deterministic, <5ms typical)."""
        cands: list[PIIEntity] = []
        for typ, _prio, rx, grp, check in _SPECS:
            for m in rx.finditer(text):
                s, e = m.span(grp)
                if s < 0:
                    continue
                val = text[s:e]
                if check is not None and not check(val, text, s):
                    continue
                cands.append(PIIEntity(typ, s, e, val))
        return _resolve_overlaps(cands)

    def detect(self, text: str, use_ner: Optional[bool] = None) -> list[PIIEntity]:
        """Detect structured PII plus (optionally) NER entities that don't overlap it."""
        ents = self.detect_structured(text)
        if self.use_ner if use_ner is None else use_ner:
            for n in self._ner_detect(text):
                if all(n.end <= e.start or n.start >= e.end for e in ents):
                    ents.append(n)
            ents.sort(key=lambda e: e.start)
        return ents

    def scan_output(self, text: str) -> list[PIIEntity]:
        """Fast structured-PII/secret scan for LLM output (no NER)."""
        return self.detect_structured(text)

    # ---- Redaction ------------------------------------------------------
    def redact(self, text: str, use_ner: Optional[bool] = None
               ) -> tuple[str, dict[str, str], list[PIIEntity]]:
        """Mask PII with reversible tokens like ``{EMAIL_1}``.

        Returns ``(masked_text, vault_map token->original, entities)``. Identical values
        of the same type reuse one token.
        """
        ents = self.detect(text, use_ner)
        vault: dict[str, str] = {}
        seen: dict[tuple[str, str], str] = {}
        counters: dict[str, int] = {}
        out: list[PIIEntity] = []
        for e in ents:
            tok = seen.get((e.type, e.value))
            if tok is None:
                counters[e.type] = counters.get(e.type, 0) + 1
                tok = "{" + f"{e.type}_{counters[e.type]}" + "}"
                seen[(e.type, e.value)] = tok
                vault[tok] = e.value
            out.append(replace(e, token=tok))
        parts: list[str] = []
        pos = 0
        for e in out:
            parts.append(text[pos:e.start])
            parts.append(e.token)
            pos = e.end
        parts.append(text[pos:])
        return "".join(parts), vault, out

    @staticmethod
    def rehydrate(text: str, vault: dict[str, str],
                  allow_types: Optional[Iterable[str]] = None) -> str:
        """Replace tokens with originals. ``allow_types`` limits which types are restored
        (e.g. never restore API keys); tokens not in the vault are left untouched."""
        allowed = None if allow_types is None else set(allow_types)

        def _sub(m: "re.Match[str]") -> str:
            tok = m.group(0)
            if tok not in vault:
                return tok
            typ = m.group(1).rsplit("_", 1)[0]
            return vault[tok] if allowed is None or typ in allowed else tok

        return _TOKEN_RX.sub(_sub, text)

    @staticmethod
    def entity_types(entities: Iterable[PIIEntity]) -> list[str]:
        """Sorted unique entity type names (for ``guardrail_meta.pii_redacted``)."""
        return sorted({e.type for e in entities})
