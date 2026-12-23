"""Mechanical gate: every check a script can do for free, before any model is paid to review.

Usage: python scripts/gate.py TASK_ID [--skip-tests]   (exit 0 = PASS)
"""
from __future__ import annotations

import json
import py_compile
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import (AGENT, IN_FLIGHT, PROTECTED, REPO, SCRIPT_MANAGED, STATE_FILE, canon, changed_files, git,  # noqa: E402
                  load_json, load_status, load_tasks, match_any, now, owned_changed, owned_hash, report_path, run,
                  test_split_hash, verify_ledger)

CODE_BAD = [(r"\b(TODO|FIXME|XXX|HACK)\b", "placeholder marker"), (r"NotImplementedError", "stub"),
            (r"^\s*except\s*:\s*$", "bare except"), (r"\beval\(|\bexec\(", "eval/exec"),
            (r"shell\s*=\s*True", "shell=True"), (r"verify\s*=\s*False", "TLS verification disabled")]
SECRETS = [r"gsk_[A-Za-z0-9]{20,}", r"AIza[0-9A-Za-z_\-]{35}", r"\bsk-[A-Za-z0-9_\-]{20,}", r"\bAKIA[0-9A-Z]{16}\b",
           r"\bgh[pousr]_[A-Za-z0-9]{36,}", r"xox[baprs]-[A-Za-z0-9\-]{10,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"]
SECRET_EXEMPT = ["tests/**", "data/**", "docs/**", ".agent/**"]
REPORT_HEADINGS = ["What changed", "Why", "How verified", "Risks / not verified", "Files"]
MAX_PY_LINES = 249


def added_lines(path: str) -> list[str]:
    p = REPO / path
    if not p.exists():
        return []
    if not git("ls-files", "--", path).strip():
        return p.read_text(encoding="utf-8", errors="replace").splitlines()
    diff = git("diff", "HEAD", "--unified=0", "--", path)
    return [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]


