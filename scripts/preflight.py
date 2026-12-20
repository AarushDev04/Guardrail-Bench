"""Environment and integrity check. Run at the start of EVERY session. Exit 0 = READY.

  python scripts/preflight.py [--quick] [--allow-dirty]
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protect  # noqa: E402
from _lib import REPO, changed_files, git, load_json, load_tasks, match_any, run, tracked_or_new_files, verify_ledger  # noqa: E402
from apply_models import TIERS, current  # noqa: E402
from gate import SECRET_EXEMPT, SECRETS, parse_pytest  # noqa: E402

AGENT_NAMES = set(TIERS) | {"human", "master"}


def validate_tasks() -> list[str]:
    errs, tasks = [], load_tasks()
    for t in tasks.values():
        for d in t.get("depends_on", []):
            if d not in tasks:
                errs.append(f"{t['id']}: unknown dependency {d}")
        if t.get("kind") != "human" and not t.get("acceptance"):
            errs.append(f"{t['id']}: no acceptance commands")
        if t.get("agent") not in AGENT_NAMES:
            errs.append(f"{t['id']}: unknown agent {t.get('agent')}")
        if t.get("kind") != "human" and not t.get("owns") and not t.get("no_change_ok"):
            errs.append(f"{t['id']}: owns nothing")
    seen: set[str] = set()

    def visit(i: str, stack: tuple[str, ...]) -> None:
        if i in stack:
            errs.append(f"dependency cycle: {' -> '.join(stack + (i,))}")
        elif i not in seen:
            seen.add(i)
            for d in tasks[i].get("depends_on", []):
                if d in tasks:
                    visit(d, stack + (i,))

    for i in tasks:
        visit(i, ())
    return errs


def main() -> int:
    quick, allow_dirty = "--quick" in sys.argv, "--allow-dirty" in sys.argv
    rows: list[tuple[str, str, str]] = []

    def add(name: str, level: str, detail: str) -> None:
        rows.append((name, level, detail))

    add("python>=3.11", "PASS" if sys.version_info >= (3, 11) else "FAIL", sys.version.split()[0])
    try:
        git("rev-parse", "HEAD")
        dirty = changed_files()
        add("git clean", "PASS" if not dirty else ("WARN" if allow_dirty else "FAIL"),
            "clean" if not dirty else f"{len(dirty)} uncommitted files, e.g. {dirty[:3]} (commit via the harness or use --allow-dirty)")
    except RuntimeError as e:
        add("git repo", "FAIL", str(e))
    for mod in ("fastapi", "pydantic", "httpx", "pytest", "streamlit", "plotly", "pandas"):
        r = subprocess.run([sys.executable, "-c", f"import {mod}"], capture_output=True)
        add(f"import {mod}", "PASS" if r.returncode == 0 else "FAIL", "ok" if r.returncode == 0 else "pip install -r requirements.txt")
    r = subprocess.run([sys.executable, "-c", "import spacy; spacy.load('en_core_web_sm')"], capture_output=True)
    add("spaCy model", "PASS" if r.returncode == 0 else "WARN", "ok" if r.returncode == 0 else "NER disabled until: python -m spacy download en_core_web_sm")
    try:
        models = current()
        unset = [k for k, v in models.items() if "REPLACE_ME" in v or v == "(none)"]
        add("agent models set", "PASS" if not unset else "FAIL", f"unset: {unset} -> python scripts/apply_models.py" if unset else json.dumps(models))
    except FileNotFoundError as e:
        add("agent files", "FAIL", f"missing {e.filename}")
    try:
        json.loads((REPO / "opencode.json").read_text())
        add("opencode.json valid", "PASS", "ok")
    except Exception as e:
        add("opencode.json valid", "FAIL", str(e)[:100])
    ok, d = verify_ledger()
    add("ledger integrity", "PASS" if ok else "FAIL", d)
    prob = protect.check()
    add("protected files", "PASS" if not prob else "FAIL", "intact" if not prob else "; ".join(prob[:4]))
    terr = validate_tasks()
    add("tasks.json valid", "PASS" if not terr else "FAIL", f"{len(load_tasks())} tasks" if not terr else "; ".join(terr[:4]))
    leaked = [f for f in tracked_or_new_files() if (REPO / f).is_file() and not match_any(f, SECRET_EXEMPT) and not f.startswith("scripts/")
              and any(re.search(rx, (REPO / f).read_text(errors="ignore")) for rx in SECRETS)]
    add("no secrets in files", "PASS" if not leaked else "FAIL", "none" if not leaked else f"secret-like strings in {leaked}")
    add(".env not tracked", "PASS" if ".env" not in git("ls-files").split() else "FAIL", "ok")
    if not quick:
        rc, out = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], timeout=900)
        p, f = parse_pytest(out)
        base = load_json(REPO / ".agent" / "state.json", {}).get("tests_passed") or 0
        add("tests", "PASS" if rc == 0 and p >= base else "FAIL", f"{p} passed, {f} failed (baseline {base})")
    w = max(len(r[0]) for r in rows)
    for n, lv, d in rows:
        print(f"[{lv}] {n.ljust(w)}  {d}")
    fails = [r for r in rows if r[1] == "FAIL"]
    print("\nREADY" if not fails else f"\nNOT READY: {len(fails)} failing checks. Do NOT start work; fix these first (or ask the human).")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
