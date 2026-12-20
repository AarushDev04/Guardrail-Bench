# START HERE (opencode handoff)

1. `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt pytest pytest-cov && python -m spacy download en_core_web_sm`
2. Pick models: `python scripts/apply_models.py --t1 <best> --t2 <mid> --t3 <cheap>` then `git add -A && git commit -m "config: assign agent models"`
3. `python scripts/preflight.py` must say READY.
4. Run `opencode` in this folder (it opens in the **master** agent) and type `/status`, then `/next`.

Read once: `docs/OPENCODE_SETUP.md` (details), `docs/EXECUTION_PLAN.md` (milestones, checks), `docs/BUDGET.md` (how not to burn your limits), `docs/PROJECT_BIBLE.md` (everything about the project; agents keep it current).
One milestone per session. Human steps (Docker, API keys, independent test authors, browser check, deploy) are tasks marked HUMAN: the master will tell you when one is waiting.

## First message to paste if `/status` is not available in your opencode version
> You are the master agent. Follow `.opencode/agents/master.md`. Run `python scripts/preflight.py --quick`, then `python scripts/task.py ready`, and propose this session's plan in 6 lines before dispatching anything.
