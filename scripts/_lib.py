"""Shared helpers for the agent-workflow scripts. Standard library only (works on any machine)."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / ".agent"
TASKS_FILE, STATUS_FILE, LEDGER_FILE = AGENT / "tasks.json", AGENT / "status.json", AGENT / "ledger.jsonl"
STATE_FILE, PROTECTED_FILE = AGENT / "state.json", AGENT / "protected.json"
IN_FLIGHT = ("in_progress", "submitted", "audited", "approved")
MAX_REWORK = 2
ZERO = "0" * 64

# Files only scripts may write (status machine, evidence). Agents must never edit these directly.
SCRIPT_MANAGED = [".agent/status.json", ".agent/ledger.jsonl", ".agent/state.json", ".agent/process_metrics.json",
                  ".agent/gates/**", ".agent/audits/**", ".agent/milestones/**"]
# The harness itself: a task may only touch these if its card sets allow_protected (human decision).
PROTECTED = ["scripts/**", ".opencode/**", "AGENTS.md", "opencode.json", ".agent/tasks.json", "config/**",
             "docs/EXECUTION_PLAN.md", "docs/AUDIT_CHECKLIST.md", "docs/BUDGET.md", "docs/OPENCODE_SETUP.md"]


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def sha(data: "str | bytes") -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def sha_file(path: Path) -> str:
    return sha(path.read_bytes())


def _rx(pattern: str) -> "re.Pattern[str]":
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile("^" + out + "$")


def match_any(path: str, patterns: list[str]) -> bool:
    """Glob match with ``**`` support (``dir/**`` covers everything below dir)."""
    return any(_rx(p).match(path) for p in patterns)


def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def run(cmd: "str | list[str]", timeout: int = 300) -> tuple[int, str]:
    """Run a command from the repo root; returns (returncode, last 2000 chars of output)."""
    try:
        r = subprocess.run(cmd, shell=isinstance(cmd, str), cwd=REPO, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr)[-2000:]
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {timeout}s"


def changed_files() -> list[str]:
    """Paths modified/added/deleted/untracked relative to HEAD (ignores .gitignore'd files)."""
    git("update-index", "-q", "--really-refresh", check=False)  # never trust the stat cache (same-size rewrites)
    toks = git("status", "--porcelain=v1", "-z", "-uall").split("\0")
    files, i = [], 0
    while i < len(toks):
        t = toks[i]
        i += 1
        if len(t) < 4:
            continue
        if "R" in t[:2] or "C" in t[:2]:
            i += 1  # skip the origin path of a rename/copy
        files.append(t[3:])
    return sorted(set(files))


def load_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def load_tasks() -> dict[str, dict[str, Any]]:
    return {t["id"]: t for t in json.loads(TASKS_FILE.read_text(encoding="utf-8"))["tasks"]}


def load_status() -> dict[str, Any]:
    return load_json(STATUS_FILE, {"tasks": {}, "milestones": {}})


def _ledger() -> list[dict[str, Any]]:
    if not LEDGER_FILE.exists():
        return []
    return [json.loads(x) for x in LEDGER_FILE.read_text(encoding="utf-8").splitlines() if x.strip()]


def save_status(st: dict[str, Any], action: str, task_id: str = "", actor: str = "script") -> None:
    """Write status.json and append a hash-chained ledger entry (tamper evidence)."""
    STATUS_FILE.write_text(json.dumps(st, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    led = _ledger()
    prev = led[-1]["hash"] if led else ZERO
    e = {"ts": now(), "task": task_id, "action": action, "actor": actor, "status_sha": sha(canon(st))}
    e["prev"], e["hash"] = prev, sha(prev + canon(e))
    with open(LEDGER_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(e, sort_keys=True) + "\n")


def verify_ledger() -> tuple[bool, str]:
    """Chain intact and the last recorded status hash equals the current status.json."""
    led, prev = _ledger(), ZERO
    for n, e in enumerate(led, 1):
        body = {k: v for k, v in e.items() if k not in ("hash", "prev")}  # exactly what save_status hashed
        if e.get("prev") != prev or sha(prev + canon(body)) != e.get("hash"):
            return False, f"ledger chain broken at entry {n}"
        prev = e["hash"]
    if led and led[-1]["status_sha"] != sha(canon(load_status())):
        return False, "status.json was modified outside the scripts"
    return True, f"{len(led)} ledger entries ok"


def report_path(task: dict[str, Any]) -> str:
    return f".agent/reports/{task['id']}.md"


def owned_changed(task: dict[str, Any]) -> list[str]:
    """Changed files that belong to this task (its owns globs plus its report)."""
    pats = list(task.get("owns", [])) + [report_path(task)]
    return [f for f in changed_files() if match_any(f, pats)]


def owned_hash(task: dict[str, Any]) -> str:
    h = hashlib.sha256()
    for f in sorted(owned_changed(task)):
        p = REPO / f
        h.update(f.encode() + (sha_file(p).encode() if p.exists() else b"DELETED"))
    return h.hexdigest()


def test_split_hash() -> str:
    """Hash of all split=='test' dataset rows (protects the held-out set from edits)."""
    rows = []
    for name in ("redteam_suite.jsonl", "groundedness_eval.jsonl"):
        p = REPO / "data" / name
        if p.exists():
            rows += [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    return sha(canon(sorted((r for r in rows if r.get("split") == "test"), key=lambda r: r["id"])))


def tracked_or_new_files() -> list[str]:
    return [f for f in git("ls-files", "-co", "--exclude-standard").splitlines() if f]
