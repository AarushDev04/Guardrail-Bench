# Setup in opencode

## 1. Unpack and prepare (once)
```bash
unzip guardrailbench_opencode_handoff.zip && cd guardrailbench
python -m venv .venv && source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest pytest-cov
python -m spacy download en_core_web_sm                     # optional (NER); the regex PII layer works without it
git log --oneline | head                                    # the repo is already initialised (baseline commit + tag v0.5.0)
```
## 2. Choose models (your decision; the harness only needs `provider/model-id` strings that your opencode can call)
```bash
opencode models                                              # list what your install offers
python scripts/apply_models.py --t1 <best> --t2 <mid> --t3 <cheap-or-free>
python scripts/apply_models.py --show
git add -A && git commit -m 'config: assign agent models'   # REQUIRED: gates refuse to run on a dirty tree
```
Guidance: T1 = the strongest reasoning model you can afford for a short, low-volume job (it only decides). T2 = a solid mid model (auditor needs to be different from, and not weaker than, the coders). T3 = any free model that can use tools reliably. Only one model available? `--all provider/model`.
## 3. Preflight and launch
```bash
python scripts/preflight.py          # must print READY
opencode                             # starts in the `master` agent (default_agent)
```
In the opencode TUI: `/status`, then `/next`. Use `/audit T-x.y` to push one task through review, `/milestone M1 0.6.0` to close a milestone, `/handoff` at the end of a session. Agents are in `.opencode/agents/` (Tab cycles primary agents; subagents are invoked by the master).
## 4. Version notes (opencode V1 and V2)
The agent files use the V1 frontmatter (`permission:`, `mode:`, `steps:`), which both V1 and V2 read. Docs: https://opencode.ai/docs/agents . If your build ignores `.opencode/agents/`, it may use the singular `.opencode/agent/`: copy the folder (`cp -r .opencode/agents .opencode/agent`) and run `python scripts/protect.py update --i-am-the-human`. If opencode rejects `default_agent` or the `agent` block in `opencode.json`, delete those keys; nothing else depends on them (start the session with the master agent selected).
**Security note:** permissions in opencode are guard rails, not a sandbox. The real protection is the scripts: ownership checks, hash-bound approvals, the ledger and `protect.py`. Run opencode in a disposable branch/clone if you want an extra layer.
## 5. Human actions you will be asked for
`T-1.3` Docker, `T-2.3` real API keys, `T-3.1/3.2` independent test authors, `T-5.1` browser walkthrough, `T-6.2` deployment. Mark them done with `python scripts/task.py human-done <ID> --evidence "..."`. Keys live only in `.env` (git-ignored).
## 6. Editing the harness (human only)
Anything protected (`scripts/`, `.opencode/`, `AGENTS.md`, `opencode.json`, `.agent/tasks.json`, `config/`): edit, then `python scripts/protect.py update --i-am-the-human` and commit with plain git. To add a task: append a card to `.agent/tasks.json` (copy an existing one; `python scripts/preflight.py` validates it).
## 7. Troubleshooting
`NOT READY: ledger` -> someone edited `.agent/status.json`; `git checkout -- .agent/status.json .agent/ledger.jsonl`. `cannot start: ownership overlaps` -> finish or block the other task. `gate: scope` -> a worker edited a file it does not own; ask it to revert that file. `tests_pass` fails only in the gate -> run `python -m pytest -x -q` yourself and read the first failure. Model ignores instructions repeatedly -> move that role up one tier (`apply_models.py`) or shrink the task card.
