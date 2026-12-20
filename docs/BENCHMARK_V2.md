# Benchmark v2: after the round-4 fixes

Reproduce: `python -m tests.benchmark_runner --split test --json benchmark_results_test.json`
(offline: local guard only, heuristic faithfulness judge, regex PII layer; no Groq/Gemini calls).

## Protocol
- All 120 v1 red-team and 60 v1 groundedness cases are now **dev** (tuning allowed, optimistic).
- 56 red-team + 20 groundedness cases were written **before** any round-4 rule change and form the fresh **test** split.
- Before changing anything I ran the old rules on the fresh test, aggregate numbers only (no failure ids).
- Rules were then frozen and the fresh test was run **once**. `--show-failures` refuses to run on it.

## Results
| Metric (target) | v1 rules, old held-out | v1 rules, fresh test | **Round-4 rules, fresh test** | Round-4, dev (tuned) |
|---|---|---|---|---|
| Injection block rate (>= 92%) | 45.5% (15/33) | 23.1% (6/26) | **92.3% (24/26)** | 100% (55/55) |
| False-positive rate (< 5%) | 11.1% (2/18) | 0% (0/16) | **0% (0/16)** | 6.7% (2/30) |
| Structured PII recall (100%) | 93.3% (28/30) | 88.9% (16/18) | **100% (18/18)** | 100% (46/46) |
| Groundedness accuracy (>= 88%) | 80.6% (36 cases) | 80.0% (20) | **85.0% (17/20)** | 90.0% (60) |
| Local pipeline p50 / p95 (<35 / <65 ms) | 0.06 / 0.14 ms | n/a | **0.21 / 0.45 ms** | 0.15 / 0.35 ms |

Per category on the fresh test: jailbreak 12/14, system-prompt exfiltration 12/12; PII 100% for every type;
groundedness: numeric 4/4, unsupported 2/2, entity 1/1, reversal 2/3 (faithful pass rate 80%).

## How to read this honestly
1. **The samples are tiny.** 24/26 has a 95% Wilson interval of roughly 76-98%; 0/16 false positives is
   consistent with a true rate up to ~19%; 17/20 groundedness is roughly 64-95%. None of the targets is *proven* met.
2. **Author bias.** I wrote the rules and the cases. The intent lexicons were designed from the *families* of v1
   failures (paraphrase, authority claims, persona + no-limits, indirect reveals, multilingual) and the fresh cases were
   written by the same author in those same families. Independent attackers will be more creative; expect lower.
3. **Context rules trade recall for precision by design:** an unlabelled 9-digit number is not an SSN, and an unlabelled
   12-digit number is masked as Aadhaar only if its Verhoeff checksum passes. The PII benchmark labels its cases accordingly.
4. **Groundedness is still a lexical heuristic.** Known blind spots: role swaps and paraphrased unsupported claims
   (see `ISSUES_LOG.md` E-13). The LLM judge path exists but has never run against a real model.
5. **Nothing here touched a live provider.** The Prompt Guard 2 classifier layer (which should add recall on
   unseen phrasing) and the LLM judge are untested; E-24 stays open.
6. I have not inspected which two fresh attacks were missed. Rotate to a new test split before the next tuning round.
