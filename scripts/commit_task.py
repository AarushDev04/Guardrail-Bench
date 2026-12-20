"""The ONLY way code enters git. Requires: status approved, content hash unchanged since audit, fresh gate pass.

  python scripts/commit_task.py TASK_ID
Creates two commits: the task's files ("[T-x] title") and the bookkeeping ("[bookkeeping] ...": status, audits, REVISIONS, CHANGELOG).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protect  # noqa: E402
from _lib import AGENT, REPO, git, load_json, load_status, load_tasks, now, owned_changed, owned_hash, report_path, save_status, verify_ledger  # noqa: E402
from gate import print_result, run_gate  # noqa: E402
from snapshot_state import collect, render, update_bible  # noqa: E402

IDENT = ["-c", "user.name=GuardRailBench Harness", "-c", "user.email=harness@localhost"]


def audit_summary(tid: str, rework: int) -> str:
    out = []
    for by in ("auditor", "master"):
        for p in sorted((AGENT / "audits").glob(f"{tid}.{by}.*.json")):
            a = json.loads(p.read_text())
            if a["verdict"] == "PASS":
                out.append(f"{by} PASS (model {a.get('model', 'n/a')})")
    return "; ".join(out) + f"; rework cycles: {rework}"


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: commit_task.py TASK_ID"); return 1
    tid = sys.argv[1]
    tasks, st = load_tasks(), load_status()
    if tid not in tasks:
        print("unknown task"); return 1
    t, s = tasks[tid], st["tasks"].get(tid, {})
    ok, d = verify_ledger()
    problems = [] if ok else [d]
    if s.get("status") != "approved":
        problems.append(f"status is '{s.get('status')}', must be 'approved'")
    h = owned_hash(t)
    if not (h == s.get("submitted_hash") == s.get("audited_hash") == s.get("approved_hash")):
        problems.append("files changed since submit/audit/approval")
    problems += protect.check() if not t.get("allow_protected") and not t.get("touches_test_split") else []
    if problems:
        print("REFUSED:\n- " + "\n- ".join(problems)); return 1
    res = run_gate(tid, True)
    print_result(res)
    if not res["ok"]:
        print("REFUSED: fresh gate failed"); return 1
    files = owned_changed(t)
    git("add", "-A", "--", *files)
    git(*IDENT, "commit", "-m", f"[{tid}] {t['title']}\n\nTask-Id: {tid}\nGate: pass ({res['tests_passed']} tests)\n{audit_summary(tid, s.get('rework', 0))}")
    from _lib import changed_files as _changed
    left = [f for f in files if f in _changed()]
    if left:
        print(f"POST-COMMIT VERIFICATION FAILED: files still dirty after commit: {left}. Stop and tell the human."); return 1
    head = git("rev-parse", "--short", "HEAD").strip()
    numstat = [ln.split("\t") for ln in git("show", "--numstat", "--format=", "HEAD").splitlines() if ln]
    rev_file = REPO / "docs" / "REVISIONS.md"
    text = rev_file.read_text(encoding="utf-8")
    n = len(re.findall(r"^### REV-\d+", text, re.M)) + 1
    summary = ""
    rp = REPO / report_path(t)
    if rp.exists():
        m = re.search(r"^## What changed\n(.*?)(?=^## )", rp.read_text(encoding="utf-8"), re.S | re.M)
        summary = " ".join((m.group(1) if m else "").split())[:400]
    entry = (f"\n### REV-{n:03d} | {now()} | {tid} | {t['title']}\n- Commit: `{head}`\n"
             f"- Files: " + ", ".join(f"`{f}` (+{a}/-{r})" for a, r, f in numstat) + "\n"
             f"- Gate: PASS ({res['tests_passed']} tests) | {audit_summary(tid, s.get('rework', 0))}\n- Summary: {summary}\n")
    rev_file.write_text(text.rstrip("\n") + "\n" + entry, encoding="utf-8")
    cl = REPO / "CHANGELOG.md"
    if cl.exists() and t.get("changelog"):
        c = cl.read_text(encoding="utf-8")
        cl.write_text(c.replace("## [Unreleased]\n", f"## [Unreleased]\n- {tid}: {t['changelog']} (REV-{n:03d})\n", 1), encoding="utf-8")
    s.update(status="merged", commit=head, merged=now(), revision=f"REV-{n:03d}")
    save_status(st, "merge", tid)
    state = collect(res["tests_passed"], False, False)
    (AGENT / "state.json").write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    from snapshot_state import process_metrics
    (AGENT / "process_metrics.json").write_text(json.dumps(process_metrics(tasks, load_status()), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    from _lib import changed_files
    bible_dirty = "docs/PROJECT_BIBLE.md" in changed_files()
    if not bible_dirty:
        update_bible(state)
    book = [".agent/status.json", ".agent/ledger.jsonl", ".agent/state.json", ".agent/process_metrics.json", ".agent/gates",
            ".agent/audits", "docs/REVISIONS.md", "CHANGELOG.md"] + ([] if bible_dirty else ["docs/PROJECT_BIBLE.md"])
    git("add", "-A", "--", *[b for b in book if (REPO / b).exists()])
    git(*IDENT, "commit", "-m", f"[bookkeeping] {tid} (REV-{n:03d})")
    print(f"MERGED {tid} as {head} (REV-{n:03d})" + ("; Bible STATE refresh deferred (scribe in flight)" if bible_dirty else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
