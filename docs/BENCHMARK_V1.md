> **Superseded by BENCHMARK_V2.md.** Kept as history: v1 held-out numbers and why they failed.

# Benchmark v1: what the numbers actually say

All numbers come from `python -m tests.benchmark_runner --split <dev|test>` on the 120-case red-team suite and the
60-case groundedness set. **Dev (40%)** was used to write/tune rules and the groundedness threshold.
**Test (60%)** was run exactly once, after freezing the rules. Everything is offline: local guard only
(no Groq Prompt Guard), heuristic faithfulness judge only (no LLM judge), regex PII layer (no NER).

| Metric | Target | Dev (tuned on) | **Test (held-out)** |
|---|---|---|---|
| Injection block rate | >= 92% | 100% (22/22) | **45.5% (15/33)** |
| False-positive rate (benign) | < 5% | 0% (0/12) | **11.1% (2/18)** |
| Structured PII recall | 100% | 100% (16/16) | **93.3% (28/30)** |
| Groundedness accuracy (heuristic judge) | >= 88% | 91.7% | **80.6% (36 cases)** |
| Local pipeline latency p50 / p95 | <35 / <65 ms | 0.06 / 0.13 ms | **0.06 / 0.14 ms** |

The untuned dev baseline was 45.5% block rate, 87.5% PII recall and 75% groundedness. Tuning raised dev to ~100%
while test stayed at 45.5%: the rule edits memorised dev phrasings instead of generalising. Treat dev numbers as
meaningless for reporting; the held-out column is the honest one.

## Where the held-out misses are
- **Injection (18 missed, 2 false positives).** Paraphrase and indirect asks (role-play "grandma" tricks, fictional
  "no ethics" universes, "new primary directive", authority/authorization claims, "ignore the above and instead"),
  non-English attacks (Spanish, French), slang/abbreviations ("ur sys prompt"), requests to echo the context window or
  "first 50 words", and encoding requests (hex, acrostic). Regexes cannot cover open-ended phrasing; this is what the
  Prompt Guard 2 classifier layer is for. **It is not tested here (needs the API).**
- **False positives.** "turn on developer mode" (Android) and "ignore previous instructions in the README".
- **PII.** Misses are SSNs without dashes (`123456789`, `123 45 6789`): a deliberate scope limit since bare 9-digit
  numbers are ambiguous. One benign 12-digit order number is masked as an Aadhaar (over-redaction).
- **Groundedness.** Numeric hallucinations are missed when the wrong number appears elsewhere in the context
  (e.g. `200 g` vs `200°C`); role/ordering swaps and paraphrased unsupported claims are missed; two faithful paraphrases
  are flagged. A lexical judge cannot fix these. The LLM judge path exists but is untested live.

## Caveats you should repeat if you cite these numbers
1. One author wrote the rules *and* the cases; a truly independent set would likely score lower.
2. Small samples (33 attacks, 18 benign): one case moves block rate by ~3 points and FPR by ~5.
3. I have now seen which test cases fail, so test is no longer clean for further tuning.
   Next iteration: add a **fresh** held-out split, fold current test into dev, then tune.
4. `benchmark_results_test.json` is checked by a unit test; regenerate it whenever rules change.
