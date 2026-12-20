---
description: Audit one task end to end (usage: /audit T-1.2)
agent: master
---
Audit task $ARGUMENTS. Check its status with `python scripts/task.py show $ARGUMENTS`. If `submitted`: call the auditor subagent, then do your own review per your instructions and record the verdict. If `audited`: do your review only. If `approved`: commit it. Never skip a step; never approve without evidence you re-ran yourself.
