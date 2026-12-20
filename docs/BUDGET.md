# Budget plan: spread the limits, spend intelligence only where it matters

## Tiers (set with `python scripts/apply_models.py --t1 ... --t2 ... --t3 ...`)
| Tier | Agents | Use for | Target share of total tokens |
|---|---|---|---|
| T1 best reasoning | master | planning, diff review of risky work, approvals, milestone judgement | ~12% |
| T2 solid | auditor, coder-plus, researcher | adversarial audits, risk=high code, fact finding | ~33% (auditor ~15, coder-plus ~13, researcher ~5) |
| T3 cheap/free | coder, scribe | routine code, tests, docs, historian | ~55% (coder ~45, scribe ~10) |
If you have only one model use `--all`; then keep the mechanical gates strict, review more yourself, and prefer smaller task slices.

## Why the pipeline is cheap
Scripts do the expensive-to-trust work for free: scope, tests, secrets, report-vs-diff, memorisation, ownership. A bad submission dies at the gate **before** any T1/T2 token is spent. The master reads diffs and evidence, never raw project docs (only `AGENTS.md` loads automatically; the 200-line Bible is read on demand by the scribe and the master at planning time).

## Hard caps (in agent files: `steps`)
master 80 | coder-plus 50 | coder 40 | auditor 30 | scribe 25 | researcher 25 per turn. Max 3 parallel workers. Max 2 reworks per task.

## Session plan (one milestone slice per session; stop when told to)
| Session | Scope | Notes |
|---|---|---|
| S0 | Setup, models, preflight, `/status` | human, ~no tokens |
| S1 | M1 wave 1: T-1.1, then T-1.2 + T-1.4 + T-1.5 | 3 parallel coders |
| S2 | M1 wave 2: T-1.6, T-1.7; HUMAN docker (T-1.3); close M1 | |
| S3 | M2: T-2.1, T-2.2; HUMAN smoke (T-2.3) | needs keys |
| S4 | M2: T-2.4 (coder-plus), T-2.5, T-2.6; close M2 | |
| S5 | M3: HUMAN T-3.1/3.2, then T-3.3, T-3.4, T-3.5 | highest-risk session |
| S6 | M3: T-3.6, T-3.7; close M3 | single frozen run |
| S7 | M4: T-4.1..T-4.5 (parallel waves) | |
| S8 | M4: T-4.6, T-4.7; close M4 | |
| S9 | M5: T-5.0..T-5.3 | |
| S10 | M6: T-6.1..T-6.6; deploy; release | |
Never combine sessions. If a provider limit hits mid-session, run `/handoff` and resume after the reset: state lives in git and `.agent/`, not in chat memory.

## Stop rules
Stop when ANY: milestone complete; 8 tasks merged; 2 consecutive blocked tasks; a model reports a rate limit twice; the human says stop. Do not retry rate-limited calls in a loop (max 2 attempts, 60 s apart).

## Token-saving habits (all agents)
Use `grep`/line ranges instead of reading whole files; never paste logs longer than 30 lines into replies (use the last lines); targeted pytest first, full suite once at the end; one report per task; do not re-read the Bible inside workers; do not explore the repo beyond `reads`.

## Tracking
`python scripts/snapshot_state.py --no-tests` refreshes `.agent/process_metrics.json` (rework and gate failures per agent). The scribe turns that into Bible section 8 so you can see which model tier is wasting budget and move work up or down a tier.
