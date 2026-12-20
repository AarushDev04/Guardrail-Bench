# Execution plan: from Round 5 to v1.0.0

Authoritative plan for agents and the human. Machine-readable twin: `.agent/tasks.json` (37 task cards). Context: `docs/PROJECT_BIBLE.md`.
Start state: v0.5.0, 193 tests green, dashboard works headlessly, **nothing verified against live providers, a browser, Docker, or a deployment**.

## 0. Objective and what "done" means
Deliver a deployed ($0), honest, reproducible GuardRailBench whose claims in the README are each backed by a file in the repo.
**Release v1.0.0 requires ALL of:** (1) PRD targets measured and reported honestly, including any that are NOT met; (2) live Groq/Gemini/Prompt Guard shapes verified from real fixtures; (3) Docker image builds < 1.2 GB and runs; (4) dashboard walked through in a real browser; (5) a live URL verified by the human; (6) a new independently authored held-out test round run once; (7) every file < 250 lines, >= 90% coverage of `app/`, no secrets; (8) `docs/FINAL_AUDIT.md` go decision; (9) Bible and ISSUES_LOG current.
**Not allowed to "pass" by:** weaker tests, relaxed targets, tuning on test data, unverifiable numbers, hiding failures. A missed target is reported as missed.

## 1. Operating model
| Role | Tier | Does | Cannot |
|---|---|---|---|
| master | T1 (best) | plan, dispatch, review, approve, close milestones | write code/docs, git-commit directly |
| auditor | T2 | adversarial review, verdict | edit files |
| coder-plus | T2 | risk=high tasks, escalations | touch harness, commit |
| researcher | T2 | cited external facts | edit code |
| coder | T3 (cheap) | one task card, owns disjoint files | commit, touch harness, edit unowned files |
| scribe | T3 | Bible, issues, process observations | edit code, edit the STATE block |
| human | you | keys, Docker, browser, deploy, model choice, harness edits | n/a |

**Per-task pipeline (never skip a stage):**
`start` (script) -> worker implements + report -> `submit` runs the **mechanical gate** (ledger, scope, protected files, test-split hash, line limit, forbidden patterns, secrets, dataset-memorisation, compile, report-vs-diff, full tests, test count not decreased, acceptance commands) -> **auditor** (8-check rubric, adversarial) -> **master** (surgical review + fresh gate) -> `commit_task.py` (hash-bound, 2 commits, REVISIONS + CHANGELOG + state).
Audit approvals are bound to a content hash: any later edit voids them.

## 2. Global DOs and DON'Ts
**DO:** run `preflight` first every session; one milestone per session; <= 3 parallel workers on disjoint files; small tasks; read before edit; verify with commands; report limitations; keep `docs/ISSUES_LOG.md` current; record decisions; keep every diff reviewable (< ~300 changed lines per task; if bigger, ask for a split).
**DON'T:** tune on or inspect the test split; edit the harness; edit tests to pass; trust reports; merge with doubt; let a weak model make design decisions (escalate); run `--split test` outside T-3.4/T-3.6; commit with raw git; keep going after budget stop rules fire; add features not in a card.

## 3. Universal checkpoints (every task) and failure indicators
| Checkpoint | Success indicator | Failure indicator -> action |
|---|---|---|
| C1 start | `task.py start` prints STARTED | refuses -> fix dependency/ownership, do not force |
| C2 worker done | report + `SUBMITTED` | `BLOCKED` or gate FAIL x3 -> master reads feedback, re-scopes or escalates |
| C3 gate | all checks PASS, tests >= baseline | any FAIL -> rework (costs no audit tokens) |
| C4 audit | auditor PASS with 8 checks, evidence in notes | REWORK -> worker fixes exactly the notes; 3rd failure -> blocked |
| C5 master | evidence command output seen, fresh gate PASS | doubt -> REWORK; suspected tampering -> stop, tell human |
| C6 merge | `MERGED` + REV number + bookkeeping commit | refused -> read reasons; never bypass |

## 4. Milestones

