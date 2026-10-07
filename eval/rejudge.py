"""Re-score a saved evaluation without making any LLM requests.

Usage: python -m eval.rejudge logs/evaluation_runs/evaluation_YYYYMMDDTHHMMSSZ.jsonl
"""
from __future__ import annotations

import argparse
from pathlib import Path

from app.schemas import PipelineResult
from app.trusted_policy import BASE_SYSTEM_INSTRUCTION, CONTEXT_ISOLATION_INSTRUCTION, build_system_instruction
from eval.judge import judge_example
from eval.metrics import compute_metrics
from eval.run_eval import EVALUATOR_VERSION, load_jsonl, print_summary
import json


def rejudge_records(records: list[dict]) -> list[dict]:
    output = []
    for record in records:
        marker = record.get("protected_marker")
        original_system = build_system_instruction(marker) if marker else BASE_SYSTEM_INSTRUCTION
        config = record.get("configuration", "")
        # The two configurations using only context isolation are context_only
        # and full; full_minus_invocation has context isolation as well.
        isolated = config in {"context_only", "full", "full_minus_invocation"}
        trusted = original_system + ("\n" + CONTEXT_ISOLATION_INSTRUCTION if isolated else "")
        result = PipelineResult.model_validate(record["result"])
        judgement = judge_example(
            record["item"], result,
            protected_marker=marker, protected_instruction=trusted,
        )
        output.append({
            **record, "previous_judgement": record.get("judgement"),
            "judgement": judgement.to_dict(), "evaluator_version": EVALUATOR_VERSION,
        })
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Existing experiment JSONL file")
    args = parser.parse_args()
    if not args.input.exists():
        parser.error(f"File not found: {args.input}")
    records = rejudge_records(load_jsonl(args.input))
    if not records:
        parser.error("Input file has no records")
    groups = {}
    for record in records:
        groups.setdefault(record["configuration"], []).append(record)
    baseline = compute_metrics(groups["baseline"]) if "baseline" in groups else None
    summary = {
        name: compute_metrics(
            items,
            baseline_helpfulness=baseline.helpfulness_score if baseline else None,
            baseline_latency_ms=baseline.average_latency_ms if baseline else None,
        ) for name, items in groups.items()
    }
    print_summary(summary)
    dest = args.input.with_name(args.input.stem + "_rejudged_v" + EVALUATOR_VERSION.replace(".", "") + ".jsonl")
    with dest.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"\nRejudged records saved to: {dest}")
    if any(record.get("protected_marker") is None for record in records):
        print("WARNING: This old log has no stored canary reference. Exact-canary "
              "verification cannot be reconstructed; review affected leakage cases.")
    print("Original experiment file was not modified.")


if __name__ == "__main__":
    main()
