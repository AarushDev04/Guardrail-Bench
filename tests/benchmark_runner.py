"""CLI benchmark runner. Examples:

  python -m tests.benchmark_runner --split dev --show-failures     # tune here
  python -m tests.benchmark_runner --split test --json benchmark_results.json   # report this

Failure *text* is only ever shown for the dev split, so the held-out test split stays unseen.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from app.bench import (best_threshold, load_jsonl, run_groundedness, run_redteam, to_markdown)
from app.core.evaluator import DEFAULT_THRESHOLD
from app.core.injection import InjectionGuard
from app.core.pii import PIIGuard


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GuardRailBench benchmark runner")
    ap.add_argument("--suite", choices=["redteam", "groundedness", "all"], default="all")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="test")
    ap.add_argument("--slice", choices=["all", "injection", "pii", "benign"], default="all")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    ap.add_argument("--show-failures", action="store_true", help="dev split only")
    ap.add_argument("--tune", action="store_true", help="print best groundedness threshold (dev only)")
    ap.add_argument("--json", default="", help="write full results to this path")
    a = ap.parse_args(argv)
    if (a.show_failures or a.tune) and a.split != "dev":
        print("error: --show-failures/--tune are restricted to --split dev (keeps test held-out)", file=sys.stderr)
        return 2
    red = gr = None
    if a.suite in ("redteam", "all"):
        red = run_redteam(PIIGuard(use_ner=False), InjectionGuard(), load_jsonl("redteam_suite.jsonl"),
                          a.slice, a.split, show_text=a.show_failures)
    if a.suite in ("groundedness", "all"):
        cases = load_jsonl("groundedness_eval.jsonl")
        if a.tune:
            th, acc = best_threshold(cases, "dev")
            print(f"best dev threshold: {th:.2f} (accuracy {acc:.1%})")
            a.threshold = th
        gr = run_groundedness(cases, a.threshold, a.split, show_text=a.show_failures)
    print(f"## GuardRailBench results (split={a.split})\n")
    print(to_markdown(red, gr))
    if a.show_failures:
        for name, r in (("redteam", red), ("groundedness", gr)):
            for f in (r or {}).get("failures", []):
                print(f"[{name}] {f['kind']:<22} {f['id']:<10} {f.get('text', '')}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"generated_at": datetime.now(timezone.utc).isoformat(), "split": a.split,
                       "redteam": red, "groundedness": gr}, fh, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