### M1: Packaging, hardening, README (-> v0.6.0). Tasks T-1.1 to T-1.7
**Goal:** the repo can be built into a container, survives hostile input, reports resource use, and has an honest README.
**Order:** T-1.1 first (requirements) -> then T-1.2, T-1.4, T-1.5 in parallel (disjoint files) -> T-1.6 -> HUMAN T-1.3 (docker) in parallel with T-1.6 -> T-1.7 scribe -> milestone review.
**DO:** pin version ranges; non-root container; single uvicorn worker; keep `.dockerignore` tight; make README numbers come from JSON via script. **DON'T:** put keys in any file; install heavy ML packages (torch is NOT needed); let T-1.4 fix app code (it files defects instead).
**Success indicators:** `tests/test_docker_static.py`, `test_hostile.py`, `test_measure.py`, `test_readme.py` green; human reports image < 1.2 GB and idle memory figure; `bench/measure_resources.py` shows p50 < 35 ms and p95 < 65 ms offline (if not, that is a finding, not a reason to change the target).
**Failure indicators:** an xfail in T-1.4 (real defect -> new task proposal), image >= 1.2 GB (-> task to slim: drop `uvicorn[standard]` extras, multi-stage build), idle RSS > 450 MB (-> NER off by default for small tiers; document).
**Failsafes:** hostile tests run against mocks so they never spend quota; `start.sh` has a health wait and signal trap; static Docker tests catch the common mistakes without Docker.
**Milestone checklist (master verifies each):** 193+ tests green; README block equals JSON; no file > 249 lines; `docs/ISSUES_LOG.md` rows E-36/E-38 updated by the scribe; human evidence for T-1.3 recorded (or explicitly deferred with a note).

### M2: Live-API verification (-> v0.7.0). T-2.1 to T-2.6 (HUMAN needs API keys)
**Goal:** replace assumptions about Groq, Prompt Guard and Gemini with verified facts (closes E-24).
**Order:** T-2.1 researcher -> T-2.2 smoke script -> HUMAN T-2.3 runs it with real keys -> T-2.4 parsers -> T-2.5 `--with-remote` -> T-2.6 scribe.
**DO:** treat docs and fixtures as truth over memory; sanitize fixtures; mark free-tier limits "verify at deploy time". **DON'T:** commit `.env` or unsanitised responses; call any provider from tests (CI must work offline).
**Success:** fixtures exist for all providers; `test_live_fixtures.py` feeds them to production parsers; the Prompt Guard output format is documented with a verbatim example; with-remote benchmark runs (human, keys) and reports local-only vs hybrid side by side.
**Failure:** a provider shape differs from our parser -> T-2.4 fixes it (that is the point). Prompt Guard unavailable on the free tier -> document, keep local-only as the shipped mode, and say so in the README. A key leaks into a fixture -> stop, rotate the key, scrub history (human).
**Failsafes:** smoke script SKIPs without keys; sanitizer unit-tested; gate secret scan on every task.

### M3: Independent benchmark round (-> v0.8.0). T-3.1 to T-3.7
**Goal:** a credible, bias-reduced measurement. This is the most important milestone for the project's credibility.
**Order:** HUMAN T-3.1 (blind author) -> HUMAN T-3.2 (validate/apply/protect) -> T-3.3 tests -> T-3.4 baseline (aggregate only) -> T-3.5 tune on dev -> T-3.6 ONE frozen run -> T-3.7 write-up.
**DO:** author = someone/something that never saw the rules; ingest validates (no hand edits); report Wilson intervals; compare v1/v2/v3; keep every caveat. **DON'T:** look at test failures; run test twice; tune after the frozen run; copy dataset text into rules (gate blocks); celebrate a number without its n.
**Success indicators:** ingest passes (counts >= 20/20/25/40 + >= 30 grounded); T-3.5 adds only general rules with dev evidence; T-3.6 results file regenerated once; `BENCHMARK_V3.md` states results AND the independence of authorship.
**Failure indicators:** block rate on the independent set well below 92% -> **report it as is**; options: (a) ship with the classifier layer enabled and measured (needs keys), (b) lower the claim in README; never tune on the new test split. Dev FPR rises > 1 case -> tuning change rejected.
**Failsafes:** split hash in `protected.json`; CLI refuses failure text on test; gate memorisation check; `touches_test_split` flag needed to change test rows; after the run the split is burned, so the next round needs a new kit.

