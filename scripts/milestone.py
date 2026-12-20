"""Close a milestone: all tasks merged, master milestone PASS recorded, clean tree, tests green -> version bump + git tag.

  python scripts/milestone.py status
  python scripts/milestone.py close M1 --version 0.6.0
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import AGENT, REPO, changed_files, git, load_json, load_status, load_tasks, now, run  # noqa: E402
from commit_task import IDENT  # noqa: E402
from gate import parse_pytest  # noqa: E402


def main() -> int:
    tasks, st = load_tasks(), load_status()
    if len(sys.argv) >= 2 and sys.argv[1] == "status":
        for m in sorted({t["milestone"] for t in tasks.values()}):
            ts = [t["id"] for t in tasks.values() if t["milestone"] == m]
            done = [i for i in ts if st["tasks"].get(i, {}).get("status") == "merged"]
            print(f"{m}: {len(done)}/{len(ts)} merged" + ("  [closed]" if m in st.get("milestones", {}) else ""))
        return 0
    if len(sys.argv) < 5 or sys.argv[1] != "close" or sys.argv[3] != "--version":
        print(__doc__); return 1
    m, ver = sys.argv[2], sys.argv[4]
    problems = []
    open_ = [t["id"] for t in tasks.values() if t["milestone"] == m and st["tasks"].get(t["id"], {}).get("status") != "merged"]
    if open_:
        problems.append(f"tasks not merged: {open_}")
    ms = load_json(AGENT / "milestones" / f"{m}.json", {})
    if ms.get("verdict") != "PASS":
        problems.append("no master milestone PASS (audit_record.py --milestone ...)")
    if changed_files():
        problems.append(f"uncommitted files: {changed_files()[:5]}")
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        problems.append("version must be X.Y.Z")
    if not problems:
        rc, out = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], timeout=900)
        if rc != 0:
            problems.append(f"tests failing: {out.strip().splitlines()[-1]}")
    if problems:
        print("REFUSED:\n- " + "\n- ".join(problems)); return 1
    (REPO / "VERSION").write_text(ver + "\n")
    cl = REPO / "CHANGELOG.md"
    c = cl.read_text(encoding="utf-8")
    cl.write_text(c.replace("## [Unreleased]\n", f"## [Unreleased]\n\n## [{ver}] - {now()[:10]} ({m})\n", 1), encoding="utf-8")
    st.setdefault("milestones", {})[m] = {"version": ver, "closed": now()}
    from _lib import save_status
    save_status(st, "milestone_close", m, actor="master")
    git("add", "-A", "--", "VERSION", "CHANGELOG.md", ".agent")
    git(*IDENT, "commit", "-m", f"[release] {m} -> v{ver}")
    git(*IDENT, "tag", "-a", f"v{ver}", "-m", f"{m} complete")
    print(f"MILESTONE {m} closed: v{ver} tagged. STOP the session here (see docs/BUDGET.md) and print the resume prompt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
