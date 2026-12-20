"""Assign models to agent tiers (HUMAN tool). Writes `model:` into .opencode/agents/*.md and config/models.lock.json.

  python scripts/apply_models.py --t1 provider/best --t2 provider/mid --t3 provider/cheap
  python scripts/apply_models.py --all provider/only-model      # if you only have one model
  python scripts/apply_models.py --show
T1: master | T2: auditor, coder-plus, researcher | T3: coder, scribe
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import REPO  # noqa: E402

TIERS = {"master": "t1", "auditor": "t2", "coder-plus": "t2", "researcher": "t2", "coder": "t3", "scribe": "t3"}
AGENTS = REPO / ".opencode" / "agents"
PLACEHOLDER = "REPLACE_ME/model-id"


def current() -> dict[str, str]:
    out = {}
    for name in TIERS:
        m = re.search(r"^model:\s*(\S+)", (AGENTS / f"{name}.md").read_text(encoding="utf-8"), re.M)
        out[name] = m.group(1) if m else "(none)"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    for k in ("t1", "t2", "t3", "all"):
        ap.add_argument(f"--{k}")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.show:
        print(json.dumps(current(), indent=2)); return 0
    chosen = {"t1": a.t1 or a.all, "t2": a.t2 or a.all, "t3": a.t3 or a.all}
    if not all(chosen.values()):
        print("give --t1 --t2 --t3 (or --all)"); return 1
    bad = [v for v in chosen.values() if not re.fullmatch(r"[\w.\-]+/[\w.\-:@#]+", v) or v == PLACEHOLDER]
    if bad:
        print(f"model ids must look like provider/model-id: {bad}"); return 1
    for name, tier in TIERS.items():
        p = AGENTS / f"{name}.md"
        text = p.read_text(encoding="utf-8")
        text = re.sub(r"^model:.*$", f"model: {chosen[tier]}", text, count=1, flags=re.M)
        p.write_text(text, encoding="utf-8")
    (REPO / "config").mkdir(exist_ok=True)
    (REPO / "config" / "models.lock.json").write_text(json.dumps({"tiers": chosen, "agents": current()}, indent=2) + "\n")
    import protect
    protect.write()
    print("models applied and protected.json refreshed:\n" + json.dumps(current(), indent=2))
    print("\nNEXT (required): commit this configuration, otherwise every gate will refuse to run on a dirty tree:\n"
          "  git add -A && git commit -m 'config: assign agent models'")
    if len(set(chosen.values())) == 1:
        print("WARNING: one model for every tier. Auditor independence is weaker; keep gates strict and review more yourself.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
