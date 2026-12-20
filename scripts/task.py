"""Task state machine. Agents call: show, start, submit. The master calls: ready, list, block.

  python scripts/task.py list | ready | show ID | start ID | submit ID | block ID --reason TEXT
  python scripts/task.py human-done ID --evidence TEXT
Status flow: todo -> in_progress -> submitted -> audited -> approved -> merged   (rework returns to in_progress)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import (IN_FLIGHT, MAX_REWORK, REPO, git, load_status, load_tasks, match_any, now, owned_hash,  # noqa: E402
                  save_status, verify_ledger)
from gate import print_result, run_gate  # noqa: E402

MAX_PARALLEL = 3


def stat(st: dict[str, Any], tid: str) -> dict[str, Any]:
    return st["tasks"].setdefault(tid, {"status": "todo", "rework": 0, "gate_failures": 0})


def overlaps(a: list[str], b: list[str]) -> bool:
    """Conservative: two ownership lists overlap if any literal prefix of one matches the other."""
    def pre(p: str) -> str:
        return p.split("*")[0]
    return any(pre(x).startswith(pre(y)) or pre(y).startswith(pre(x)) for x in a for y in b if pre(x) and pre(y)) or \
        any(match_any(x, [y]) or match_any(y, [x]) for x in a for y in b)


def deps_done(tasks: dict[str, Any], st: dict[str, Any], t: dict[str, Any]) -> bool:
    return all(st["tasks"].get(d, {}).get("status") == "merged" for d in t.get("depends_on", []))


def ready_tasks(tasks: dict[str, Any], st: dict[str, Any]) -> list[dict[str, Any]]:
    busy = [p for tid, s in st["tasks"].items() if s.get("status") in IN_FLIGHT for p in tasks[tid].get("owns", [])]
    out = []
    for t in tasks.values():
        s = stat(st, t["id"])
        if s["status"] == "todo" and deps_done(tasks, st, t) and not overlaps(t.get("owns", []), busy):
            out.append(t)
    return out


def cmd_list(tasks: dict[str, Any], st: dict[str, Any]) -> None:
    print(f"{'ID':8} {'STATUS':12} {'MS':3} {'AGENT':11} {'RISK':5} TITLE")
    for t in tasks.values():
        s = stat(st, t["id"])
        print(f"{t['id']:8} {s['status']:12} {t['milestone']:3} {t.get('agent', ''):11} {t.get('risk', ''):5} {t['title']}")


def cmd_ready(tasks: dict[str, Any], st: dict[str, Any]) -> None:
    ready = ready_tasks(tasks, st)
    chosen: list[dict[str, Any]] = []
    for t in sorted(ready, key=lambda x: (x["milestone"], x["id"])):
        if t.get("kind") == "human" or len(chosen) >= MAX_PARALLEL:
            continue
        if not overlaps(t.get("owns", []), [p for c in chosen for p in c.get("owns", [])]):
            chosen.append(t)
    print("READY (all):", ", ".join(t["id"] for t in ready) or "none")
    print("HUMAN-ACTION:", ", ".join(t["id"] for t in ready if t.get("kind") == "human") or "none")
    print(f"PARALLEL SET (<= {MAX_PARALLEL}, disjoint files): " + (", ".join(f"{t['id']}[{t.get('agent')}]" for t in chosen) or "none"))


def cmd_show(tasks: dict[str, Any], st: dict[str, Any], tid: str) -> None:
    t, s = tasks[tid], stat(st, tid)
    print(json.dumps({"card": t, "status": s}, indent=2))
    if s.get("feedback"):
        print("\nREWORK FEEDBACK (fix exactly this):\n" + s["feedback"])


def cmd_start(tasks: dict[str, Any], st: dict[str, Any], tid: str) -> int:
    t, s = tasks[tid], stat(st, tid)
    if t.get("kind") == "human":
        print("human task: use `human-done`"); return 1
    if s["status"] not in ("todo", "rework"):
        print(f"cannot start: status is {s['status']}"); return 1
    if not deps_done(tasks, st, t):
        print(f"cannot start: unmet dependencies {t.get('depends_on')}"); return 1
    busy = [p for k, v in st["tasks"].items() if v.get("status") in IN_FLIGHT and k != tid for p in tasks[k].get("owns", [])]
    if overlaps(t.get("owns", []), busy):
        print("cannot start: file ownership overlaps an in-flight task"); return 1
    if sum(1 for v in st["tasks"].values() if v.get("status") == "in_progress") >= MAX_PARALLEL and s["status"] == "todo":
        print(f"cannot start: {MAX_PARALLEL} tasks already in progress"); return 1
    (REPO / ".agent" / "reports").mkdir(parents=True, exist_ok=True)
    s.update(status="in_progress", base=git("rev-parse", "HEAD").strip(), started=now())
    save_status(st, "start", tid)
    print(f"STARTED {tid}. Own ONLY: {t.get('owns')}. Write your report to .agent/reports/{tid}.md")
    return 0


def cmd_submit(tasks: dict[str, Any], st: dict[str, Any], tid: str) -> int:
    t, s = tasks[tid], stat(st, tid)
    if s["status"] != "in_progress":
        print(f"cannot submit: status is {s['status']}"); return 1
    res = run_gate(tid, True)
    print_result(res)
    if not res["ok"]:
        s["gate_failures"] += 1
        s["last_gate_failures"] = [c["name"] for c in res["checks"] if not c["ok"]]
        save_status(st, "gate_fail", tid)
        print("NOT SUBMITTED. Fix the FAIL lines above and run submit again."); return 1
    s.update(status="submitted", submitted=now(), submitted_hash=owned_hash(t), feedback="")
    save_status(st, "submit", tid)
    print("SUBMITTED. Stop now and report to the master. Do not edit files again.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "ready", "show", "start", "submit", "block", "human-done"])
    ap.add_argument("id", nargs="?")
    ap.add_argument("--reason", default="")
    ap.add_argument("--evidence", default="")
    a = ap.parse_args()
    ok, detail = verify_ledger()
    if not ok:
        print(f"REFUSING: {detail}. Status was tampered with; escalate to the human."); return 2
    tasks, st = load_tasks(), load_status()
    if a.cmd in ("list", "ready"):
        (cmd_list if a.cmd == "list" else cmd_ready)(tasks, st); return 0
    if a.id not in tasks:
        print("unknown or missing task id"); return 1
    if a.cmd == "show":
        cmd_show(tasks, st, a.id); return 0
    if a.cmd == "start":
        return cmd_start(tasks, st, a.id)
    if a.cmd == "submit":
        return cmd_submit(tasks, st, a.id)
    s = stat(st, a.id)
    if a.cmd == "block":
        s.update(status="blocked", reason=a.reason); save_status(st, "block", a.id)
        print(f"{a.id} BLOCKED: {a.reason}. Escalate to the human."); return 0
    if tasks[a.id].get("kind") != "human" or not a.evidence:
        print("human-done needs a human task and --evidence"); return 1
    if not deps_done(tasks, st, tasks[a.id]):
        print("unmet dependencies"); return 1
    s.update(status="merged", evidence=a.evidence, merged=now(), commit=git("rev-parse", "--short", "HEAD").strip())
    save_status(st, "human_done", a.id, actor="human")
    print(f"{a.id} recorded as done by the human."); return 0


if __name__ == "__main__":
    sys.exit(main())
