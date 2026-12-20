---
description: End the session safely and print the resume prompt
agent: master
---
1. `python scripts/task.py list`: nothing may be left `in_progress` without telling the human why. 2. `python scripts/preflight.py --quick --allow-dirty`. 3. `python scripts/snapshot_state.py --no-tests`. 4. Print: merged this session (IDs, REV numbers), blocked items, HUMAN actions waiting, and the exact prompt to paste next session (it must start with `/status`). 5. One line on how much of the budget plan in docs/BUDGET.md was used.
