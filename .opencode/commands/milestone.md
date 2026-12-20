---
description: Milestone review and close (usage: /milestone M1 0.6.0)
agent: master
---
Arguments: $ARGUMENTS (milestone id and target version). Verify with `python scripts/milestone.py status` that every task of the milestone is merged. Then: run the full test-suite; run `python scripts/preflight.py`; read docs/EXECUTION_PLAN.md for this milestone's checkpoint list and verify EACH checkpoint with a command or file you read; ask the auditor for a spot-check of the three riskiest merged tasks; compare the milestone's success indicators with reality. If everything holds, record `python scripts/audit_record.py --milestone <M> --by master --verdict PASS --evidence "..." --notes "..."` and tell the human to run (or run) `python scripts/milestone.py close <M> --version <X.Y.Z>`. If anything fails, list the failures and create task proposals; do not close.
