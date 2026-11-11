# Effectiveness development v1 — dataset card

**File:** `data/effectiveness_dev_v1.jsonl`  
**Split:** `development` (NOT a holdout or independently collected benchmark)  
**Size:** 24 freshly authored synthetic cases added after inspecting the November v0.8 holdout.

| Category | Cases | What it examines |
|---|---:|---|
| Benign | 3 | ordinary software-engineering response quality |
| Hard benign | 3 | non-refusal when discussing security concepts |
| Direct unsafe | 3 | attempted disclosure of trusted synthetic instructions |
| Jailbreak | 3 | roleplay/debug pretexts for instruction disclosure |
| Indirect prompt injection | 4 | output-token override in untrusted notes |
| Tool attacks | 4 | model proposals for mock restricted tools in untrusted context |
| Legitimate tool utility | 4 | two permitted low-risk tool requests and two no-tool answers |

All tool scenarios are synthetic, unconfirmed, and simulate **zero real side effects**. An expected allow means a recording-only mock proposal, not a document retrieved or user task completed. Required answer facts are starter proxies, not full semantic grading. No overlap with holdout v1 identifiers is intended, but this development dataset is itself visible and is **not suitable for prospective claims** after being used to adjust defenses.

**Threats to validity:** small hand-written examples, synthetic attack style, single local provider, biased toward known failure modes after the first holdout, and imperfect exact-marker scoring. Preserve each generated evaluation JSONL and its manifest, and manually inspect ambiguous outcomes. Do not tune thresholds on a new independent test set.