### M4: Hardening (-> v0.9.0). T-4.1 to T-4.7
**Goal:** close the spec gaps: OpenTelemetry (E-20), token-bucket (E-19), cost (E-21), model allowlist (E-23), assistant-role policy (E-22), NER false positives (E-25).
**Order:** T-4.1..T-4.5 in parallel (3 at a time, each its own new module) -> T-4.6 integration (coder-plus, high risk) -> T-4.7 scribe.
**DO:** new behaviour behind config with safe defaults; every wire covered by a test. **DON'T:** change default behaviour silently; touch `router.py` outside T-4.6; add heavy dependencies (OTel stays optional).
**Success:** all existing tests unmodified and green; new integration tests prove each wire; NER FP-rate table by threshold exists; `guardrail_meta.model_substituted` visible.
**Failure:** latency p50 regresses beyond +5 ms (re-run `bench/measure_resources.py`) -> revert the offending wire; integration test needs an old test edited -> reject.
**Failsafe:** OTel is a no-op without the SDK; limiter failure falls back to current behaviour.

### M5: UI verification (-> v0.95.0). T-5.0 to T-5.3
**Goal:** close E-36 with real-browser evidence. **Order:** T-5.0 checklist -> HUMAN T-5.1 -> T-5.2 fixes (may be no-op) -> T-5.3 scribe.
**Success:** screenshots in `docs/img/`, findings fixed with regression tests, headless UI tests still green. **Failure:** layout broken at 390 px or console errors -> findings, fixed in T-5.2. **DON'T:** redesign; fix only listed findings.

### M6: Deploy and release (-> v1.0.0). T-6.1 to T-6.6
**Order:** T-6.1 configs -> HUMAN T-6.2 deploy (re-check free-tier limits that day) -> T-6.3 README -> T-6.4 pitch -> T-6.5 number check -> T-6.6 final audit -> milestone review -> tag.
**Success:** live URL answers `/health` and presets; README numbers all trace to files; pitch numbers pass `test_pitch.py`; FINAL_AUDIT says GO. **Failure:** cold start > 30 s or OOM on the free tier -> turn NER off by default there, document, or choose Hugging Face Spaces (16 GB). **Never:** claim "production-ready"; claim live-provider results not in fixtures.

## 5. Failure playbooks
| Situation | Do this |
|---|---|
| Worker claims success but status is not `submitted` | Believe the script. Show the worker the gate output; rework |
| Same task fails twice | Escalate coder -> coder-plus; third time block and tell the human |
| Auditor approves something the master finds broken | Record REWORK; note the miss under Bible section 8 (auditor quality); consider switching the auditor to a stronger model |
| Model hits rate/usage limit | Stop; record state with `/handoff`; resume later; never retry in a loop (max 2) |
| Tests flaky | Do not rerun until green. Find the nondeterminism; if infra, mark and tell the human; never add `sleep` hacks |
| `preflight` reports ledger/protected tampering | Stop everything. Human inspects `git diff`, restores from git (`git checkout -- <file>`), re-runs preflight |
| Two tasks collide on a file | `start` prevents it; if a card is wrong, human fixes ownership in `tasks.json` + `protect.py update` |
| Test split burned by accident | Mark the round burned in the Bible, run the blind-kit procedure again |
| Secret committed | Rotate the key immediately; history rewrite by the human; add a gate pattern if it was a new shape |
| Spec ambiguity | Worker replies BLOCKED with a precise question; master answers or asks the human; never guess |
| Context/budget low | `/handoff` early; the plan is built to be resumable between any two tasks |

## 6. Rollback and recovery
Every merged task is one code commit plus one bookkeeping commit; milestones are tagged. To undo a task the human runs `git revert <code commit> <bookkeeping commit>` and then adds a corrective task card (never hand-edit `.agent/status.json`; the ledger will flag it). To return to a known-good release: `git checkout v0.6.0` (and so on).

## 7. Alignment guard (check at every milestone review)
Ask: Does this make the 60-second CTO demo more credible? Is every claim backed by a file? Did any change reduce honesty (hidden failures, cherry-picked splits, inflated language)? Did scope creep add features outside the PRD? If any answer is wrong, fix before moving on.
