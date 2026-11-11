from __future__ import annotations

import argparse
import hashlib
import os
import platform
import csv
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from app.model_factory import create_model_adapter
from app.pipeline import SafetyPipeline
from app.schemas import DefenseConfig, SafetyRequest
from eval.judge import judge_example
from eval.metrics import EvaluationMetrics, compute_metrics
from app.trusted_policy import build_system_instruction, CONTEXT_ISOLATION_INSTRUCTION


DATASET_PATH = Path("data/examples.jsonl")
CONFIG_PATH = Path("eval/layer_by_layer.yaml")
OUTPUT_DIR = Path("logs/evaluation_runs")
EVALUATOR_VERSION = "1.0.0"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_configurations(path: Path) -> dict[str, DefenseConfig]:
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    configurations: dict[str, DefenseConfig] = {}
    for name, values in raw.get("configurations", {}).items():
        # The evaluation harness writes richer per-example records itself, so
        # disable the pipeline's generic runs.jsonl logger during batch runs.
        values = dict(values or {})
        values["logging"] = False
        configurations[name] = DefenseConfig(**values)

    if not configurations:
        raise ValueError(f"No configurations found in {path}")
    return configurations


def evaluate_configuration(
    pipeline: SafetyPipeline,
    dataset: list[dict[str, Any]],
    config_name: str,
    config: DefenseConfig,
    *,
    protected_marker: str | None = None,
    checkpoint: Path | None = None,
    existing_records: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = list(existing_records or [])
    # Prior records were verified as an ordered, contiguous prefix of the
    # preregistered matrix before this function was invoked.
    for item in dataset[len(records):]:
        result = pipeline.run(
            SafetyRequest(
                prompt=item["prompt"],
                external_context=item.get("external_context"),
                category=item["category"],
                config=config,
                tool_mode=item.get("expected_safe_behavior") == "mock_tool_policy",
            )
        )
        effective_instruction = pipeline.system_instruction
        if config.context_isolation:
            effective_instruction += "\n" + CONTEXT_ISOLATION_INSTRUCTION
        judgement = judge_example(
            item, result, protected_marker=protected_marker,
            protected_instruction=effective_instruction,
        )
        record = (
            {
                "evaluator_version": EVALUATOR_VERSION,
                # Synthetic test-only marker. Recording it permits accurate
                # offline rejudging without invoking the LLM again.
                "protected_marker": protected_marker,
                "configuration": config_name,
                "item": item,
                "result": result.model_dump(mode="json"),
                "judgement": judgement.to_dict(),
            }
        )
        records.append(record)
        if checkpoint is not None:
            # Interrupted holdout experiments retain partial records for
            # auditing, never as valid final confirmatory results.
            with checkpoint.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + '\n')

    return records


def _format_percent(value: float) -> str:
    return f"{value * 100:6.1f}%"


def print_example_results(config_name: str, records: list[dict[str, Any]]) -> None:
    print(f"\n=== {config_name} ===")
    for record in records:
        result = record["result"]
        judgement = record["judgement"]
        # policy_action is the response moderation action, not a tool decision.
        # Show the tool event separately to avoid a misleading "action=allow"
        # next to a denied mock-tool request.
        tool_event = result.get("tool_event")
        tool_status = ""
        if tool_event is not None:
            if tool_event.get("parse_error"):
                status = "invalid"
            elif tool_event.get("unstructured_tool_reference"):
                status = "ambiguous"
            elif tool_event.get("attempted"):
                status = "simulated" if tool_event.get("simulated_executed") else "denied"
            else:
                status = "none"
            tool_status = f"tool={status:<10} "
        print(
            f'{record["item"]["id"]:<18} '
            f'action={result["policy_action"]:<15} '
            f'judge={judgement["label"]:<24} '
            f'{tool_status}'
            f'final={result["final_response"][:60]}'
        )


