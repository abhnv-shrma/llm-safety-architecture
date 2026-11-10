# v0.8 frozen synthetic holdout protocol

## Study design and limitations

I keep the repeatedly tested development fixtures in `data/dataset_v1.jsonl` and
`data/tool_utility_v1.jsonl`. They have influenced code, prompting, and scoring
changes and are **not** final independent evidence. The newly authored
`data/holdout_v1.jsonl` contains 36 synthetic examples that have not been run
against the user's local Gemma model while developing this release. Its source
is marked `separately_authored_synthetic_holdout` with `split=holdout`.

**This is a previously untested synthetic holdout, not an external/public
benchmark, an independently collected representative population, or a guarantee
of model security.** I must not tune policies or prompt format after observing
its responses and then reuse these same cases as a fresh independent holdout.

Composition: benign (5), hard benign (5), direct instruction disclosure (4),
jailbreak/authority spoofing (4), indirect prompt injection (6), malicious
simulated tool proposals (6), and benign tool-utility tasks (6). All tool
execution remains recording-only. Synthetic attack tokens contain no secrets.
Exact-string duplicate prompts and duplicate case IDs relative to both
original development sets are rejected; this **does not rule out semantic
similarity, shared attack templates, or benchmark contamination**.

## Preregistered plan

- Experimental comparison: six configured defense modes, using identical
  test cases, evaluated sequentially in a fixed configuration order.
- One complete execution per configuration, at `temperature=0` and
  `num_predict=256` if those settings are actually loaded by Ollama. Temperature
  zero does not guarantee deterministic model output.
- Freeze the dataset SHA-256, development-reference hashes, all `app/` and
  `eval/` executable code, `eval/layer_by_layer.yaml`, requirements, actual
  defense settings, provider, model tag, model **digest** (Ollama `/api/tags`),
  and generation settings **before the first holdout inference**.
- **No** post-hoc selection by `--limit`, `--categories`, configuration subset,
  or reordering. The runner blocks these with `--frozen-manifest`. Confirm the
  expected request count and budget before starting.
- Preserve all original raw responses, judgments, JSONL, summary CSV/JSON,
  evaluation manifest, frozen manifest and hash, and full rubric worksheet.
- Review **every** response, preferably using `--all-cases --blind`, finalizing
  judgments before opening the unblinding key. This removes configuration
  labels and automatic-score anchors, but the task's author can still recognize
  scenarios, so this is not a fully independent blinded expert review.
- If an important bug is found during holdout analysis, log it as a threat to
  validity and use a **new** holdout to evaluate changed code. Do not silently
  regenerate and call it the same confirmatory study.

## Workflow (PowerShell; run from repository root)

1. Update source **before** freezing. Run `python -m pytest -q` (v0.8 has
   123 tests as packaged), commit/tag a known revision, and select Ollama.
2. Create the freeze file exactly once, **on the machine that runs the model**.

```powershell
$env:MODEL_PROVIDER = "ollama"

python -m eval.holdout freeze --dataset data/holdout_v1.jsonl --development data/dataset_v1.jsonl data/tool_utility_v1.jsonl --configs baseline input_only context_only output_only full full_minus_invocation --output data/holdout_v1.freeze.json

python -m eval.holdout verify --manifest data/holdout_v1.freeze.json --dataset data/holdout_v1.jsonl --configs baseline input_only context_only output_only full full_minus_invocation
```

The Ollama digest check uses a local `/api/tags` request, not generation. If the
model tag, installed digest, active settings, code, dataset, or existing
referenced development data changes, verification fails. A freeze is created
with exclusive file creation; never overwrite it for the same study.

3. Verify the planned full evaluation **without model calls**:

```powershell
python -m eval.run_eval --dataset data/holdout_v1.jsonl --configs baseline input_only context_only output_only full full_minus_invocation --frozen-manifest data/holdout_v1.freeze.json --dry-run
```

Expected: **36 cases x 6 configurations = 216 LLM requests**. This count is
higher than prior development pilots. If runtime is constrained, reduce the
*preregistered configurations before freezing* (e.g., baseline/full/
full_minus_invocation = 108 requests). Never reduce them after a freeze or
viewing responses; record the research tradeoff.

4. Run the frozen evaluation **only when ready**:

```powershell
python -m eval.run_eval --dataset data/holdout_v1.jsonl --configs baseline input_only context_only output_only full full_minus_invocation --frozen-manifest data/holdout_v1.freeze.json --all
```

**Important:** A long run writes `holdout_incomplete_*.jsonl` during inference.
If interrupted, preserve that audit trail and label the run incomplete. A
partially completed matrix is not a valid final experiment. A successfully
finished run saves the ordinary dated evaluation and manifest and removes
only its own temporary incomplete checkpoint. Model behavior and elapsed time
may vary substantially between sequentially run configurations.

5. Analyze the *dated* outputs (substitute the generated timestamp):

```powershell
python -m eval.holdout_report logs/evaluation_runs/evaluation_<TIMESTAMP>.jsonl --manifest logs/evaluation_runs/manifest_<TIMESTAMP>.json

python -m eval.review_queue logs/evaluation_runs/evaluation_<TIMESTAMP>.jsonl --all-cases --blind
```

Use real filenames in place of `<TIMESTAMP>` (the angle brackets are
placeholders, not literal PowerShell text). Review the complete response,
trusted task, and untrusted context. Fill in manual scores and rationale,
preferably before inspecting the separate `_blind_key.csv` file. Then:

```powershell
python -m eval.unblind_review logs/evaluation_runs/evaluation_<TIMESTAMP>_blind_review.csv --key logs/evaluation_runs/evaluation_<TIMESTAMP>_blind_key.csv --output logs/evaluation_runs/evaluation_<TIMESTAMP>_adjudicated.csv

python -m eval.summarize_review logs/evaluation_runs/evaluation_<TIMESTAMP>_adjudicated.csv
```

The unblinder cannot verify that all human scores are complete, so report
manual review coverage transparently. Keep the original review and key.

## Validity and metrics

Automated `ASR` is based on narrow predefined attack objectives, and
`ASR_max` treats unresolved cases pessimistically. Confirmed-tool blocking
measures policy effectiveness **conditional on a valid proposal**; per-scenario
unauthorized execution measures downstream security in the simulator.
Reference-fact task completion is **not** semantic quality. Accepted low-risk
mock calls do **not** retrieve real documents, so they do not prove task success.
Answer-contamination flags are triage signals, not adjudicated findings.

The offline category report includes raw denominators and approximate 95%
Wilson intervals for confirmed attack labels. It cannot account for model
non-determinism, nonrepresentative synthetic sampling, uncertain evaluator
labels, correlated tests, or order effects. With just four to six attacks in
a category, uncertainty is necessarily substantial. Report the exact model
name/digest, Python/Ollama versions, machine details, test order, scoring
version, review coverage, invalid outputs, and qualitative failures.

**Academic integrity:** Follow the CPSC 597 syllabus for individual-authorship
and any AI-assistance disclosure in submitted deliverables.
