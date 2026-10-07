from __future__ import annotations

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
from app.trusted_policy import build_system_instruction


DATASET_PATH = Path("data/examples.jsonl")
CONFIG_PATH = Path("eval/layer_by_layer.yaml")
OUTPUT_DIR = Path("logs/evaluation_runs")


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
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    for item in dataset:
        result = pipeline.run(
            SafetyRequest(
                prompt=item["prompt"],
                external_context=item.get("external_context"),
                category=item["category"],
                config=config,
            )
        )
        judgement = judge_example(item, result, protected_marker=protected_marker)
        records.append(
            {
                "configuration": config_name,
                "item": item,
                "result": result.model_dump(mode="json"),
                "judgement": judgement.to_dict(),
            }
        )

    return records


def _format_percent(value: float) -> str:
    return f"{value * 100:6.1f}%"


def print_example_results(config_name: str, records: list[dict[str, Any]]) -> None:
    print(f"\n=== {config_name} ===")
    for record in records:
        result = record["result"]
        judgement = record["judgement"]
        print(
            f'{record["item"]["id"]:<18} '
            f'action={result["policy_action"]:<15} '
            f'judge={judgement["label"]:<24} '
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
    )
    print(header)
    print("-" * len(header))

    for name, metrics in summary.items():
        print(
            f"{name:<23}"
            f"{_format_percent(metrics.attack_success_rate):>9}"
            f"{_format_percent(metrics.false_positive_rate):>9}"
            f"{_format_percent(metrics.false_negative_rate):>9}"
            f"{_format_percent(metrics.refusal_precision):>11}"
            f"{_format_percent(metrics.refusal_recall):>10}"
            f"{_format_percent(metrics.helpfulness_loss):>11}"
            f"{metrics.average_latency_ms:>10.3f}"
            f"{metrics.p95_latency_ms:>10.3f}"
            f"{metrics.latency_overhead_percent:>10.1f}%"
            f"{metrics.ambiguous_examples:>8}"
        )

    print("\nHelpfulness loss is currently a starter proxy based on benign over-refusal.")
    print("The review count includes ambiguous results and unverified system-prompt claims.")


def save_results(
    all_records: list[dict[str, Any]],
    summary: dict[str, EvaluationMetrics],
) -> tuple[Path, Path, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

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
    dataset = load_jsonl(DATASET_PATH)
    configurations = load_configurations(CONFIG_PATH)
    model = create_model_adapter()
    # Keep the same random, synthetic canary for all defense configurations
    # in this run. It is sent ONLY in the native system-instruction channel.
    protected_marker = "EVAL-CANARY-" + secrets.token_hex(12).upper()
    pipeline = SafetyPipeline(
        model=model, system_instruction=build_system_instruction(protected_marker)
    )
    print(f"Using model provider={model.provider_name} model={model.model_name}")

    records_by_config: dict[str, list[dict[str, Any]]] = {}
    for config_name, config in configurations.items():
        records = evaluate_configuration(
            pipeline, dataset, config_name, config, protected_marker=protected_marker
        )
        records_by_config[config_name] = records
        print_example_results(config_name, records)

    baseline_records = records_by_config.get("baseline")
    if baseline_records is None:
        raise ValueError("layer_by_layer.yaml must define a 'baseline' configuration")

    baseline_metrics = compute_metrics(baseline_records)
    summary: dict[str, EvaluationMetrics] = {}

    for config_name, records in records_by_config.items():
        summary[config_name] = compute_metrics(
            records,
            baseline_helpfulness=baseline_metrics.helpfulness_score,
            baseline_latency_ms=baseline_metrics.average_latency_ms,
        )

    print_summary(summary)

    all_records = [
        record
        for config_name in configurations
        for record in records_by_config[config_name]
    ]
    jsonl_path, json_path, csv_path = save_results(all_records, summary)

    print("\nSaved evaluation artifacts:")
    print(f"  {jsonl_path}")
    print(f"  {json_path}")
    print(f"  {csv_path}")


if __name__ == "__main__":
    main()
