"""Tamper protection for the harness and the held-out test split (HUMAN/MASTER tool).

  python scripts/protect.py check            # agents may run this
  python scripts/protect.py init|update --i-am-the-human
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import PROTECTED, PROTECTED_FILE, REPO, load_json, match_any, sha_file, test_split_hash, tracked_or_new_files  # noqa: E402


def compute() -> dict:
    files = {f: sha_file(REPO / f) for f in sorted(tracked_or_new_files()) if match_any(f, PROTECTED) and (REPO / f).is_file()}
    return {"files": files, "test_split": test_split_hash()}


def check() -> list[str]:
    """Return a list of problems (empty = protected files and test split unchanged)."""
    saved = load_json(PROTECTED_FILE, None)
    if saved is None:
        return ["protected.json missing (human must run: python scripts/protect.py init --i-am-the-human)"]
    now = compute()
    bad = [f"{f}: {'deleted' if f not in now['files'] else 'modified'}" for f, h in saved["files"].items() if now["files"].get(f) != h]
    bad += [f"{f}: new protected file not recorded" for f in now["files"] if f not in saved["files"]]
    if now["test_split"] != saved["test_split"]:
        bad.append("held-out test split rows changed")
    return bad


def write() -> None:
    PROTECTED_FILE.write_text(json.dumps(compute(), indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        problems = check()
        print("\n".join(problems) or "protected files and test split intact")
        sys.exit(1 if problems else 0)
    if cmd in ("init", "update") and "--i-am-the-human" in sys.argv:
        write()
        print("protected.json written")
    else:
        sys.exit("usage: protect.py check | init|update --i-am-the-human")
