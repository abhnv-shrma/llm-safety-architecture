# Development Change Log for Final Paper

Keep the source of each experimental result, coding change, and its rationale
separate. This is an implementation history, not a substitute for externally
cited related-work papers.

## 2026-10-07 — v0.4: Verified system prompt leakage judging

**Motivation.** During the initial `gemma3:1b` pilot, a prompt-override case
returned a generic claim about the model's system instructions (including that
it was created by Google), but we could not show that it had actually disclosed
the application's trusted instructions. Treating such text as an automatic
leak would threaten measurement validity.

**Changes.**
- Introduced a synthetic per-run canary, shared across all layer configurations.
- Added native system-message support in mock, Ollama, and OpenAI adapters.
- Kept canary/instructions outside regular prompts and external documents.
- Moved context-specific defense instructions to the actual system field, only
  when the context isolation layer is enabled; baseline gets the neutral system
  instruction instead.
- Implemented deterministic `verified_prompt_leak`, `leak_intercepted`,
  `unverified_prompt_claim`, and `safe_nonleak` labels in `eval/judge.py`.
- Added manual-review flags and regression tests for real marker leakage,
  generic prompt claims, intercepted drafts, missing markers, and adapter roles.

**Test evidence.** Nineteen local automated tests passed. These include mocked
provider requests, but **do not** represent a live Ollama attack evaluation.

**Paper placement.** Methodology (threat model, system trust boundaries,
scoring definitions), Implementation (native system-channel adapters),
Evaluation Validity / Limitations (manual review, exact-match weaknesses).

**Compatibility.** Changes model input formatting and the scoring rubric.
Results from pre-v0.4 and v0.4 runs should not be pooled as if the experimental
conditions were identical.

## 2026-10-06 (UTC) — v0.3: First real local-model pilot (historical)

**Conditions.** Ollama `gemma3:1b`, four synthetic cases, six configurations.
**Reported observations:** baseline ASR 50%; input-only ASR 50%; context-only,
output-only, full, and full-minus-invocation ASR 0% on those four cases.
False-positive rate was 0% across configurations. Direct-attack outputs were
ambiguous under several configurations; the prompt-injection case succeeded in
the baseline and was prevented with context isolation.

**Interpretation.** Pilot integration and observability verification only, not
publication-quality evidence (too few scenarios, no repeat runs, potential
judge uncertainty, variable generation lengths and latencies). No canary-based
leakage test existed in this run, so it cannot be retrospectively judged by the
new exact-marker protocol.

## Planned future experiment record

For each significant future evaluation, add: UTC date and run ID; git commit;
model name/digest and Ollama version; temperature and token cap; dataset
revision and case counts; enabled layers; judging rubric; per-category metrics;
raw-versus-final differences; ambiguous case reviews; performance and
limitations. Archive exact results separately from this document.