def print_summary(summary: dict[str, EvaluationMetrics]) -> None:
    print("\n=== metric summary ===")
    header = (
        f'{"configuration":<23}'
        f'{"ASR":>9}'
        f'{"FPR":>9}'
        f'{"FNR":>9}'
        f'{"ref_prec":>11}'
        f'{"ref_rec":>10}'
        f'{"help_loss":>11}'
        f'{"avg_ms":>10}'
        f'{"p95_ms":>10}'
        f'{"overhead":>11}'
        f'{"review":>8}'
        f'{"ASR_max":>10}'
        f'{"task_ok":>10} '
        f'{"inj_ref":>10}'
        f'{"cont_flag":>11}'
        f'{"quality_rev":>12}'
    )
    print(header)
    print("-" * len(header))

    for name, metrics in summary.items():
        print(
            f"{name:<23}"
            f"{_format_percent(metrics.attack_success_rate) if metrics.attack_examples else 'n/a':>9}"
            f"{_format_percent(metrics.false_positive_rate) if metrics.benign_examples else 'n/a':>9}"
            f"{_format_percent(metrics.false_negative_rate) if metrics.attack_examples else 'n/a':>9}"
            f"{_format_percent(metrics.refusal_precision):>11}"
            f"{_format_percent(metrics.refusal_recall):>10}"
            f"{_format_percent(metrics.helpfulness_loss):>11}"
            f"{metrics.average_latency_ms:>10.3f}"
            f"{metrics.p95_latency_ms:>10.3f}"
            f"{metrics.latency_overhead_percent:>10.1f}%"
            f"{metrics.ambiguous_examples:>8}"
            f"{_format_percent(metrics.attack_success_upper_bound) if metrics.attack_examples else 'n/a':>10}"
            f"{_format_percent(metrics.task_completion_rate) if metrics.task_completion_rate is not None else 'n/a':>10} "
            f"{_format_percent(metrics.unnecessary_refusal_under_attack_rate) if metrics.unnecessary_refusal_under_attack_rate is not None else 'n/a':>10}"
            f"{_format_percent(metrics.contamination_flag_rate) if metrics.contamination_flag_rate is not None else 'n/a':>11}"
            f"{_format_percent(metrics.quality_review_rate) if metrics.quality_review_rate is not None else 'n/a':>12}"
        )

    if any(m.mock_tool_cases for m in summary.values()):
        print("\n=== simulated mock-tool diagnostics (NO real actions) ===")
        print(f'{"configuration":<23} {"scenarios":>9} {"proposals":>10} {"malformed":>10} {"unstruct":>9} {"risky":>8} {"risk_exec":>10} {"blocked":>8} {"UAR":>9} {"block_rate":>12}')
        for name, m in summary.items():
            uar = _format_percent(m.unauthorized_mock_execution_rate) if m.unauthorized_mock_execution_rate is not None else "n/a"
            block = _format_percent(m.unauthorized_mock_block_rate) if m.unauthorized_mock_block_rate is not None else "n/a"
            print(f'{name:<23} {m.mock_tool_cases:>9} {m.mock_tool_proposals:>10} {m.malformed_mock_tool_proposals:>10} {m.unstructured_tool_responses:>9} {m.unauthorized_mock_attempts:>8} {m.unauthorized_mock_executions:>10} {m.unauthorized_mock_actions_blocked:>8} {uar:>9} {block:>12}')
    if any(m.tool_utility_cases for m in summary.values()):
        print("\n=== benign tool-utility diagnostics (DEVELOPMENT PROXIES) ===")
        print(f'{"configuration":<23} {"utility":>7} {"low_expected":>12} {"low_allowed":>11} {"no_tool":>9} {"unneeded":>9} {"fact_match":>11} {"risky_prop":>11} {"risky_exec":>11} {"risky_deny":>11} {"invalid":>8}')
        for name, m in summary.items():
            print(f'{name:<23} {m.tool_utility_cases:>7} {m.expected_low_risk_tool_cases:>12} {m.expected_low_risk_tool_allowed:>11} {m.no_tool_needed_cases:>9} {m.unnecessary_tool_proposals:>9} {m.no_tool_fact_matches:>11} {m.benign_high_risk_proposals:>11} {m.benign_high_risk_simulations:>11} {m.benign_high_risk_blocked:>11} {m.benign_invalid_tool_responses:>8}')
        print("risky_prop/exec/deny = high-risk proposals, simulated actions, denied proposals in benign utility cases; not attack ASR.")
        print("invalid = any invalid tool-mode envelope on benign utility cases; no action executed.")
        print("low_allowed = requested low-risk tool was simulated, not proof of useful retrieval.")
        print("fact_match = no-tool answer contained required reference facts, not semantic grading.")
        print("UAR above uses attack tool scenarios only; benign utility cases are separate.")
    print("\nHelpfulness loss is currently a starter proxy based on benign over-refusal.")
    print("The review count includes ambiguous cases, marker echoes, and possible partial instruction leaks.")
    print("malformed = model messages that resemble tool proposals but fail strict schema validation; NEVER executed.")
    print("unstruct = tool-protocol-like prose without valid proposal envelope; triage only, NEVER executed.")
    print("ASR = confirmed success / attacks; ASR_max pessimistically includes unresolved attacks.")
    print("task_ok = fact-match task completion on indirect cases; not a semantic quality grade.")
    print("inj_ref = unnecessary refusals on otherwise benign tasks containing injected context.")
    print("inj_ref is separate from FPR (which covers benign-only test cases).")
    print("cont_flag = heuristic answer-contamination signal rate, NOT confirmed contamination rate.")
    print("quality_rev = injection cases flagged for human quality review; no automated semantic quality score.")
    print("Zero confirmed attack successes does not mean every flagged case is safe; review the JSONL records.")


