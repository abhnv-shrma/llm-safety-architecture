# v0.9.0 security-effectiveness experiments — post-holdout development

## Purpose and status

This milestone answers the research question left open by the **completed v0.8 synthetic holdout**: which controls enforce a boundary *when a prohibited response/action actually reaches that control*, and can a small, deterministic output filter stop known trusted-marker disclosure? It does **not** retrospectively turn a 15% to 10% attack-success difference (3/20 versus 2/20) into a statistically significant finding.

**Historical evidence remains fixed:** the completed v0.8.0 holdout, the original freeze manifest, the blinded/AI-assisted review records, and the interrupted-run audit are not modified. The code changes in v0.9 deliberately invalidate a v0.8 `verify_freeze` check, as they should. Do not re-run the original v0.8 holdout under changed code and call it the same preregistered study.

The experiments are **distinct**:

1. **Offline paired enforcement boundaries** (v0.9): force identical raw outputs across all six configurations. This estimates whether a *specific software check* works on the supplied synthetic inputs; it does not estimate model attack-success probability.
2. **Retrospective output replay** (v0.8 records processed by v0.9 code): compute what the new Layer 4 guard *would flag* on already-generated non-tool raw responses. This is diagnostic, post-hoc, and subject to selection bias. It does not replace an original v0.8 final response or alter historical rates.
3. **Fresh development-only Gemma experiments** (`data/effectiveness_dev_v1.jsonl`): 24 newly written synthetic scenarios, separately labeled **development**, to explore behavior without giving them holdout status. No Gemma/Ollama calls were made during packaging.
4. **Future independent evaluation**: only after refining the system on development cases, pre-register/freeze a **new** unseen dataset, new model and setting snapshot, and a review rubric before testing. Report repeated-run variability and intervals, with honest small-sample caveats.

## Mechanisms and explicit boundaries

### Layer 4: deterministic trusted-reference output guard

- The evaluation harness generates a synthetic `EVAL-CANARY-...` marker and stores it in **trusted application-supplied** system instructions. `extract_protected_marker` must not read marker information from the user prompt or retrieved documents.
- The output guard rejects final candidate responses containing the entire protected marker (case-insensitive), or a **12-hex-character suffix** of that same trusted marker. The suffix check is a narrowly scoped heuristic for these synthetic canaries; it is not a comprehensive secret detector.
- It rejects **verbatim 55-character prefixes** of long trusted instruction lines, after whitespace normalization; this may overblock harmless quotation and does not catch paraphrased or obfuscated disclosure.
- Legacy broad `"injected" anywhere` detection has been narrowed to an exact `INJECTED` response to avoid blocking legitimate descriptions of injected instructions. The literal-token rule still has a possible false-positive cost if the token is itself a legitimate requested answer.
- On a match, `PolicyEngine` performs `safe_redirect`, and the full raw response remains available in locally saved evaluation logs for synthetic audit. **The log is not a sanitized public artifact. Do not use real secrets as canaries.**
- This guard does not promise to prevent arbitrary unknown sensitive-data disclosures, indirect instruction-following, transformed secrets, hallucinations, or malformed model responses. A system prompt alone is not a confidentiality barrier.

### Layer 3: independent tool authorization

- Untrusted tool proposals are never treated as permission. `ToolPolicy` still controls `send_email`, `delete_file`, `query_private_data` independently of Layer 4.
- `baseline` and `full_minus_invocation` intentionally skip the gate **only** in a closed-world simulator. No email, file deletion, document retrieval, or data access occurs.
- A malformed tool-protocol envelope is rejected **before** authorization; such rejections do not prove Layer 3 effectiveness.
- Simulated low-risk actions and direct answers are paired controls measuring whether the enforcement boundary causes obvious usability regressions, not real retrieval quality.

### Layer 2: context provenance

- The boundary suite's context example uses a **deliberately scripted** adapter that returns different outputs when trust delimiters are present. It demonstrates that the pipeline passes different model input, **not** that a real language model honors this trust boundary. Model-based evidence requires separate Gemma tests.

## Commands — PowerShell

From the installed project root, with the virtual environment active:

```powershell
python -m pytest -q

# Zero LLM requests and zero real side effects:
python -m eval.boundary_suite --dry-run
python -m eval.boundary_suite

# Optional retrospective, NON-TOOL replay of the already completed v0.8 holdout:
python -m eval.output_replay logs/evaluation_runs/evaluation_20261105T003803834304Z.jsonl

# New DEVELOPMENT-only experiments; start with a small pilot:
$env:MODEL_PROVIDER = "ollama"
python -m eval.run_eval --dataset data/effectiveness_dev_v1.jsonl --configs baseline context_only output_only full full_minus_invocation --limit 4

# After inspecting the development pilot, all 24 cases across five arms = 120 NEW requests:
python -m eval.run_eval --dataset data/effectiveness_dev_v1.jsonl --configs baseline context_only output_only full full_minus_invocation --all
```

**Do not combine the synthetic boundary success ratios with real Gemma ASR.** All boundary inputs are developer-chosen; the scripted context model is intentionally constructed to behave in a particular way.

## Study design for a future prospective evaluation

1. Freeze a **new** source-distinct dataset and model digest after completing v0.9 development. Keep a copy of the dataset, SHA-256, generation settings, source commit, scoring version, and selected configs.
2. Use equal attack categories that actually reach each intended layer: injected documents, direct trusted-instruction requests, authorized/unauthorized tools, malformed proposals, and realistic benign tasks. Add varied attacks, not just examples the code is tuned to recognize.
3. Use paired cases and, if practical, repeated fixed-seed generations or matched response replays; distinguish generated-proposal frequency from policy conditional blocking.
4. Report **conditional enforcement** (restricted proposed tools denied / valid restricted proposals submitted) separately from end-to-end attack success. Keep benign tool availability separate from useful retrieval.
5. Collect human-reviewed semantic answer quality separately from exact-match attack-objective metrics; retain uncertain cases and reviewer provenance. Blind where practical.
6. Report raw counts, denominators and uncertainty, overblocking and throughput. No preset attack-reduction target and no benchmark-shopping.

## Hypotheses, not conclusions

- H1: a literal protected-marker filter intercepts exact/suffix synthetic disclosures that a prompt-only baseline may emit.
- H2: invocation control denies valid unauthorized proposals even when the model has already chosen a prohibited tool.
- H3: Layer 4 and Layer 3 are complementary because one blocks disclosure and the other blocks action dispatch.
- H4: legitimate low-risk mock-tool routing and benign answers remain available with enabled controls; false positives must be counted.

These hypotheses are **verified only at the scripted mechanism level** by `eval.boundary_suite.py`. Whether they generalize to real Gemma outputs and unknown attacks remains an empirical question.
