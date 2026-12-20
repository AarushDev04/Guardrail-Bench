"""Record an audit verdict (the only way a task can advance past 'submitted').

  python scripts/audit_record.py ID --by auditor --verdict PASS --model M --checks scope=1,spec_match=1,... --notes "..."
  python scripts/audit_record.py ID --by master  --verdict PASS --evidence "ran X, saw Y" --notes "..."
  python scripts/audit_record.py --milestone M1 --by master --verdict PASS --evidence "..." --notes "..."
A PASS is refused unless every required check is 1, the gate passed on these exact bytes, and (master) evidence is given.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import AGENT, MAX_REWORK, load_json, load_status, load_tasks, now, owned_hash, save_status, verify_ledger  # noqa: E402
from gate import print_result, run_gate  # noqa: E402

REQUIRED = ["scope", "spec_match", "tests_meaningful", "no_regression", "security", "report_accurate",
            "objective_alignment", "no_overfit"]


def parse_checks(raw: str) -> dict[str, bool]:
    out = {}
    for kv in filter(None, raw.split(",")):
        k, _, v = kv.partition("=")
        out[k.strip()] = v.strip() in ("1", "true", "yes", "pass")
    return out


def rework(st: dict[str, Any], tid: str, notes: str, by: str) -> str:
    s = st["tasks"][tid]
    s["rework"] += 1
    s["feedback"] = f"[{by}] {notes}"
    s["status"] = "blocked" if s["rework"] > MAX_REWORK else "in_progress"
    if s["status"] == "blocked":
        s["reason"] = f"exceeded {MAX_REWORK} reworks; escalate (coder-plus or human)"
    return s["status"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("id", nargs="?")
    ap.add_argument("--milestone")
    ap.add_argument("--by", choices=["auditor", "master"], required=True)
    ap.add_argument("--verdict", choices=["PASS", "FAIL", "REWORK"], required=True)
    ap.add_argument("--checks", default="")
    ap.add_argument("--notes", required=True)
    ap.add_argument("--evidence", default="")
    ap.add_argument("--model", default="unspecified")
    a = ap.parse_args()
    ok, d = verify_ledger()
    if not ok:
        print(f"REFUSING: {d}"); return 2
    if len(a.notes.strip()) < 15:
        print("notes must say what you actually checked (>= 15 chars)"); return 1
    if a.milestone:
        if a.by != "master" or not a.evidence:
            print("milestone approval: --by master with --evidence required"); return 1
        (AGENT / "milestones").mkdir(exist_ok=True)
        (AGENT / "milestones" / f"{a.milestone}.json").write_text(json.dumps(
            {"milestone": a.milestone, "verdict": a.verdict, "notes": a.notes, "evidence": a.evidence, "ts": now()}, indent=2) + "\n")
        print(f"milestone {a.milestone} {a.verdict} recorded"); return 0
    tasks, st = load_tasks(), load_status()
    if a.id not in tasks or a.id not in st["tasks"]:
        print("unknown task"); return 1
    t, s = tasks[a.id], st["tasks"][a.id]
    want = "submitted" if a.by == "auditor" else "audited"
    if s["status"] != want:
        print(f"{a.by} can only review tasks in status '{want}' (this one is '{s['status']}')"); return 1
    if owned_hash(t) != s.get("submitted_hash"):
        print("files changed after submit. Verdict refused; the coder must resubmit."); return 1
    record: dict[str, Any] = {"task": a.id, "by": a.by, "verdict": a.verdict, "notes": a.notes, "model": a.model,
                              "ts": now(), "content_hash": s["submitted_hash"]}
    if a.verdict == "PASS":
        if a.by == "auditor":
            checks = parse_checks(a.checks)
            missing = [k for k in REQUIRED if not checks.get(k)]
            if missing:
                print(f"PASS refused: checks not all 1: {missing}"); return 1
            record["checks"] = checks
            if not (AGENT / "gates" / f"{a.id}.json").exists() or not load_json(AGENT / "gates" / f"{a.id}.json", {}).get("ok"):
                print("PASS refused: no passing gate record"); return 1
        else:
            if not a.evidence.strip():
                print("master PASS needs --evidence (what you re-ran and saw)"); return 1
            res = run_gate(a.id, True)  # authoritative fresh gate
            print_result(res)
            if not res["ok"]:
                print("PASS refused: fresh gate failed"); return 1
            record["evidence"] = a.evidence
        s["status"] = "audited" if a.by == "auditor" else "approved"
        s["audited_hash" if a.by == "auditor" else "approved_hash"] = s["submitted_hash"]
    else:
        print(f"-> status now: {rework(st, a.id, a.notes, a.by)}")
    (AGENT / "audits").mkdir(exist_ok=True)
    (AGENT / "audits" / f"{a.id}.{a.by}.{s['rework']}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    save_status(st, f"{a.by}_{a.verdict.lower()}", a.id, actor=a.by)
    print(f"{a.by} {a.verdict} recorded for {a.id}; status={s['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