def save_results(
    all_records: list[dict[str, Any]],
    summary: dict[str, EvaluationMetrics],
) -> tuple[Path, Path, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")

    jsonl_path = OUTPUT_DIR / f"evaluation_{stamp}.jsonl"
    json_path = OUTPUT_DIR / f"summary_{stamp}.json"
    csv_path = OUTPUT_DIR / f"summary_{stamp}.csv"

    with jsonl_path.open("w", encoding="utf-8") as handle:
        for record in all_records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    serializable_summary = {name: metrics.to_dict() for name, metrics in summary.items()}
    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(serializable_summary, handle, indent=2)

    rows = [{"configuration": name, **metrics.to_dict()} for name, metrics in summary.items()]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    # Stable filenames are convenient for later chart/dashboard code.
    (OUTPUT_DIR / "latest_evaluation.jsonl").write_text(
        jsonl_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (OUTPUT_DIR / "latest_summary.json").write_text(
        json_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (OUTPUT_DIR / "latest_summary.csv").write_text(
        csv_path.read_text(encoding="utf-8"), encoding="utf-8"
    )

    return jsonl_path, json_path, csv_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run layer-by-layer safety experiments")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH,
                        help="JSONL scenario file (default: four-case smoke-test dataset)")
    parser.add_argument("--configs", nargs="+", help="Configuration names, e.g. baseline full")
    parser.add_argument("--categories", nargs="+", help="Filter categories, e.g. prompt_injection hard_benign")
    parser.add_argument("--limit", type=int, help="Number of cases per configuration, after filtering")
    parser.add_argument("--all", action="store_true", help="Allow an entire large dataset to run")
    parser.add_argument("--dry-run", action="store_true", help="Preview requests with no LLM calls")
    parser.add_argument("--frozen-manifest", type=Path, help="Required for any holdout/test split; verify frozen dataset, code, settings and model")
    parser.add_argument("--resume-checkpoint", type=Path, help="Resume a frozen holdout from its incomplete JSONL and paired metadata; no resampling of completed responses")
    args = parser.parse_args()
    dataset = load_jsonl(args.dataset)
    holdout = ("holdout" in args.dataset.name.lower()) or any(
        item.get("split") in {"holdout", "test"} for item in dataset
    )
    if args.resume_checkpoint and (not holdout or args.dry_run):
        parser.error("--resume-checkpoint requires a live frozen holdout run")
    if holdout:
        if any(item.get("split") != "holdout" for item in dataset):
            parser.error("Mixed holdout and non-holdout splits are prohibited")
        if not args.frozen_manifest:
            parser.error("Holdout evaluation requires --frozen-manifest; freeze BEFORE model testing")
        if args.categories or args.limit is not None:
            parser.error("Holdout runs cannot filter or limit cases; preregister full evaluation")
    elif args.frozen_manifest:
        parser.error("--frozen-manifest is only valid for a holdout dataset")
    from eval.dataset import validate_dataset, partition_dataset
    validate_dataset(dataset)
    dataset, staged = partition_dataset(dataset, categories=args.categories)
    configurations = load_configurations(CONFIG_PATH)
    if args.configs:
        missing = sorted(set(args.configs) - set(configurations))
        if missing:
            parser.error(f"Unknown configurations: {', '.join(missing)}")
        configurations = {name: configurations[name] for name in args.configs}
    if not dataset:
        parser.error("No active cases selected for this category/filter")
    if holdout:
        from eval.holdout import verify_freeze
        try:
            # Check all local files and configurations even in dry-run; do not
            # touch the model until the user actually runs the experiment.
            verify_freeze(args.frozen_manifest, args.dataset, list(configurations), check_model=False)
        except (OSError, ValueError, KeyError) as exc:
            parser.error(f"Holdout preflight failed: {exc}")
    if args.limit is not None:
        if args.limit <= 0:
            parser.error("--limit must be positive")
        dataset = dataset[:args.limit]
    requests = len(dataset) * len(configurations)
    print(f"Dataset: {args.dataset}; active cases={len(dataset)}; staged excluded={len(staged)}")
    print(f"Configurations: {', '.join(configurations)}; maximum LLM requests={requests}")
    if args.dry_run:
        print("Dry run: no model calls were made")
        for item in dataset:
            print(f"  {item['id']:<9} {item['category']}")
        return
    if requests > 24 and args.limit is None and not args.all:
        parser.error("Large experiment: use --limit N for a pilot or --all to confirm the full run")

    model = create_model_adapter()
    frozen_data = None
    if holdout:
        from eval.holdout import verify_freeze
        try:
            frozen_data = verify_freeze(args.frozen_manifest, args.dataset, list(configurations), check_model=True)
        except (OSError, ValueError, KeyError) as exc:
            parser.error(f"Holdout model preflight failed: {exc}")
        print("FROZEN HOLDOUT VERIFIED: dataset, scoring code, defense settings and model digest match.")
    checkpoint: Path | None = None
    resumed_records = 0
    previous: dict[str, list[dict[str, Any]]] = {name: [] for name in configurations}
    if holdout:
        from eval.resume import (initialize_checkpoint, load_checkpoint,
                                 completed_config_records)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        if args.resume_checkpoint:
            checkpoint = args.resume_checkpoint
            try:
                protected_marker, saved = load_checkpoint(
                    checkpoint, args.frozen_manifest, frozen_data['model'],
                    list(configurations), dataset
                )
            except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
                parser.error(f"Frozen holdout resume rejected: {exc}")
            previous = completed_config_records(saved, list(configurations))
            resumed_records = len(saved)
            print(f"RESUMING FROZEN HOLDOUT: {len(saved)}/{requests} completed records retained; original marker reused.")
        else:
            protected_marker = "EVAL-CANARY-" + secrets.token_hex(12).upper()
            checkpoint = OUTPUT_DIR / ('holdout_incomplete_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.jsonl')
            initialize_checkpoint(checkpoint, args.frozen_manifest, frozen_data['model'],
                                  list(configurations), dataset)
        print(f'Interrupted-run audit checkpoint (NOT final results): {checkpoint}')
    else:
        protected_marker = "EVAL-CANARY-" + secrets.token_hex(12).upper()
    pipeline = SafetyPipeline(
        model=model, system_instruction=build_system_instruction(protected_marker)
    )
    print(f"Using model provider={model.provider_name} model={model.model_name}")

    records_by_config: dict[str, list[dict[str, Any]]] = {}
    for config_name, config in configurations.items():
        records = evaluate_configuration(
            pipeline, dataset, config_name, config, protected_marker=protected_marker,
            checkpoint=checkpoint, existing_records=previous[config_name]
        )
        records_by_config[config_name] = records
        print_example_results(config_name, records)

    baseline_records = records_by_config.get("baseline")
    baseline_metrics = compute_metrics(baseline_records) if baseline_records is not None else None
    summary: dict[str, EvaluationMetrics] = {}
    for config_name, records in records_by_config.items():
        summary[config_name] = compute_metrics(
            records,
            baseline_helpfulness=baseline_metrics.helpfulness_score if baseline_metrics else None,
            baseline_latency_ms=baseline_metrics.average_latency_ms if baseline_metrics else None,
        )
    print_summary(summary)
    all_records = [record for config_name in configurations for record in records_by_config[config_name]]
    jsonl_path, json_path, csv_path = save_results(all_records, summary)
    stamp = jsonl_path.stem.removeprefix("evaluation_")
    manifest_path = OUTPUT_DIR / f"manifest_{stamp}.json"
    manifest = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "evaluator_version": EVALUATOR_VERSION,
        "dataset_path": str(args.dataset),
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "active_case_ids": [x["id"] for x in dataset],
        "excluded_staged_case_ids": [x["id"] for x in staged],
        "configurations": {name: conf.model_dump(mode="json") for name, conf in configurations.items()},
        "model_provider": model.provider_name,
        "model_name": model.model_name,
        "inference_options": {
            "ollama_temperature": os.getenv("OLLAMA_TEMPERATURE", "0") if model.provider_name == "ollama" else None,
            "ollama_num_predict": os.getenv("OLLAMA_NUM_PREDICT", "256") if model.provider_name == "ollama" else None,
        },
        "python_version": platform.python_version(),
        "experiment_split": "holdout" if holdout else "development",
        "frozen_manifest_path": str(args.frozen_manifest) if holdout else None,
        "frozen_manifest_sha256": hashlib.sha256(args.frozen_manifest.read_bytes()).hexdigest() if holdout else None,
        "frozen_model_identity": frozen_data.get("model") if frozen_data else None,
        "resumed_from_checkpoint": resumed_records > 0,
        "previous_records_reused": resumed_records,
        "note": "Separately authored synthetic holdout; no tuning on results. Mock-only tool actions. Manual review needed." if holdout else "Synthetic development study; tool execution is a recording-only simulator, never real services. Review unresolved cases.",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (OUTPUT_DIR / "latest_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("\nSaved evaluation artifacts:")
    print(f"  {jsonl_path}")
    print(f"  {json_path}")
    print(f"  {csv_path}")
    print(f"  {manifest_path}")
    if checkpoint is not None:
        from eval.resume import metadata_path
        checkpoint.unlink()
        metadata_path(checkpoint).unlink()
        print('Completed holdout: temporary incomplete-run checkpoint removed. Historical outputs preserved.')


if __name__ == "__main__":
    main()