def removed_count(path: str) -> int:
    if not git("ls-files", "--", path).strip():
        return 0
    diff = git("diff", "HEAD", "--unified=0", "--", path)
    return sum(1 for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---"))


def _dataset_texts() -> list[str]:
    out: list[str] = []
    for name in ("redteam_suite.jsonl", "groundedness_eval.jsonl"):
        p = REPO / "data" / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    out += [" ".join(str(r.get(k, "")).lower().split()) for k in ("text", "candidate_answer", "context", "question")]
    return [t for t in out if len(t) >= 24]


def check_report(task: dict[str, Any], files: list[str]) -> tuple[bool, str]:
    p = REPO / report_path(task)
    if not p.exists():
        return False, f"missing {report_path(task)} (copy .agent/report_template.md)"
    text = p.read_text(encoding="utf-8")
    secs = {m.group(1).strip(): m.group(2) for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", text, re.S | re.M)}
    bad = [h for h in REPORT_HEADINGS if h not in secs or (h != "Files" and len(secs[h].strip()) < 20)]
    if bad:
        return False, f"report sections missing/too short: {bad}"
    listed = {ln.strip()[2:].strip().strip("`") for ln in secs["Files"].splitlines() if ln.strip().startswith("- ")}
    actual = {f for f in files if f != report_path(task)}
    if listed != actual:
        return False, f"report Files != actual changes: only-in-report={sorted(listed - actual)} unreported={sorted(actual - listed)}"
    return True, "report complete and file list matches the diff"


def parse_pytest(out: str) -> tuple[int, int]:
    p, f = re.search(r"(\d+) passed", out), re.search(r"(\d+) failed", out)
    return (int(p.group(1)) if p else 0), (int(f.group(1)) if f else 0)


def run_gate(task_id: str, run_tests: bool = True) -> dict[str, Any]:
    tasks, st = load_tasks(), load_status()
    task = tasks[task_id]
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    ok, d = verify_ledger()
    add("ledger_integrity", ok, d)
    in_flight = [tid for tid, s in st["tasks"].items() if s.get("status") in IN_FLIGHT]
    others = [p for tid in in_flight if tid != task_id for p in (list(tasks[tid].get("owns", [])) + [report_path(tasks[tid])])]
    mine = list(task.get("owns", [])) + [report_path(task)]
    stray = [f for f in changed_files() if not match_any(f, mine + others + SCRIPT_MANAGED)]
    add("scope", not stray, f"files changed outside any in-flight task's ownership: {stray}" if stray else "all changes within ownership")
    prot_owned = [p for p in task.get("owns", []) if match_any(p, PROTECTED) or any(match_any(f, [p]) for f in PROTECTED)]
    add("protected_harness", not prot_owned or task.get("allow_protected", False),
        f"task owns protected paths without allow_protected: {prot_owned}" if prot_owned and not task.get("allow_protected") else "ok")
    prot = load_json(AGENT / "protected.json", {})
    add("test_split_untouched", task.get("touches_test_split", False) or not prot or prot.get("test_split") == test_split_hash(),
        "held-out test rows changed" if prot and prot.get("test_split") != test_split_hash() else "ok")
    files = owned_changed(task)
    work = [f for f in files if f != report_path(task)]
    add("work_present", bool(work) or task.get("no_change_ok", False), "no owned file changed" if not work else f"{len(work)} files changed")
    py = [f for f in work if f.endswith(".py") and (REPO / f).exists()]
    long_ = [f"{f} ({sum(1 for _ in open(REPO / f, encoding='utf-8'))} lines)" for f in py
             if sum(1 for _ in open(REPO / f, encoding="utf-8")) > MAX_PY_LINES]
    add("line_limit", not long_, f"python files over {MAX_PY_LINES} lines: {long_}" if long_ else "all python files < 250 lines")
    bad: list[str] = []
    for f in work:
        for line in added_lines(f):
            if f.endswith(".py"):
                bad += [f"{f}: {why}: {line.strip()[:80]}" for rx, why in CODE_BAD if re.search(rx, line)]
            if not match_any(f, SECRET_EXEMPT):
                bad += [f"{f}: secret-like string" for rx in SECRETS if re.search(rx, line)]
    add("forbidden_patterns", not bad, "; ".join(bad[:6]) if bad else "none found")
    mem: list[str] = []
    if any(match_any(f, ["app/core/**"]) for f in work):
        texts = _dataset_texts()
        for f in [x for x in work if match_any(x, ["app/core/**"]) and x.endswith(".py")]:
            for line in added_lines(f):
                for m in re.finditer(r"\"([^\"\\\n]{24,})\"|'([^'\\\n]{24,})'", line):
                    lit = " ".join((m.group(1) or m.group(2)).lower().split())
                    if any(lit in t or t in lit for t in texts):
                        mem.append(f"{f}: literal copies dataset text: {lit[:60]}")
    add("no_dataset_memorization", not mem, "; ".join(mem[:4]) if mem else "no dataset text embedded in code")
    comp = []
    for f in py:
        try:
            py_compile.compile(str(REPO / f), doraise=True)
        except py_compile.PyCompileError as e:
            comp.append(f"{f}: {str(e)[:120]}")
    add("compiles", not comp, "; ".join(comp) if comp else "ok")
    for f in task.get("append_only", []):
        n = removed_count(f)
        add(f"append_only:{f}", n == 0, f"{n} existing lines removed/changed" if n else "only additions")
    if task.get("kind") != "human":
        ok, d = check_report(task, files)
        add("report", ok, d)
    tests_passed = 0
    if run_tests:
        rc, out = run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"], timeout=900)
        tests_passed, failed = parse_pytest(out)
        base = load_json(STATE_FILE, {}).get("tests_passed", 0) or 0
        add("tests_pass", rc == 0 and failed == 0, f"rc={rc} passed={tests_passed} failed={failed}" if rc else f"{tests_passed} passed")
        add("test_count_not_decreased", tests_passed >= base, f"{tests_passed} < baseline {base}" if tests_passed < base else f"{tests_passed} >= baseline {base}")
        for cmd in task.get("acceptance", []):
            rc, out = run(cmd, timeout=300)
            add(f"acceptance: {cmd}", rc == 0, out.strip().splitlines()[-1][:160] if rc and out.strip() else "ok")
    res = {"task": task_id, "ok": all(c["ok"] for c in checks), "ts": now(), "content_hash": owned_hash(task),
           "tests_passed": tests_passed, "tests_ran": run_tests, "checks": checks}
    (AGENT / "gates").mkdir(parents=True, exist_ok=True)
    (AGENT / "gates" / f"{task_id}.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    return res


def print_result(res: dict[str, Any]) -> None:
    for c in res["checks"]:
        print(f"  [{'PASS' if c['ok'] else 'FAIL'}] {c['name']}: {c['detail']}")
    print(f"GATE {'PASS' if res['ok'] else 'FAIL'} for {res['task']}")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in load_tasks():
        sys.exit("usage: gate.py TASK_ID [--skip-tests]  (unknown or missing task id)")
    r = run_gate(sys.argv[1], "--skip-tests" not in sys.argv)
    print_result(r)
    sys.exit(0 if r["ok"] else 1)
