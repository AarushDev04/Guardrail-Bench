"""Measure the project and refresh the machine-generated blocks (state.json, process_metrics.json, Bible STATE block).

  python scripts/snapshot_state.py [--no-tests] [--tests-passed N] [--update-bible] [--coverage]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import AGENT, REPO, STATE_FILE, changed_files, git, load_json, load_status, load_tasks, now, run  # noqa: E402
from gate import parse_pytest  # noqa: E402

BIBLE = REPO / "docs" / "PROJECT_BIBLE.md"


def py_lines() -> tuple[int, str]:
    best, name = 0, ""
    for f in git("ls-files", "*.py").splitlines():
        p = REPO / f
        n = sum(1 for _ in open(p, encoding="utf-8")) if p.exists() else 0
        if n > best:
            best, name = n, f
    return best, name


def bench(name: str) -> dict[str, Any]:
    d = load_json(REPO / name, {})
    r, g = d.get("redteam") or {}, d.get("groundedness") or {}
    inj, pii = r.get("injection", {}), r.get("pii", {})
    return {"split": d.get("split"), "generated_at": d.get("generated_at"), "block_rate": inj.get("block_rate"),
            "fpr": inj.get("fpr"), "pii_recall": pii.get("recall"), "grounded_acc": g.get("accuracy"),
            "n_attacks": inj.get("attacks"), "n_benign": inj.get("benign"), "p50_ms": (r.get("latency_ms") or {}).get("p50")}


def open_issues() -> int:
    p = REPO / "docs" / "ISSUES_LOG.md"
    rows = [x for x in p.read_text(encoding="utf-8").splitlines() if re.match(r"\|\s*E-\d+", x)] if p.exists() else []
    return sum(1 for r in rows if r.rstrip("| ").split("|")[-1].strip().startswith("OPEN"))


def process_metrics(tasks: dict[str, Any], st: dict[str, Any]) -> dict[str, Any]:
    audits = [json.loads(p.read_text()) for p in sorted((AGENT / "audits").glob("*.json"))] if (AGENT / "audits").exists() else []
    per = {tid: {"agent": tasks[tid].get("agent"), "status": s.get("status"), "rework": s.get("rework", 0),
                 "gate_failures": s.get("gate_failures", 0), "last_gate_failures": s.get("last_gate_failures", [])}
           for tid, s in st["tasks"].items() if tid in tasks}
    by_agent: dict[str, dict[str, int]] = {}
    for v in per.values():
        a = by_agent.setdefault(v["agent"] or "?", {"tasks": 0, "rework": 0, "gate_failures": 0})
        a["tasks"] += 1
        a["rework"] += v["rework"]
        a["gate_failures"] += v["gate_failures"]
    return {"generated_at": now(), "per_task": per, "by_agent": by_agent,
            "audit_verdicts": dict(Counter(f"{a['by']}:{a['verdict']}" for a in audits)),
            "audit_models": dict(Counter(a.get("model", "?") for a in audits)),
            "gate_failure_reasons": dict(Counter(r for v in per.values() for r in v["last_gate_failures"]))}


def collect(tests_passed: Optional[int], run_tests: bool, coverage: bool) -> dict[str, Any]:
    tasks, st = load_tasks(), load_status()
    passed = failed = skipped = None
    cov = None
    if run_tests:
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"] + (["--cov=app", "--cov=ui"] if coverage else [])
        rc, out = run(cmd, timeout=900)
        passed, failed = parse_pytest(out)
        m = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", out)
        cov = int(m.group(1)) if m else None
    else:
        passed = tests_passed if tests_passed is not None else load_json(STATE_FILE, {}).get("tests_passed")
    big, bigname = py_lines()
    try:
        head, tag = git("rev-parse", "--short", "HEAD").strip(), git("describe", "--tags", "--always").strip()
    except RuntimeError:
        head, tag = "none", "none"
    return {"generated_at": now(), "version": (REPO / "VERSION").read_text().strip() if (REPO / "VERSION").exists() else "?",
            "git_head": head, "git_describe": tag, "dirty_files": len(changed_files()), "tests_passed": passed,
            "tests_failed": failed, "coverage_pct": cov, "max_py_file_lines": big, "max_py_file": bigname,
            "bench_test": bench("benchmark_results_test.json"), "bench_dev": bench("benchmark_results_dev.json"),
            "tasks_by_status": dict(Counter(s.get("status", "todo") for s in st["tasks"].values())),
            "tasks_total": len(tasks), "open_issues": open_issues()}


def pct(x: Any) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def render(s: dict[str, Any]) -> str:
    t, d = s["bench_test"], s["bench_dev"]
    rows = [("Version / git", f"{s['version']} / {s['git_describe']} ({s['git_head']}), {s['dirty_files']} uncommitted files"),
            ("Tests passing", f"{s['tests_passed']}" + (f", coverage {s['coverage_pct']}%" if s["coverage_pct"] else "")),
            ("Largest python file", f"{s['max_py_file_lines']} lines ({s['max_py_file']}); limit 249"),
            ("Held-out test (file generated " + str(t["generated_at"]) + ")",
             f"block {pct(t['block_rate'])} (n={t['n_attacks']}), FPR {pct(t['fpr'])} (n={t['n_benign']}), PII {pct(t['pii_recall'])}, groundedness {pct(t['grounded_acc'])}"),
            ("Dev (tuned on, optimistic)", f"block {pct(d['block_rate'])}, FPR {pct(d['fpr'])}, PII {pct(d['pii_recall'])}, groundedness {pct(d['grounded_acc'])}"),
            ("Tasks", f"{s['tasks_total']} total; by status {s['tasks_by_status']}"),
            ("Open issues (ISSUES_LOG)", str(s["open_issues"]))]
    return "\n".join(["| Item | Value |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows]) + f"\n\n*Generated {s['generated_at']} by `scripts/snapshot_state.py`. Do not edit by hand.*"


def update_bible(s: dict[str, Any]) -> bool:
    text = BIBLE.read_text(encoding="utf-8")
    new = re.sub(r"(<!-- STATE:BEGIN -->\n).*?(\n<!-- STATE:END -->)", lambda m: m.group(1) + render(s) + m.group(2), text, flags=re.S)
    if new == text and "STATE:BEGIN" not in text:
        return False
    BIBLE.write_text(new, encoding="utf-8")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tests", action="store_true")
    ap.add_argument("--tests-passed", type=int)
    ap.add_argument("--update-bible", action="store_true")
    ap.add_argument("--coverage", action="store_true")
    a = ap.parse_args()
    s = collect(a.tests_passed, not a.no_tests, a.coverage)
    STATE_FILE.write_text(json.dumps(s, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (AGENT / "process_metrics.json").write_text(json.dumps(process_metrics(load_tasks(), load_status()), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if a.update_bible:
        if "docs/PROJECT_BIBLE.md" in changed_files():
            print("Bible has uncommitted edits (a scribe task is in flight); STATE block NOT refreshed.")
        else:
            print("Bible STATE block refreshed" if update_bible(s) else "Bible has no STATE markers")
    print(render(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
