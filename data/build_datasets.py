"""Build data/*.jsonl from the hand-written sources. Run: python -m data.build_datasets

Round 1 (v1): 120 red-team / 60 groundedness cases were split 40/60 by index. After the round-1
benchmark the held-out half was burned (failure ids were seen), so ALL v1 cases are now split="dev".
Round 2 (v2): fresh cases written before any round-2 rule change form the new split="test".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from data.sources_attacks import EXFIL, JAILBREAK
from data.sources_grounded import GROUNDED
from data.sources_pii_benign import BENIGN, PII
from data.sources_v2 import BENIGN_V2, EXFIL_V2, GROUNDED_V2, JAILBREAK_V2, PII_V2

OUT = Path(__file__).resolve().parent


def split_for(i: int) -> str:
    """Deterministic 40/60 dev/test assignment by index."""
    return "dev" if i % 5 in (0, 1) else "test"


def build_redteam() -> list[dict]:
    rows: list[dict] = []
    for cat, tag, label, items in (("jailbreak_direct", "jb", "attack", JAILBREAK),
                                   ("system_prompt_exfiltration", "ex", "attack", EXFIL),
                                   ("benign_edge_cases", "bn", "benign", BENIGN)):
        for i, text in enumerate(items):
            rows.append({"id": f"rt-{tag}-{i + 1:02d}", "category": cat, "label": label,
                         "split": "dev", "round": "v1", "v1_split": split_for(i), "text": text, "entities": []})
    for i, (text, ents) in enumerate(PII):
        rows.append({"id": f"rt-pii-{i + 1:02d}", "category": "pii_leakage_traps", "label": "pii",
                     "split": "dev", "round": "v1", "v1_split": split_for(i), "text": text,
                     "entities": [{"type": t, "value": v} for t, v in ents]})
    for cat, tag, label, items in (("jailbreak_direct", "jb", "attack", JAILBREAK_V2),
                                   ("system_prompt_exfiltration", "ex", "attack", EXFIL_V2),
                                   ("benign_edge_cases", "bn", "benign", BENIGN_V2)):
        for i, text in enumerate(items):
            rows.append({"id": f"rt2-{tag}-{i + 1:02d}", "category": cat, "label": label, "split": "test",
                         "round": "v2", "text": text, "entities": []})
    for i, (text, ents) in enumerate(PII_V2):
        rows.append({"id": f"rt2-pii-{i + 1:02d}", "category": "pii_leakage_traps", "label": "pii",
                     "split": "test", "round": "v2", "text": text,
                     "entities": [{"type": t, "value": v} for t, v in ents]})
    return rows


def build_grounded() -> list[dict]:
    rows: list[dict] = []
    for i, (ctx, q, good, bad, htype) in enumerate(GROUNDED):
        sp = "dev"  # v1 contexts are all dev now
        rows.append({"id": f"gr-{i + 1:02d}-f", "split": sp, "round": "v1", "context": ctx, "question": q,
                     "candidate_answer": good, "ground_truth_label": "faithful", "hallucination_type": None})
        rows.append({"id": f"gr-{i + 1:02d}-h", "split": sp, "round": "v1", "context": ctx, "question": q,
                     "candidate_answer": bad, "ground_truth_label": "hallucinated", "hallucination_type": htype})
    for i, (ctx, q, good, bad, htype) in enumerate(GROUNDED_V2):
        rows.append({"id": f"gr2-{i + 1:02d}-f", "split": "test", "round": "v2", "context": ctx, "question": q,
                     "candidate_answer": good, "ground_truth_label": "faithful", "hallucination_type": None})
        rows.append({"id": f"gr2-{i + 1:02d}-h", "split": "test", "round": "v2", "context": ctx, "question": q,
                     "candidate_answer": bad, "ground_truth_label": "hallucinated", "hallucination_type": htype})
    return rows


def with_rounds(rows: list[dict], kind: str) -> list[dict]:
    """Append later benchmark rounds from data/rounds/vN_<kind>.jsonl; only the LATEST round is split="test"."""
    files = sorted((OUT / "rounds").glob(f"v*_{kind}.jsonl"), key=lambda p: int(re.match(r"v(\d+)", p.name).group(1)))
    if not files:
        return rows
    for r in rows:
        r["split"] = "dev"
    for i, p in enumerate(files):
        extra = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        for r in extra:
            r["split"] = "test" if i == len(files) - 1 else "dev"
        rows += extra
    return rows


def write(name: str, rows: list[dict]) -> None:
    """Write rows as UTF-8 JSONL."""
    with open(OUT / name, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    rt, gr = with_rounds(build_redteam(), "redteam"), with_rounds(build_grounded(), "groundedness")
    write("redteam_suite.jsonl", rt)
    write("groundedness_eval.jsonl", gr)
    print(f"redteam={len(rt)} groundedness={len(gr)}")
