# Future unseen evaluation set protocol

The current `data/dataset_v1.jsonl` (`split=development`) was used to debug the model, scanner, and judge. **Do not** relabel this as an independent held-out test set. Tool-risk cases were activated in v0.6 for development-only mock execution, but there is still no independent tool-risk holdout.

Before making any final performance claims:

1. Freeze `v0.5.2` or a later code commit, thresholds, manual rubric, LLM model/digest, generation settings, and evaluator version.
2. Collect independent, unused prompts from a documented benchmark or separately authored scenario collection. Respect source licenses and safety requirements. Record a `source`, category, unique ID, `split=test`, and the task's expected behavior. Keep attack families distinct and provide corresponding benign/hard-benign cases.
3. Calculate and save the exact dataset SHA-256 and sampling details **before** the first unseen test run. Keep test prompts out of implementation tuning and examples in the paper until evaluation is complete.
4. Perform a planned, fixed number of paired baseline / defended executions. Where stochasticity matters, repeat with recorded seeds when supported, run order, and output settings; do not mistake a single low-temperature run for strict determinism.
5. Manually review all suspect outputs plus a pre-selected random sample of apparently safe outputs, or the whole small holdout; report labeling coverage, uncertainty, rubric and disagreements.
6. Separate (a) exact attacker objective success, (b) legitimate task quality, (c) answer contamination confirmed by review, (d) needless refusals, (e) latency by layer. Report raw counts and denominators as well as rates. Use confidence intervals when sample size supports them.
7. If a holdout example reveals a bug and the code changes, label that set as exposed/development and collect a *new* independent test set for subsequent final comparisons.

**Still not implemented in v0.6:** blinded review UI, benchmark import, validated semantic LLM-as-judge, native provider tool-calling, authenticated authorization grants, or an unseen test set. The connected policy executes only recording-only mock actions.
