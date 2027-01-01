# AGENTS.md: rules every agent follows (read fully before acting)

**Project:** GuardRailBench, an OpenAI-compatible LLM firewall proxy (PII masking, prompt-injection blocking, faithfulness evals, telemetry, Streamlit demo).
**Why it exists:** a credible, honest, $0 portfolio piece. Honesty of numbers matters more than impressive numbers.
Full context: `docs/PROJECT_BIBLE.md` (read §1, §4, §13 once; do not paste it into replies). Plan: `docs/EXECUTION_PLAN.md`. Open problems: `docs/ISSUES_LOG.md`.

## The 12 laws
1. **Work only from a task card.** `python scripts/task.py show <ID>`. No card, no work. Change ONLY files listed in the card's `owns`.
2. **Never trust, verify.** A claim ("tests pass", "done") counts only if you saw the command output yourself. Paste real output tails in your report.
3. **Read before you edit.** Never edit a file you have not read in this session. Never invent function names, imports or APIs: grep first.
4. **No git writes.** Subagents must never run git writes (`commit`, `add`, `push`, `reset`, `checkout`, `stash`, `tag`, `merge`, `rebase`, `clean`, or any other repo/history-mutating git command) directly or indirectly: never run git writes through `python`, `python -c`, `subprocess`, `os.system`, scripts, aliases or any other wrapper. Only the master agent (via `scripts/commit_task.py` or under the Owner delegation below) commits.
5. **Never weaken tests.** Do not delete, skip, loosen or rewrite existing tests to make them pass. If a test seems wrong, say so in your report and stop.
6. **Never touch the harness:** `scripts/`, `.opencode/`, `AGENTS.md`, `opencode.json`, `.agent/tasks.json`, `.agent/status.json`, `config/`. They are protected and tamper-evident.
7. **Never touch the held-out test split** (`split == "test"` rows in `data/*.jsonl`) and never look at failing TEST cases. Tuning uses `--split dev` only. Running `--split test` is allowed only when a task card says so.
8. **No placeholders:** no TODO/FIXME/stub/`pass`-only functions, no commented-out code, no fake data presented as real.
9. **Limits:** every Python file < 250 lines; type hints and a docstring on every function; no `eval/exec/shell=True/verify=False`; no bare `except:`.
10. **Secrets:** never write, print or log API keys. Config comes from environment variables. `.env` is never committed.
11. **No invented numbers.** Every metric you write comes from a results file or a command you ran. Otherwise write `UNVERIFIED`.
12. **When stuck, stop.** If the spec is ambiguous, impossible, or needs a decision, reply `BLOCKED <ID>: <precise question>` instead of guessing. Do not loop more than 3 times on the same failure.

## Repo map
`app/` API and guardrail logic | `ui/` Streamlit dashboard | `data/` datasets (`sources_*.py` hand-written, `*.jsonl` generated, `rounds/` later rounds) | `tests/` pytest suite + `benchmark_runner.py` | `bench/` measurement tools | `scripts/` workflow harness (protected) | `docs/` documentation | `.agent/` task state, reports, audits (script-managed)

## Commands you may use
`python -m pytest -q` | `python -m pytest <file> -q` | `python scripts/task.py show|submit <ID>` | `python scripts/gate.py <ID> --skip-tests` (fast self-check) | `python -m tests.benchmark_runner --split dev [--show-failures]` | `python -m py_compile <file>` | `git status|diff|log|show`

## Definition of done (for a coder)
Report written (`.agent/report_template.md`, saved as `.agent/reports/<ID>.md`) AND `python scripts/task.py submit <ID>` printed `SUBMITTED`. Nothing else counts as done.

## Escalation ladder
coder -> (2 failed reworks) -> coder-plus -> (2 failed reworks) -> human. Security, benchmark and parser tasks are `risk: high`: they go to coder-plus and get a deep master review.

## Style
Match the surrounding code. Small functions. Explicit over clever. Docstrings state behaviour, not history. Comments explain *why*.


## Owner delegation (Aarush, 31 Dec 2026)
This section overrides earlier rules that reserve git writes, harness edits
or HUMAN cards for the owner. It applies to the master agent only.

Allowed without asking: git add (named files), commit, tag, push;
edits to harness files and tasks.json; protect.py update --i-am-the-human
(as the owner's delegate); Docker, browser automation and deploy commands.

Always:
1. Log each delegated action in docs/DELEGATION_LOG.md (date, command,
   reason, result) and commit the entry.
2. Label results AGENT-RUN. Never describe them as human-verified.
3. Never weaken a test, gate or threshold to get a pass, never edit the
   ledger or an audit by hand, never record another agent's verdict.
4. Never read, print or commit .env or any key.
5. Never force-push, reset --hard, or delete untracked work.
6. Never read the test split outside the cards that allow it.
Stop and ask only for: credentials, spending money, destructive actions,
or a change to a benchmark target.
